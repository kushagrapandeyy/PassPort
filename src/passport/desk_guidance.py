"""Read-only guided jobs for the existing loopback workspace."""

import json
import re
import shlex
from html import escape
from pathlib import Path
from typing import Any

from passport.comparison import compare_bundles
from passport.filing_demo_replay import render, replay
from passport.ux_actions import FRONT_DOORS, JOBS
from passport.verify import verify_rows

READ_ONLY_ACTIONS = {"public-example", "proof-plan", "proof-check", "snapshot-compare", "bundle"}
CSV_TEMPLATE = (
    "series_id,period_start,period_end,value,unit,rounded_to\n"
    "edgar:COST:revenue:annual,2022-08-29,2023-09-03,242290,USDm,\n"
)


def form(token: str, action: str, contents: str, button: str) -> str:
    return (
        f'<form method="post" action="/setup/{action}">'
        f'<input type="hidden" name="token" value="{escape(token)}">{contents}'
        f"<button>{escape(button)}</button></form>"
    )


def field(
    label: str, name: str, kind: str = "text", required: bool = True, *, value: str = ""
) -> str:
    return (
        f'<label>{escape(label)}<input type="{kind}" name="{name}" value="{escape(value)}" '
        f'{"required" if required else ""} autocomplete="off"></label>'
    )


def details(title: str, content: str) -> str:
    return f"<details><summary>{escape(title)}</summary>{content}</details>"


def proof_form(token: str) -> str:
    return form(
        token,
        "proof-plan",
        field("Absolute path to the evidence project", "project")
        + field("CSV path inside this project (e.g. inputs/fundamentals.csv)", "csv")
        + field("As of (New York date or timestamp with UTC offset)", "cutoff"),
        "Preview historical check",
    )


def introduction(token: str) -> str:
    return f"""<nav aria-label="Tasks"><a href="#prepare">Check at a historical date</a> ·
    <a href="#snapshots">Match a saved snapshot</a> ·
    <a href="#monitor">Monitor and review</a> · <a href="#sources">Other data sources</a></nav>
    <article><h2>{FRONT_DOORS["demo"]}</h2>
    <p>Trace Berkshire and Hertz figures to archived public SEC cells. Offline, read-only.</p>
    {form(token, "public-example", "", "Replay public filings")}</article>"""


def section(index: int, anchor: str, contents: str) -> str:
    job = JOBS[index]
    return (
        f'<section id="{anchor}"><header><h2>{escape(job.title)}</h2>'
        f'<span class="status">{escape(job.effects)}</span></header>'
        f"<p>{escape(job.detail)}</p>{contents}</section>"
    )


def template_and_plan(token: str) -> str:
    return (
        "<h3>Check at a historical date</h3>"
        "<p>Choose a project separately from the desk account. Enter the fiscal dates exactly as "
        "filed and include the submitted currency scale. A calendar date covers the whole day "
        "in New York. Historical proof requires an explicit cutoff.</p>"
        f"<details><summary>CSV template</summary><pre>{CSV_TEMPLATE}</pre></details>"
        + proof_form(token)
    )


def compare_form(token: str) -> str:
    return form(
        token,
        "snapshot-compare",
        field("Earlier bundle directory (absolute path)", "before")
        + field("Later bundle directory (absolute path)", "after"),
        "Compare saved snapshots",
    )


def directory(raw: str) -> Path:
    path = Path(raw)
    if (
        not path.is_absolute()
        or raw.startswith(("//", "\\\\"))
        or ".." in path.parts
        or any(ord(c) < 32 for c in raw)
    ):
        raise ValueError("Choose an absolute local directory.")
    return path.resolve()


def project_extract(project: Path, raw: str) -> Path:
    name = Path(raw)
    if not raw or name.is_absolute() or name.suffix.lower() != ".csv":
        raise ValueError("Choose a relative .csv file inside the selected project.")
    path = (project / name).resolve()
    if not path.is_relative_to(project) or not path.is_file():
        raise ValueError("Choose an existing regular CSV inside the selected project.")
    return path


