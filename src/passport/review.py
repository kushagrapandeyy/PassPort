"""Render a portable, read-only account review from a consistent watch-store snapshot."""

import re
import sqlite3
from datetime import UTC, datetime
from decimal import Decimal
from html import escape
from importlib.resources import files
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from passport import watch

REASONS = {
    "VALUE_MISMATCH": "Warehouse and filing values differ",
    "VALUE_CHANGED": "A filing changed a prior value",
    "UNIT_MISMATCH": "Warehouse and filing units differ",
    "UNIT_CHANGED": "A filing changed the reported unit",
    "MISSING_REFERENCE": "No matching filing period",
    "REMOVED": "A previously reported period is missing",
    "REVIEW_DERIVED": "Review the inputs to this derived quarter",
}


def safe(value: object) -> str:
    return escape(str(value)) if value is not None else "—"


def amount(row: dict[str, Any] | None) -> str:
    if row is None:
        return "Unavailable"
    number = Decimal(str(row["value"]))
    if abs(number.adjusted()) > 24:
        value = str(number)
    else:
        value = format(number, ",f")
        if "." in value:
            value = value.rstrip("0").rstrip(".")
    return safe(f"{value} {row['unit']}")


def filing(row: dict[str, Any] | None) -> str:
    if not row or not row.get("vintage_id"):
        return ""
    accession = str(row["vintage_id"])
    cik = re.search(r"/CIK(\d{10})/", str(row.get("source_url", "")))
    if cik and re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
        url = (
            f"https://www.sec.gov/Archives/edgar/data/{int(cik[1])}/"
            f"{accession.replace('-', '')}/{accession}-index.htm"
        )
        return f'<a href="{url}">{safe(accession)}</a>'
    return safe(accession)


def card(incident: dict[str, Any]) -> str:
    evidence = incident["evidence"]
    issue = evidence["exception"]
    old, new = issue["input"], issue["reference"]
    reason = safe(REASONS.get(issue["reason"], issue["reason"]))
    label = "Warehouse extract" if "extract_sha256" in evidence else "Previous filing value"
    events = (
        "".join(
            f"<li>{safe(e['at'])} · {safe(e['action'])} · {safe(e['owner'])}"
            f"<p>{safe(e['note'])}</p></li>"
            for e in incident["history"]
        )
        or "<li>No handoffs recorded.</li>"
    )
    findings = [
        safe(f["message"]) for source in evidence["sources"].values() for f in source["findings"]
    ]
    movement = ""
    if (
        new
        and old["unit"] == new["unit"]
        and issue["reason"] in {"VALUE_CHANGED", "VALUE_MISMATCH"}
    ):
        previous, current = Decimal(str(old["value"])), Decimal(str(new["value"]))
        if max(abs(v.adjusted()) for v in (previous, current)) < 25:
            change = current - previous
            delta = amount({"value": abs(change), "unit": new["unit"]})
            movement = f"<p>Reference is <b>{delta} {'lower' if change < 0 else 'higher'}</b>.</p>"
    owner = safe(incident["owner"] or "Unassigned")
    return f"""
    <article id="case-{incident["id"]}">
    <header><span>Incident {incident["id"]} · {safe(incident["ticker"])}</span>
    <span class="status">{safe(incident["status"].title())}</span></header>
    <h2>{reason}</h2>
    <p>{safe(incident["concept"].replace("_", " ").title())} ·
    {safe(old["period_start"])} to {safe(old["period_end"])}</p>
    <div class="pair"><section>{label}<strong>{amount(old)}</strong>{filing(old)}</section>
    <section>Reference filing<strong>{amount(new)}</strong>{filing(new)}</section></div>{movement}
    <p><b>Owner</b> {owner} &nbsp; · &nbsp; <b>Reference cutoff</b> {safe(evidence["as_of"])}</p>
    <details><summary>Evidence and review history</summary>
    <p>Bundle purpose: {safe(evidence["purpose"])}. Declaration status:
    {safe(evidence["declaration_status"])}. {" ".join(findings)}</p>
    <p>Reference usable from: {safe((new or {}).get("usable_from"))}.
    Timing basis: {safe((new or {}).get("availability_basis"))}.</p>
    <h3>Handoffs</h3><ul>{events}</ul></details></article>
    """


def write_review(account: Path, db: sqlite3.Connection) -> Path:
    with db:
        db.execute("BEGIN")
        entries = watch.bookmarks(db)
        incidents = [watch.details(db, i["id"]) for i in watch.inbox(db)]
    bookmarks = (
        "".join(
            f"<li><b>{safe(b['ticker'])}</b> · {safe(b['concept'].replace('_', ' '))}</li>"
            for b in entries
        )
        or "<li>No companies bookmarked.</li>"
    )
    cards = "".join(card(i) for i in incidents) or "<p>No incidents recorded in this account.</p>"
    active = sum(i["status"] != "resolved" for i in incidents)
    css = files("passport.templates").joinpath("review.css").read_text()
    page = f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{safe(account.name)} · Passport incident review</title><style>{css}</style>
    <main><div class="mast"><b>Passport</b><span>Account / {safe(account.name)}</span></div>
    <h1>Incident review</h1><p>{active} unresolved · {len(incidents)} total ·
    Snapshot {datetime.now(UTC):%Y-%m-%d %H:%M UTC}</p>
    <div class="layout"><aside><h3>Watchlist</h3><ul>{bookmarks}</ul></aside>
    <div>{cards}</div></div></main></html>"""
    output = account / ".passport" / "review.html"
    with NamedTemporaryFile(dir=output.parent, mode="w", encoding="utf-8", delete=False) as temp:
        temp.write(page)
    Path(temp.name).replace(output)
    return output
