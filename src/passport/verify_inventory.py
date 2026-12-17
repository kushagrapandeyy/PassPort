"""Explicitly freeze a local SEC receipt inventory. Verification only reads these tables."""

import hashlib
import json
import re
import zlib
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb

from passport.config import load_config
from passport.connectors.edgar import ET, usable_time
from passport.filing_proof import accession_base
from passport.store.duck import open_store

FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A"}
DDL = """
CREATE TABLE IF NOT EXISTS verify_inventory(
    ticker TEXT PRIMARY KEY, inventory_id TEXT NOT NULL, manifest JSON NOT NULL
)
"""


class IntegrityError(ValueError):
    """Safe integrity diagnostic; never include user data or local paths."""


def identity(manifest: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


@dataclass(frozen=True)
class Filing:
    accession: str
    form: str
    filed: date
    accepted: datetime | None

    @property
    def usable(self) -> datetime:
        return usable_time(self.filed, self.accepted).astimezone(UTC)

    def eligible_at(self, period_end: date, cutoff: datetime, comparator: str, day: date) -> bool:
        if self.filed < period_end:
            return False
        if self.accepted is None:
            return self.filed <= day
        return self.usable < cutoff or (comparator == "<=" and self.usable == cutoff)


class Inventory:
    def __init__(self, db: duckdb.DuckDBPyConnection, manifest: dict[str, Any], ident: str) -> None:
        if manifest["version"] != 1 or identity(manifest) != ident:
            raise IntegrityError("Invalid inventory fingerprint or version.")
        self.db = db
        self.manifest = manifest
        self.ident = ident
        self.cik = str(int(manifest["cik"]))
        self.start = date.fromisoformat(manifest["start"])
        self.end = date.fromisoformat(manifest["end"])
        self._bodies: dict[str, tuple[bytes, dict[str, Any]]] = {}
        self.filings, self.complete = self._enumerate()

    def read(self, url: str) -> tuple[bytes, dict[str, Any]] | None:
        if url in self._bodies:
            return self._bodies[url]
        pin = self.manifest["sources"].get(url)
        if pin is None:
            return None
        row = self.db.execute(
            """SELECT url,source_id,http_status,response_received_at,response_headers,
            blob_hash,body_path,byte_size FROM fetch_event JOIN content_blob USING(blob_hash)
            WHERE fetch_id=?""",
            [pin["event"]],
        ).fetchone()
        if (
            not row
            or row[:3] != (url, "sec-edgar", 200)
            or row[5] != pin["sha256"]
            or row[3].isoformat() != pin["retrieved_at"]
        ):
            raise IntegrityError("Frozen source receipt differs from the archive.")
        path = Path(row[6])
        limit = 256 * 1024 * 1024
        if (
            path.name != row[5]
            or path.parent.name != row[5][:2]
            or row[7] > limit
            or path.stat().st_size != row[7]
        ):
            raise IntegrityError("Invalid content-addressed archive path or size.")
        body = path.read_bytes()
        if hashlib.sha256(body).hexdigest() != row[5]:
            raise IntegrityError("Frozen SEC bytes failed their SHA-256 check.")
        enc = json.loads(row[4]).get("content-encoding", "").lower()
        if enc in {"gzip", "deflate"}:
            decoder = zlib.decompressobj(zlib.MAX_WBITS + (16 if enc == "gzip" else 0))
            try:
                body = decoder.decompress(body, limit + 1)
            except zlib.error as exc:
                raise IntegrityError("Invalid compressed receipt.") from exc
            if len(body) > limit or not decoder.eof or decoder.unused_data:
                raise IntegrityError("Archive exceeds decode bounds or contains trailing bytes.")
        elif enc not in {"", "identity"}:
            raise IntegrityError("Unsupported archive content encoding.")
        meta = dict(
            fetch_id=pin["event"],
            url=url,
            sha256=hashlib.sha256(body).hexdigest(),
            raw_sha256=row[5],
            retrieved_at=row[3].isoformat(),
        )
        self._bodies[url] = (body, meta)
        return self._bodies[url]

    def _enumerate(self) -> tuple[list[Filing], bool]:
        prefix = f"https://data.sec.gov/submissions/CIK{int(self.cik):010d}"
        response = self.read(prefix + ".json")
        if response is None:
            return [], False
        body, receipt = response
        data = json.loads(body)
        if str(int(data["cik"])) != self.cik or self.manifest["ticker"] not in data["tickers"]:
            raise IntegrityError("Inventory issuer and declared ticker disagree.")
        latest = datetime.fromisoformat(receipt["retrieved_at"]).astimezone(ET).date()
        complete = latest > self.end
        entries = data["filings"]
        sets = [entries["recent"]]
        for chunk in entries["files"]:
            if (
                date.fromisoformat(chunk["filingFrom"]) > self.end
                or date.fromisoformat(chunk["filingTo"]) < self.start
            ):
                continue
            name = chunk["name"]
            if not re.fullmatch(rf"CIK{int(self.cik):010d}-submissions-\d+\.json", name):
                raise IntegrityError("Invalid linked SEC history identity.")
            response = self.read("https://data.sec.gov/submissions/" + name)
            if response is None:
                complete = False
            else:
                history = json.loads(response[0])
                if len(history["accessionNumber"]) != chunk["filingCount"]:
                    raise IntegrityError("Incomplete captured SEC history page.")
                sets.append(history)
        found: dict[str, Filing] = {}
        for rows in sets:
            for acc, form, day, stamp in zip(
                *(rows[k] for k in ("accessionNumber", "form", "filingDate", "acceptanceDateTime")),
                strict=True,
            ):
                if form not in FORMS:
                    continue
                filed = date.fromisoformat(day)
                accepted = datetime.fromisoformat(stamp) if stamp else None
                if accepted is not None:
                    if accepted.utcoffset() is None:
                        raise IntegrityError("SEC submissions timestamp needs an offset.")
                    accepted = accepted.astimezone(UTC)
                if filed < self.start or filed > self.end:
                    continue
                accession_base(self.cik, acc)
                f = Filing(acc, form, filed, accepted)
                if acc in found and found[acc] != f:
                    raise IntegrityError("Conflicting SEC submissions metadata.")
                found[acc] = f
        return sorted(found.values(), key=lambda f: f.accession), complete

    @classmethod
    def load(cls, db: duckdb.DuckDBPyConnection, ticker: str) -> "Inventory | None":
        if not db.execute(
            "SELECT 1 FROM information_schema.tables WHERE table_name='verify_inventory'"
        ).fetchone():
            return None
        row = db.execute(
            "SELECT manifest, inventory_id FROM verify_inventory WHERE ticker=?", [ticker]
        ).fetchone()
        if row is None:
            return None
        manifest = json.loads(row[0])
        if manifest["ticker"] != ticker:
            raise IntegrityError("Inventory ticker identity mismatch.")
        return cls(db, manifest, row[1])


def freeze(db: duckdb.DuckDBPyConnection, ticker: str, cik: str, start: date, end: date) -> str:
    """Register an immutable view of captured receipts, including gaps; no network I/O."""
    if (
        not re.fullmatch(r"[A-Z0-9][A-Z0-9.-]{0,19}", ticker)
        or not re.fullmatch(r"\d{1,10}", cik)
        or start > end
    ):
        raise ValueError("Invalid ticker, CIK or inventory window.")
    cik = f"{int(cik):010d}"
    sources = {
        url: dict(event=event, sha256=digest, retrieved_at=stamp.isoformat())
        for url, event, digest, stamp in db.execute(
            """
        SELECT url, fetch_id, blob_hash, response_received_at FROM fetch_event
        WHERE source_id='sec-edgar' AND http_status=200
          AND (starts_with(url,?) OR starts_with(url,?))
        QUALIFY row_number() OVER (PARTITION BY url ORDER BY response_received_at DESC,fetch_id)=1
        ORDER BY url""",
            [
                f"https://data.sec.gov/submissions/CIK{cik}",
                f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/",
            ],
        ).fetchall()
    }
    manifest = dict(
        version=1,
        ticker=ticker,
        cik=cik,
        start=start.isoformat(),
        end=end.isoformat(),
        sources=sources,
    )
    ident = identity(manifest)
    Inventory(db, manifest, ident)
    db.execute(DDL)
    db.execute(
        "CREATE TABLE IF NOT EXISTS verify_inventory_history "
        "(inventory_id TEXT PRIMARY KEY, ticker TEXT NOT NULL, manifest JSON NOT NULL)"
    )
    # Preserve a project's existing active inventory on its first freeze after upgrading.
    db.execute(
        "INSERT INTO verify_inventory_history SELECT inventory_id,ticker,manifest "
        "FROM verify_inventory WHERE ticker=? ON CONFLICT DO NOTHING",
        [ticker],
    )
    db.execute(
        "INSERT INTO verify_inventory_history VALUES (?,?,?) ON CONFLICT DO NOTHING",
        [ident, ticker, json.dumps(manifest)],
    )
    db.execute(
        "INSERT OR REPLACE INTO verify_inventory VALUES (?,?,?)",
        [ticker, ident, json.dumps(manifest)],
    )
    return ident


def materialize_inventory(project: Path, ticker: str, cik: str, *, start: date, end: date) -> str:
    path = load_config(project).storage_dir(project) / "passport.duckdb"
    if not path.is_file():
        raise ValueError("Collect a local SEC project first.")
    with open_store(path) as db:
        db.execute("BEGIN")
        ident = freeze(db, ticker.upper(), cik, start, end)
        db.execute("COMMIT")
        return ident