def receipt(data: Any) -> str:
    return "<pre>" + escape(json.dumps(data, indent=2, ensure_ascii=False, default=str)) + "</pre>"


def hidden(values: dict[str, str]) -> str:
    return "".join(
        f'<input type="hidden" name="{name}" value="{escape(value)}">'
        for name, value in values.items()
    )


def proof_summary(report: dict[str, Any], project: Path) -> tuple[str, str]:
    cutoff = report["cutoff"]
    body = (
        f"<p>Evidence project {escape(str(project))}. Usability boundary "
        f"{escape(cutoff['comparator'])} {escape(cutoff['utc_boundary'])}. "
        f"Declaration {escape(report['declaration_status'])}.</p>"
    )
    if report["run_status"] != "OK":
        return "Historical check stopped · zero rows scored", body + (
            "<p>Source owner: resolve the following findings before checking this file.</p>"
            + "".join("<p>" + escape(f["message"]) + "</p>" for f in report["findings"])
        )
    flagged = sum(not row["status"].startswith("MATCH_") for row in report["rows"])
    for row in report["rows"]:
        text = (
            f"<h3>Line {row['line']} · {escape(row['status'])}</h3>"
            f"<p>{escape(row['series_id'])} · {escape(row['period_start'])} "
            f"through {escape(row['period_end'])}. Submitted {escape(row['input_value'])} "
            f"{escape(row['input_unit'])}.</p><p>{escape(row['explanation'])}</p>"
        )
        ref = row["reference"]
        if ref:
            text += (
                f"<p>Reported {escape(ref['value_usd'])} USD. Filed cell "
                f"{escape(ref['line_label'])}, row {ref['statement_row']}, column "
                f"{ref['statement_column']}. "
                f'<a href="{escape(ref["statement_url"])}">{escape(ref["accession"])}</a>'
                f" · usable {escape(ref['usable_from'])}.</p>"
            )
            if row["delta_usd"] is not None:
                text += f"<p>Submitted minus reported: {escape(row['delta_usd'])} USD.</p>"
        handoff = {"project": str(project), "cutoff": cutoff, **row}
        body += (
            "<article>"
            + text
            + details("Candidate trace and receipt IDs", receipt(handoff))
            + "</article>"
        )
    decision = (
        f"{flagged} rows need review · send the evidence to the accounting reviewer"
        if flagged
        else "All submitted rows match the cited filing cells"
    )
    return decision, body


def guided(action: str, fields: dict[str, list[str]], token: str) -> tuple[str, str]:
    def val(key: str) -> str:
        if len(fields.get(key, [])) != 1:
            raise ValueError(f"Supply one {key}.")
        return fields[key][0].strip()

    if action == "public-example":
        report = replay()
        body = "<pre>" + escape(render(report)) + "</pre>"
        return "Public filing replay · six statement receipts", (
            body
            + details("Inspect receipts", receipt(report["receipts"]))
            + '<p><a href="#prepare">Preview a check with your own project</a></p>'
        )
    if action == "snapshot-compare":
        before, after = directory(val("before")), directory(val("after"))
        comparison = compare_bundles(before, after)
        return "Snapshot comparison · later minus earlier", (
            "<p>EVIDENCE_CHANGED means the filing, clock or receipt changed while the value "
            "stayed the same. This comparison uses the two saved snapshots.</p>"
            + receipt(comparison["counts"])
            + details("Inspect observation changes", receipt(comparison["observations"]))
        )
    if action not in {"proof-plan", "proof-check"}:
        raise ValueError("Unknown guided job.")
    project = directory(val("project"))
    name, cutoff = val("csv"), val("cutoff")
    extract = project_extract(project, name)
    if action == "proof-check":
        proof = verify_rows(extract, project=project, as_of=cutoff)
        return proof_summary(proof, project)
    from passport.verify_plan import verification_plan

    plan = verification_plan(extract, project=project, as_of=cutoff)
    checks = "".join("<li>" + escape(check["message"]) + "</li>" for check in plan["checks"])
    actions = "".join("<li>" + escape(step) + "</li>" for step in plan["next_actions"])
    body = (
        f"<p>Evidence project {escape(str(project))} · requested cutoff {escape(cutoff)}</p>"
        f"<ul>{checks}</ul><ol>{actions}</ol>"
        + details("Readiness, filing windows and effects", receipt(plan))
    )
    if plan["state"] == "needs_preparation":
        for window in plan["context"]["evidence_windows"]:
            for metric in window["metrics"]:
                body += details(
                    f"Prepare {window['ticker']} {metric} evidence",
                    preparation_form(
                        token,
                        project=str(project),
                        ticker=window["ticker"],
                        cik=window.get("cik", ""),
                        concept=metric,
                        start=window["required_start"],
                        end=window["required_end"],
                    ),
                )
    if plan["state"] == "ready":
        body += form(
            token,
            "proof-check",
            hidden({"project": str(project), "csv": name, "cutoff": cutoff}),
            "Run read-only filing check",
        )
    return "Historical check preview · " + plan["state"], body


