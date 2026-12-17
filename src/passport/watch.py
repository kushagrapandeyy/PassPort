"""Account-local batch reconciliation and durable incident handoff."""

import csv
import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import ExitStack, closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import yaml

from passport.comparison import compare_documents
from passport.project import Project
from passport.reconcile import reconcile
from passport.render import read_bundle

_DESK_TABLES = {
    "desk_setting",
    "bookmark",
    "checkpoint",
    "incident",
    "entity_lookup",
    "ntfy_config",
    "ntfy_pending",
    "instrument_lookup",
    "research_answer",
    "investigation",
    "event",
}


@contextmanager
def store(account: Path, *, preview: bool = False) -> Iterator[sqlite3.Connection]:
    """Use a read-only view for desk previews, including new and older accounts."""
    folder = account / ".passport"
    path = folder / "watch.sqlite3"
    if not preview:
        folder.mkdir(parents=True, exist_ok=True)
    with ExitStack() as handles:
        if preview and path.is_file():
            source = handles.enter_context(
                closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True))
            )
            tables = {
                row[0]
                for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            if _DESK_TABLES <= tables:
                source.row_factory = sqlite3.Row
                yield source
                return
            # Render older accounts against an in-memory schema upgrade.
            db = handles.enter_context(closing(sqlite3.connect(":memory:")))
            source.backup(db)
        else:
            db = handles.enter_context(closing(sqlite3.connect(":memory:" if preview else path)))
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE IF NOT EXISTS desk_setting(name TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS bookmark(
                ticker TEXT, concept TEXT, extract TEXT, bundle TEXT,
                PRIMARY KEY(ticker,concept));
            CREATE TABLE IF NOT EXISTS checkpoint(
                series TEXT PRIMARY KEY, document TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS incident(
                id INTEGER PRIMARY KEY, ticker TEXT, concept TEXT, fingerprint TEXT,
                present INTEGER, status TEXT, owner TEXT, opened TEXT, evidence TEXT);
            CREATE UNIQUE INDEX IF NOT EXISTS current_issue
                ON incident(ticker,concept,fingerprint) WHERE present=1;
            CREATE TABLE IF NOT EXISTS entity_lookup(
                id INTEGER PRIMARY KEY,incident_id INTEGER NOT NULL,record TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS entity_case ON entity_lookup(incident_id,id);
            CREATE TABLE IF NOT EXISTS ntfy_config(
                id INTEGER PRIMARY KEY,destination TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS ntfy_pending(
                id INTEGER PRIMARY KEY,incident_id INTEGER NOT NULL,kind TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS instrument_lookup(
                id INTEGER PRIMARY KEY, incident_id INTEGER NOT NULL, record TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS instrument_case ON instrument_lookup(incident_id,id);
            CREATE TABLE IF NOT EXISTS research_answer(
                id INTEGER PRIMARY KEY, incident_id INTEGER NOT NULL, record TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS investigation(
                id INTEGER PRIMARY KEY, incident_id INTEGER NOT NULL, report TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS investigation_case ON investigation(incident_id,id);
            CREATE TABLE IF NOT EXISTS event(
                id INTEGER PRIMARY KEY, incident_id INTEGER, at TEXT, action TEXT,
                owner TEXT, note TEXT);
            CREATE TRIGGER IF NOT EXISTS queue_new AFTER INSERT ON incident
                WHEN EXISTS(SELECT 1 FROM ntfy_config) BEGIN
                INSERT INTO ntfy_pending(incident_id,kind) VALUES(new.id,'opened'); END;
            CREATE TRIGGER IF NOT EXISTS queue_escalated AFTER INSERT ON event
                WHEN new.action='escalate' AND EXISTS(SELECT 1 FROM ntfy_config) BEGIN
                INSERT INTO ntfy_pending(incident_id,kind) VALUES(new.incident_id,'escalated'); END;
        """)
        yield db


def bookmark(
    db: sqlite3.Connection, ticker: str, concept: str, extract: Path | None, bundle: Path | None
) -> None:
    ticker = ticker.strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9.-]{0,19}", ticker):
        raise ValueError("Invalid SEC ticker")
    if concept not in {"revenue", "operating_income"}:
        raise ValueError("Choose revenue or operating_income")
    with db:
        db.execute(
            "INSERT INTO bookmark VALUES (?,?,?,?) ON CONFLICT(ticker,concept) "
            "DO UPDATE SET extract=excluded.extract,bundle=excluded.bundle",
            (
                ticker,
                concept,
                str(extract.resolve(strict=True)) if extract else None,
                str(bundle.resolve(strict=True)) if bundle else None,
            ),
        )


def bookmarks(db: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(r) for r in db.execute("SELECT * FROM bookmark ORDER BY ticker,concept")]


def revisions(db: sqlite3.Connection, bundle: Path, series: str) -> dict[str, Any]:
    current = read_bundle(bundle)
    current["observations"] = [r for r in current["observations"] if r["series_id"] == series]
    if not current["observations"]:
        raise ValueError(f"No reference observations for {series}")
    previous = db.execute("SELECT document FROM checkpoint WHERE series=?", (series,)).fetchone()
    exceptions = []
    prior_cutoff = None
    if previous:
        prior = json.loads(previous[0])
        prior_cutoff = prior["as_of"]
        if datetime.fromisoformat(current["as_of"]) < datetime.fromisoformat(prior_cutoff):
            raise ValueError("Reference cutoff predates the last successful check")
        for change in compare_documents(prior, current)["observations"]:
            if change["marker"] in {"VALUE_CHANGED", "UNIT_CHANGED", "REMOVED"}:
                exceptions.append(
                    dict(reason=change["marker"], input=change["before"], reference=change["after"])
                )
    db.execute("INSERT OR REPLACE INTO checkpoint VALUES (?,?)", (series, json.dumps(current)))
    return {k: current[k] for k in ("as_of", "purpose", "declaration_status", "sources")} | {
        "prior_as_of": prior_cutoff,
        "exceptions": exceptions,
    }


def run(db: sqlite3.Connection, account: Path, inspection: bool) -> dict[str, Any]:
    alerts = []
    errors = []
    checked = 0
    entries = bookmarks(db)
    if not entries:
        raise ValueError("Bookmark a company before running a batch")
    for entry in entries:
        ticker, concept = entry["ticker"], entry["concept"]
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                bundle = (
                    entry["bundle"]
                    or Project(account)
                    .pull(ticker, concept=concept, inspection=inspection)
                    .directory
                )
                series = f"edgar:{ticker}:{concept}"
                report = (
                    reconcile(entry["extract"], bundle, expected_series=series)
                    if entry["extract"]
                    else revisions(db, Path(bundle), series)
                )
                previous = {
                    row["fingerprint"]: row["id"]
                    for row in db.execute(
                        "SELECT id,fingerprint FROM incident "
                        "WHERE ticker=? AND concept=? AND present=1",
                        (ticker, concept),
                    )
                }
                pending = []
                for issue in report["exceptions"]:
                    row = issue["input"]
                    fact = issue["reference"] or {}
                    fingerprint = json.dumps(
                        [
                            row["period_start"],
                            row["period_end"],
                            issue["reason"],
                            row["value"],
                            row["unit"],
                            fact.get("unit"),
                            fact.get("value"),
                            fact.get("vintage_id"),
                        ]
                    )
                    if previous.pop(fingerprint, None) is not None:
                        continue
                    evidence = {k: v for k, v in report.items() if k != "exceptions"}
                    evidence.update(bundle=str(bundle), exception=issue)
                    now = datetime.now(UTC).isoformat()
                    ident = db.execute(
                        "INSERT INTO incident(ticker,concept,fingerprint,present,"
                        "status,opened,evidence) "
                        "VALUES (?,?,?,1,'open',?,?)",
                        (ticker, concept, fingerprint, now, json.dumps(evidence)),
                    ).lastrowid
                    pending.append(
                        dict(
                            id=ident,
                            ticker=ticker,
                            concept=concept,
                            period_end=row["period_end"],
                            reason=issue["reason"],
                        )
                    )
                db.executemany(
                    "UPDATE incident SET present=0 WHERE id=?", [(v,) for v in previous.values()]
                )
            alerts.extend(pending)
            checked += 1
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            csv.Error,
            sqlite3.Error,
            duckdb.Error,
            yaml.YAMLError,
        ) as exc:
            errors.append(dict(ticker=ticker, concept=concept, error=str(exc)))
    return {"bookmarks_checked": checked, "new_incidents": alerts, "errors": errors}


def inbox(db: sqlite3.Connection) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in db.execute(
            "SELECT id,ticker,concept,status,owner,opened,present FROM incident ORDER BY id DESC"
        )
    ]


def details(db: sqlite3.Connection, ident: int) -> dict[str, Any]:
    row = db.execute("SELECT * FROM incident WHERE id=?", (ident,)).fetchone()
    if row is None:
        raise ValueError(f"No incident {ident} in this account")
    data = dict(row)
    del data["fingerprint"]
    data["evidence"] = json.loads(data["evidence"])
    finding = db.execute(
        "SELECT report FROM investigation WHERE incident_id=? ORDER BY id DESC LIMIT 1", (ident,)
    ).fetchone()
    data["investigation"] = json.loads(finding[0]) if finding else None
    identity = db.execute(
        "SELECT record FROM instrument_lookup WHERE incident_id=? ORDER BY id DESC LIMIT 1",
        (ident,),
    ).fetchone()
    data["instrument_lookup"] = json.loads(identity[0]) if identity else None
    entity = db.execute(
        "SELECT record FROM entity_lookup WHERE incident_id=? ORDER BY id DESC LIMIT 1", (ident,)
    ).fetchone()
    data["entity_lookup"] = json.loads(entity[0]) if entity else None
    data["pending_notifications"] = db.execute(
        "SELECT count(*) FROM ntfy_pending WHERE incident_id=?", (ident,)
    ).fetchone()[0]
    data["answers"] = [
        json.loads(row[0])
        for row in db.execute(
            "SELECT record FROM research_answer WHERE incident_id=? ORDER BY id", (ident,)
        )
    ]
    data["history"] = [
        dict(r)
        for r in db.execute(
            "SELECT at,action,owner,note FROM event WHERE incident_id=? ORDER BY id", (ident,)
        )
    ]
    return data


def handoff(db: sqlite3.Connection, ident: int, action: str, owner: str, note: str) -> None:
    owner, note = owner.strip(), note.strip()
    if not owner or (action in {"escalate", "resolve"} and not note):
        raise ValueError("A named owner is required; include a note for escalation or resolution")
    status = {"take": "assigned", "escalate": "escalated", "resolve": "resolved"}[action]
    with db:
        cursor = db.execute(
            "UPDATE incident SET status=?,owner=? WHERE id=? AND status!='resolved'",
            (status, owner, ident),
        )
        if cursor.rowcount != 1:
            raise ValueError("Incident is missing or already resolved")
        db.execute(
            "INSERT INTO event(incident_id,at,action,owner,note) VALUES (?,?,?,?,?)",
            (ident, datetime.now(UTC).isoformat(), action, owner, note),
        )
