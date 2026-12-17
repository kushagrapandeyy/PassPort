"""Render a portable, read-only account review from a consistent watch-store snapshot."""

import json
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


def research_notes(incident: dict[str, Any]) -> str:
    result = incident.get("investigation")
    if not result:
        return ""
    title = "Candidate explanation" if result["status"] == "candidate" else "Cause unresolved"
    verified = result.get("reference_fact")
    evidence = (
        (
            f"<p><b>Filing amount checked</b> · {amount(verified)} · "
            f"{safe(result.get('accession'))}</p>"
        )
        if verified
        else ""
    )
    fact = result.get("fact")
    if fact:
        groups = [
            m.split(":")[-1].removesuffix("Member")
            for m in fact["members"]
            if not m.startswith("us-gaap:")
        ]
        group = " · " + safe(", ".join(groups)) if groups else ""
        evidence += (
            f"<p><b>Discontinued operations{group}</b> · {amount(fact)}<br>"
            f"Reporting period {safe(fact['period_start'])} to {safe(fact['period_end'])}</p>"
            "<p>Confirm whether the dataset promises as-reported history or a later "
            "continuing-operations comparison before approving a backfill.</p>"
        )
    receipt = result.get("receipt")
    if receipt:
        evidence += (
            f'<a href="{safe(receipt["url"])}">Open SEC XBRL source</a>'
            f"<details><summary>Research receipt</summary><p>{safe(receipt['mode'])} · "
            f"retrieved {safe(receipt['retrieved_at'])}<br>SHA-256 {safe(receipt['sha256'])}"
            f"</p><pre>{safe(json.dumps(fact or verified, indent=2))}</pre></details>"
        )
    return (
        f'<section class="finding"><h3>{title}</h3><p>{safe(result["summary"])}</p>'
        f"{evidence}</section>"
    )


def instruments(incident: dict[str, Any]) -> str:
    result = incident.get("instrument_lookup")
    if not result:
        return ""
    items = "".join(
        f"<li><strong>{safe(row['name'])}</strong> · {safe(row['securityType'])} · "
        f"{safe(row['exchCode'])}<br>FIGI {safe(row['figi'])} · "
        f"Share class {safe(row['shareClassFIGI'])}</li>"
        for row in result["candidates"]
    )
    return (
        f"<section><h3>Instrument candidates</h3><p>OpenFIGI · "
        f"{safe(result['query']['exchCode'])} · retrieved {safe(result['retrieved_at'])}</p>"
        + (f"<ul>{items}</ul>" if items else "<p>No listed equity matched this query.</p>")
        + "<p>Current mapping; verify historical identity separately.</p></section>"
    )


def entities(incident: dict[str, Any]) -> str:
    result = incident.get("entity_lookup")
    if not result:
        return ""
    items = []
    for row in result["candidates"]:
        links = []
        for level, relations in row["parents"].items():
            for kind, url in relations.items():
                links.append(f'<a href="{safe(url)}">{safe(level)} · {safe(kind)}</a>')
        items.append(
            f"<li><strong>{safe(row['name'])}</strong> · {safe(row['jurisdiction'])}"
            f"<br>LEI {safe(row['lei'])} · registration {safe(row['registration'])}"
            f"<br>{' · '.join(links)}</li>"
        )
    return (
        f"<section><h3>Legal entity candidates</h3><p>GLEIF · {safe(result['query'])} · "
        f"{len(items)} of {safe(result['total'])} results · {safe(result['retrieved_at'])}</p>"
        f"<ul>{''.join(items)}</ul></section>"
    )