def preparation_form(
    token: str,
    *,
    project: str = "",
    ticker: str = "",
    cik: str = "",
    concept: str = "",
    start: str = "",
    end: str = "",
) -> str:
    choices = "".join(
        f'<option value="{key}"{" selected" if key == concept else ""}>{label}</option>'
        for key, label in (
            ("", "Choose metric"),
            ("revenue", "Revenue"),
            ("operating_income", "Operating income"),
        )
    )
    return form(
        token,
        "prepare-collection",
        field("Evidence project (absolute path)", "project", value=project)
        + field("Issuer ticker", "ticker", value=ticker)
        + field("SEC CIK", "cik", value=cik)
        + '<label>Metric<select name="concept" required>'
        + choices
        + "</select></label>"
        + field("First filing date", "start", "date", value=start)
        + field("Last filing date", "end", "date", value=end),
        "Preview preparation step",
    )


def collection_step(
    project_raw: str, ticker: str, cik: str, concept: str, start: str, end: str
) -> str:
    """Show a copyable manual preparation step. The desk executes nothing."""
    from datetime import date

    from passport.connectors.edgar import TAGS

    project = directory(project_raw)
    ticker = ticker.upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9.-]{0,19}", ticker):
        raise ValueError("Enter the issuer's SEC ticker.")
    if not re.fullmatch(r"[0-9]{1,10}", cik) or int(cik) == 0 or concept not in TAGS:
        raise ValueError("Enter the issuer's positive CIK and a supported SEC metric.")
    start = date.fromisoformat(start).isoformat()
    end = date.fromisoformat(end).isoformat()
    if start > end:
        raise ValueError("Enter a filing window in chronological order.")
    command: list[str] = []
    if not (project / "passport.yaml").is_file():
        command = ["passport", "init", str(project)]
        effects = "Create local project templates. The source owner reviews the declaration."
    else:
        command, effects = _archive_step(project, ticker, cik, concept, start, end)
    next_step = (
        "<p>Next terminal step (POSIX shell)</p><pre>" + escape(shlex.join(command)) + "</pre>"
        if command
        else ""
    )
    return (
        f"<p>{escape(ticker)} · CIK {escape(cik)} · {escape(concept)} · filing window "
        f"{escape(start)} through {escape(end)}. {escape(effects)}</p>"
        + next_step
        + "<p>After any manual step, preview again. Opening this plan sends no requests, "
        "writes no receipts and activates no inventory.</p>"
    )


def _archive_step(
    project: Path, ticker: str, cik: str, concept: str, start: str, end: str
) -> tuple[list[str], str]:
    from datetime import date

    import duckdb

    from passport.config import load_config
    from passport.connectors.edgar import TAGS
    from passport.filing_proof import accession_base
    from passport.verify_inventory import Inventory

    config = load_config(project)
    try:
        contact = config.require_client_label()
    except ValueError:
        contact = ""
    has_contact = re.search(r"[^\s@]+@[^\s@]+\.[^\s@]+", contact) is not None
    contact_step: tuple[list[str], str] = (
        [],
        "Before a live request, set an identifying PASSPORT_USER_AGENT with a contact "
        "email in this evidence project's .env.local and preview again.",
    )
    db_path = config.storage_dir(project) / "passport.duckdb"
    if not db_path.is_file():
        return ["passport", "init", str(project)], "Initialize this project's local store."
    with duckdb.connect(str(db_path), read_only=True) as db:
        db.execute("SET TimeZone='UTC'")
        db.execute("BEGIN")
        filings_url = f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json"
        captured = db.execute(
            "SELECT count(*) FROM fetch_event WHERE source_id='sec-edgar' AND url=? "
            "AND http_status=200",
            [filings_url],
        ).fetchone()
        if not captured or not captured[0]:
            if not has_contact:
                return contact_step
            return (
                [
                    "passport",
                    "fetch",
                    "edgar",
                    "--ticker",
                    ticker,
                    "--cik",
                    cik,
                    "--concept",
                    concept,
                    "--project",
                    str(project),
                ],
                f"No main SEC submissions receipt. This step requests submissions, linked "
                f"history pages and {len(TAGS[concept])} companyconcept endpoints. It writes "
                "receipts and observations. The SEC endpoints return full filing history.",
            )
        freeze = [
            "passport",
            "freeze-inventory",
            ticker,
            "--cik",
            cik,
            "--start",
            start,
            "--end",
            end,
            "--project",
            str(project),
        ]
        inv = Inventory.load(db, ticker)
        if (
            inv is None
            or inv.start > date.fromisoformat(start)
            or inv.end < date.fromisoformat(end)
        ):
            return (
                freeze,
                "Submissions captured. Freeze this filing window to pin existing receipts "
                "and activate the local inventory. Coverage may be partial.",
            )
        if int(inv.cik) != int(cik):
            return (
                [],
                "The supplied CIK conflicts with the active inventory. "
                "Ask the source owner to confirm issuer identity.",
            )
        coverage = f"Inventory {inv.ident}; {len(inv.filings)} listed periodic filings. "
        if not inv.complete:
            return (
                [],
                coverage + "Coverage is partial. Inspect the main submissions receipt "
                "and its linked history pages with the source owner before refreezing.",
            )
        for filing in inv.filings:
            if not start <= filing.filed.isoformat() <= end:
                continue
            base = accession_base(inv.cik, filing.accession)
            index = base + "index.json"
            if index in inv.manifest["sources"]:
                continue
            new = db.execute(
                "SELECT 1 FROM fetch_event WHERE source_id='sec-edgar' AND url=? "
                "AND http_status=200 LIMIT 1",
                [index],
            ).fetchone()
            if new:
                return (
                    freeze,
                    coverage + "New filing receipts are available. Activate them "
                    "by refreezing the local inventory.",
                )
            direct = db.execute(
                "SELECT 1 FROM observation WHERE vintage_id=? AND series_id IN (?,?,?) "
                "AND NOT derived LIMIT 1",
                [
                    filing.accession,
                    *(
                        "edgar:" + ticker + ":" + concept + suffix
                        for suffix in ("", ":annual", ":nine_months")
                    ),
                ],
            ).fetchone()
            if direct is None:
                return (
                    [],
                    coverage + f"Source owner: inspect {filing.accession}. "
                    "No directly ingested key is available to the filing-proof collector. "
                    "Retain review until that accession can be resolved.",
                )
            if not has_contact:
                return contact_step
            return (
                [
                    "passport",
                    "fetch",
                    "filing-proof",
                    ticker,
                    filing.accession,
                    "--cik",
                    cik,
                    "--concept",
                    concept,
                    "--project",
                    str(project),
                ],
                coverage + f"Missing accession-local index for {filing.accession}. The manual "
                "step requests its SEC directory, filing index, filing summary, primary "
                "statement and available instance. It stores receipts before a separate freeze.",
            )
        return (
            [],
            coverage + "The window has retained filing indexes. Run the historical check "
            "for the exact CSV intervals and inspect any unresolved candidate or missing document.",
        )