def card(incident: dict[str, Any], token: str = "", ai: bool = False, base: str = "") -> str:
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
    pending = "<p>ntfy delivery pending</p>" if incident.get("pending_notifications") else ""
    owner = safe(incident["owner"] or "Unassigned")
    ident = int(incident["id"])
    controls = ""
    if token:
        hidden = f'<input type="hidden" name="token" value="{safe(token)}">'
        controls = f"""
        <form method="post" action="{base}/incident/{ident}/investigate">{hidden}
        <button>Investigate filing</button></form>
        <a href="{base}/brief/{ident}">Download incident brief</a>"""
        if incident["status"] != "resolved":
            controls += f"""
            <details class="handoff"><summary>Assign, escalate or resolve</summary>
            <form method="post" action="{base}/incident/{ident}/update">{hidden}
            <input type="hidden" name="revision" value="{len(incident["history"])}">
            <label>Action <select name="action"><option value="take">Take ownership</option>
            <option value="escalate">Escalate</option><option value="resolve">Resolve</option>
            </select></label><label>Owner <input name="owner" required maxlength="200"></label>
            <label>Decision or handoff note <textarea name="note" maxlength="4000"></textarea>
            </label><button>Record decision</button></form></details>"""
        if not base:
            controls += f"""<details><summary>Check instrument identifiers</summary>
            <form method="post" action="{base}/incident/{ident}/instruments">{hidden}
            <label>OpenFIGI exchange code
            <input name="exchange" value="US" maxlength="8" required></label>
            <p>Send the ticker and exchange code to OpenFIGI to find listed equity candidates.</p>
            <button>Look up identifiers</button></form></details>"""
            controls += f"""<details><summary>Check legal entity and parents</summary>
            <form method="post" action="{base}/incident/{ident}/entities">{hidden}
            <label>Legal name <input name="name" required minlength="2" maxlength="200"></label>
            <button>Search GLEIF</button></form></details>"""
        if ai:
            controls += f"""<details><summary>Ask about this incident</summary>
            <form method="post" action="{base}/incident/{ident}/ask">{hidden}
            <label>Question <textarea name="question" required maxlength="1500"></textarea></label>
            <p>Send this question, the two observation values, filing identifiers, timing and
            investigation findings to OpenAI. Usage is billed to your configured API account.</p>
            <button>Send question to OpenAI</button></form></details>"""
    answers = "".join(
        f"<details><summary>{safe(a['question'])}</summary><p>{safe(a['answer'])}</p>"
        f"<p>Model commentary · {safe(a['model'])} · {safe(a['at'])}</p>"
        f"<pre>{safe(json.dumps(a['sources'], indent=2))}</pre></details>"
        for a in incident.get("answers", [])
    )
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
    {pending}
    {research_notes(incident)}{instruments(incident)}{entities(incident)}{answers}{controls}
    <details><summary>Evidence and review history</summary>
    <p>Bundle purpose: {safe(evidence["purpose"])}. Declaration status:
    {safe(evidence["declaration_status"])}. {" ".join(findings)}</p>
    <p>Reference usable from: {safe((new or {}).get("usable_from"))}.
    Timing basis: {safe((new or {}).get("availability_basis"))}.</p>
    <h3>Handoffs</h3><ul>{events}</ul></details></article>
    """


def review_page(
    account: Path,
    db: sqlite3.Connection,
    token: str = "",
    ident: int | None = None,
    ai: bool = False,
    practice: bool = False,
) -> str:
    with db:
        db.execute("BEGIN")
        entries = watch.bookmarks(db)
        incidents = (
            [watch.details(db, ident)]
            if ident is not None
            else [watch.details(db, i["id"]) for i in watch.inbox(db)]
        )
        if ident is not None:
            entries = [b for b in entries if b["ticker"] == incidents[0]["ticker"]]
    bookmarks = (
        "".join(
            f"<li><b>{safe(b['ticker'])}</b> · {safe(b['concept'].replace('_', ' '))}</li>"
            for b in entries
        )
        or "<li>No companies bookmarked.</li>"
    )
    cards = (
        "".join(card(i, token, ai, "/example" if practice else "") for i in incidents)
        or "<p>No incidents recorded in this account.</p>"
    )
    active = sum(i["status"] != "resolved" for i in incidents)
    css = files("passport.templates").joinpath("review.css").read_text()
    title = "Investigation desk" if token else ("Incident brief" if ident else "Incident review")
    nav = ""
    welcome = ""
    if token:
        if practice:
            nav = '<a href="/">Return to my workspace</a>'
            title = "Practice incident"
            welcome = (
                "<p>Explore the Etsy filing and try a handoff in this separate practice desk.</p>"
            )
        else:
            nav = '<a href="/setup">Workspace setup</a>'
            sample = (
                f'<form method="post" action="/setup/example"><input type="hidden" '
                f'name="token" value="{safe(token)}">'
                "<button>Explore offline example</button></form>"
            )
            if not entries and not incidents:
                title = "Your research desk"
                welcome = (
                    "<article><h2>Check a file</h2>"
                    '<p><a href="/setup#prepare">Check at a historical date</a> · '
                    '<a href="/setup#snapshots">Match a saved snapshot</a></p>'
                    '<a href="/setup">Open workspace setup and offline examples</a></article>'
                    "<details><summary>Practice an incident handoff</summary>"
                    + sample
                    + "</details>"
                )
            else:
                welcome = (
                    "<details><summary>Explore the practice desk</summary>" + sample + "</details>"
                )
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{safe(account.name)} · Passport incident review</title><style>{css}</style>
    <main><div class="mast"><b>Passport</b><span>Account / {safe(account.name)}</span>{nav}</div>
    <h1>{title}</h1><p>{active} unresolved · {len(incidents)} total ·
    Snapshot {datetime.now(UTC):%Y-%m-%d %H:%M UTC}</p>{welcome}
    <div class="layout"><aside><h3>Watchlist</h3><ul>{bookmarks}</ul></aside>
    <div>{cards}</div></div></main></html>"""


def write_review(account: Path, db: sqlite3.Connection) -> Path:
    page = review_page(account, db)
    output = account / ".passport" / "review.html"
    with NamedTemporaryFile(dir=output.parent, mode="w", encoding="utf-8", delete=False) as temp:
        temp.write(page)
    Path(temp.name).replace(output)
    return output
