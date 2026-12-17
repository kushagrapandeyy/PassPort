"""Read-only, cutoff-aware verification against accession-level statement proof."""

import hashlib
import re
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timedelta
from decimal import Decimal
from html import escape
from importlib.metadata import version
from pathlib import Path
from typing import Any

import duckdb
import yaml
from lxml import etree

from passport._version import __version__
from passport.config import load_config
from passport.connectors.edgar import ET, usable_time
from passport.feed import checksum
from passport.filing_proof import MAPPING
from passport.passport_.gate import gate
from passport.passport_.schema import Passport
from passport.store.duck import SCHEMA_VERSION
from passport.verify_archive import inspect
from passport.verify_input import UNIT_SCALE, InputRow, parse_csv, parse_cutoff, score
from passport.verify_inventory import IntegrityError, Inventory
from passport.verify_selection import POLICY, Candidate, ProofState, select

Record = dict[str, Any]
REASONS = {
    "UNIT_MISMATCH": "The input or reference unit is outside the supported USD scales.",
    "UNKNOWN_SERIES": "This project contains no catalog entry for the submitted series.",
    "MISSING_REFERENCE": "No eligible local observation for this exact fiscal interval and cutoff.",
    "REVIEW_AMBIGUOUS": "Multiple cells or equally ranked filings prevent a unique citation.",
    "REVIEW_DERIVED": "This quarter is calculated from annual and nine-month parents.",
    "REVIEW_EVIDENCE": "Check inventory coverage, filing acceptance and candidate evidence.",
    "MATCH_EXACT": "The normalized input equals the reported fact.",
    "MATCH_ROUNDED": "The reported fact rounds to the submitted amount using ties-to-even.",
    "VALUE_MISMATCH": "Submitted and reported values differ under the requested rounding rule.",
}


def records(db: duckdb.DuckDBPyConnection, sql: str, params: list[Any]) -> list[Record]:
    cursor = db.execute(sql, params)
    columns = [col[0] for col in cursor.description]
    return [dict(zip(columns, r, strict=True)) for r in cursor.fetchall()]


class Evidence:
    def __init__(self, db: duckdb.DuckDBPyConnection) -> None:
        self.db = db
        self.checked: set[str] = set()
        self.inventories: dict[str, Inventory | None] = {}
        self.qualified: dict[tuple[Any, ...], Candidate] = {}

    def receipt(self, fetch_id: str, url: str | None = None) -> Record:
        row = self.db.execute(
            """SELECT f.url,blob_hash,body_path,response_received_at,source_id,http_status
            FROM fetch_event f JOIN content_blob USING(blob_hash) WHERE fetch_id=?""",
            [fetch_id],
        ).fetchone()
        if not row or row[4:] != ("sec-edgar", 200) or (url is not None and row[0] != url):
            raise IntegrityError("Invalid SEC receipt or filing URL.")
        address, digest, path, stamp, *_ = row
        if not re.fullmatch(
            r"https://(?:data\.sec\.gov/api/xbrl/companyconcept/CIK[0-9]{10}/us-gaap/[\w]+\.json"
            r"|www\.sec\.gov/Archives/edgar/data/[0-9]+/[0-9]+/[\w.-]+)",
            address,
        ):
            raise IntegrityError("Invalid SEC observation or archive URL.")
        if digest not in self.checked:
            if checksum(Path(path)) != digest:
                raise IntegrityError("Stored SEC bytes failed their SHA-256 check.")
            self.checked.add(digest)
        return dict(fetch_id=fetch_id, url=address, sha256=digest, retrieved_at=stamp.isoformat())

    def validate_observation(self, o: Record) -> None:
        receipt = self.receipt(o["fetch_id"])
        time = o["usable_from"]
        obs = o["observed_at"]
        if (
            o["timing_policy"] != "sec_conservative_v1"
            or o["period_end"] > time.date()
            or (
                obs is not None
                and (obs > time or (not o["derived"] and usable_time(o["period_end"], obs) != time))
            )
            or (
                o["availability_basis"] == "verified"
                and datetime.fromisoformat(receipt["retrieved_at"]) > time
            )
        ):
            raise IntegrityError("Invalid SEC observation timeline.")
        key = [o[k] for k in ("series_id", "period_start", "period_end", "vintage_id")]
        if o["derived"]:
            parents = records(
                self.db,
                """SELECT p.*,d.role FROM derivation_input d
                JOIN observation p ON (p.series_id,p.period_start,p.period_end,p.vintage_id)=
                (d.input_series_id,d.input_period_start,d.input_period_end,d.input_vintage_id)
                WHERE (d.series_id,d.period_start,d.period_end,d.vintage_id)=(?,?,?,?)
                ORDER BY role""",
                key,
            )
            if [p["role"] for p in parents] != ["annual", "ytd_9m"]:
                raise IntegrityError(
                    "Invalid derived lineage: expected annual and nine-month inputs."
                )
            annual, ytd = parents
            if (
                any(p["derived"] or p["usable_from"] > time for p in parents)
                or max(p["usable_from"] for p in parents) != time
                or annual["period_end"] != o["period_end"]
                or annual["period_start"] != ytd["period_start"]
                or o["period_start"].toordinal() != ytd["period_end"].toordinal() + 1
                or [p["series_id"] for p in parents]
                != [o["series_id"] + ":annual", o["series_id"] + ":nine_months"]
            ):
                raise IntegrityError("Invalid derived fiscal interval or parent timing.")
            for parent in parents:
                self.validate_observation(parent)


def verify_one(
    row: InputRow,
    db: duckdb.DuckDBPyConnection,
    evidence: Evidence,
    cutoff: datetime,
    comparator: str,
) -> Record:
    output: Record = dict(
        line=row.line,
        series_id=row.series_id,
        period_start=row.start.isoformat(),
        period_end=row.end.isoformat(),
        input_value=row.value_text,
        input_unit=row.unit_text,
        rounded_to=str(row.quantum) if row.quantum is not None else None,
        rounding_rule="half_even" if row.quantum else "exact",
        quantum_usd=None,
        tolerance_usd=None,
        delta_usd=None,
        input_usd=None,
        reference=None,
        cik=None,
    )

    def finish(status: str) -> Record:
        return {**output, "status": status, "reason_code": status, "explanation": REASONS[status]}

    output.update(
        inventory_id=None,
        inventory_state="unknown",
        selection_state="unresolved",
        selection_policy_version=POLICY,
        candidate_trace=[],
    )
    if row.unit not in UNIT_SCALE:
        return finish("UNIT_MISMATCH")
    _, ticker, concept, *frequency = row.series_id.split(":")
    if ticker not in evidence.inventories:
        evidence.inventories[ticker] = Inventory.load(db, ticker)
    inventory = evidence.inventories[ticker]
    catalog = db.execute(
        "SELECT passport_id FROM series WHERE series_id=?", [row.series_id]
    ).fetchone()
    if not inventory and not catalog:
        return finish("UNKNOWN_SERIES")
    if catalog and catalog[0] != "sec-edgar":
        raise IntegrityError("Series belongs to an unexpected source.")
    observations = records(
        db,
        f"""SELECT * FROM observation
        WHERE (series_id,period_start,period_end)=(?,?,?) AND usable_from {comparator} ?
        ORDER BY vintage_id""",
        [row.series_id, row.start, row.end, cutoff],
    )
    for observation in observations:
        evidence.validate_observation(observation)
    if inventory is None:
        return finish("REVIEW_EVIDENCE")
    date_checked = (
        ((cutoff - timedelta(microseconds=1)) if comparator == "<" else cutoff)
        .astimezone(ET)
        .date()
    )
    complete = inventory.complete and inventory.start <= row.end and inventory.end >= date_checked
    output.update(
        inventory_id=inventory.ident,
        cik=inventory.manifest["cik"],
        inventory_state="complete_for_window" if complete else "partial",
    )
    candidates = []
    for filing in inventory.filings:
        if not filing.eligible_at(row.end, cutoff, comparator, date_checked):
            continue
        if filing.accepted is None:
            candidates.append(
                Candidate(filing.accession, None, None, ProofState.UNRESOLVED, "MISSING_ACCEPTANCE")
            )
            continue
        cache_key = (
            inventory.ident,
            filing.accession,
            concept,
            tuple(frequency),
            row.start,
            row.end,
        )
        if cache_key not in evidence.qualified:
            evidence.qualified[cache_key] = inspect(
                inventory, filing, concept, row.start, row.end, frequency == ["annual"]
            )
        candidates.append(evidence.qualified[cache_key])
    accessions = {c.accession for c in candidates}
    filings = {f.accession: f for f in inventory.filings}
    direct = {o["vintage_id"] for o in observations if not o["derived"]}
    for observation in observations:
        receipt = evidence.receipt(observation["fetch_id"])
        matched = re.search(r"/CIK(\d{10})/", receipt["url"])
        if matched and matched[1] != inventory.manifest["cik"]:
            raise IntegrityError("Observation CIK conflicts with the frozen issuer identity.")
        official = filings.get(observation["vintage_id"])
        if official and not observation["derived"] and official.accepted is not None:
            if observation["observed_at"] is not None and (
                observation["observed_at"] != official.accepted
                or observation["usable_from"] != official.usable
            ):
                raise IntegrityError("Observation timing conflicts with the submissions receipt.")
            if official.usable > cutoff or (comparator == "<" and official.usable == cutoff):
                continue
        if observation["derived"]:
            if not direct and not any(c.state == ProofState.QUALIFIED for c in candidates):
                candidates.append(
                    Candidate(
                        observation["vintage_id"],
                        observation["usable_from"],
                        None,
                        ProofState.UNRESOLVED,
                        "REVIEW_DERIVED",
                    )
                )
        elif observation["vintage_id"] not in accessions:
            candidates.append(
                Candidate(
                    observation["vintage_id"],
                    observation["usable_from"],
                    observation["observed_at"],
                    ProofState.UNRESOLVED,
                    "UNLISTED_OBSERVATION",
                )
            )
    result = select(candidates, complete=complete)
    output.update(
        reference=result.reference,
        selection_state=result.state,
        candidate_trace=[c.trace() for c in sorted(candidates, key=lambda c: c.accession)],
    )
    if result.reference is None:
        return finish(result.reason)
    ref = result.reference
    outcome = score(row.value, row.unit, row.quantum, Decimal(ref["value_usd"]))
    output.update(outcome)
    return finish(str(outcome["status"]))


def verify_rows(extract: str | Path, *, project: str | Path = ".", as_of: str) -> Record:
    """Verify a complete CSV in order against one immutable database snapshot."""
    return verify_bytes(Path(extract).read_bytes(), project=project, as_of=as_of)


def verify_bytes(body: bytes, *, project: str | Path = ".", as_of: str) -> Record:
    """Apply the same verification contract to an in-memory CSV."""
    project = Path(project)
    rows = parse_csv(body)
    cutoff, op, tz = parse_cutoff(as_of)
    report: Record = dict(
        verification_version=1,
        run_status="INVALID",
        input_sha256=hashlib.sha256(body).hexdigest(),
        cutoff=dict(raw=as_of, utc_boundary=cutoff.isoformat(), timezone=tz, comparator=op),
        policy_versions=dict(
            timing="sec_conservative_v1",
            calendar="holidays-" + version("holidays"),
            mapping=MAPPING,
            selection=POLICY,
            rounding="half_even_v1",
            schema=1,
            passport=__version__,
        ),
        declaration_status="UNCHECKED",
        findings=[],
        counts={"checked": 0, "by_outcome": {}},
        rows=[],
    )
    try:
        declaration = Passport.model_validate(
            yaml.safe_load((project / "passports/edgar.yaml").read_bytes())
        )
        if declaration.source.id != "sec-edgar":
            raise IntegrityError("Expected sec-edgar source declaration.")
        report["findings"] = [asdict(f) for f in gate(declaration)]
        if report["findings"]:
            report.update(run_status="BLOCKED", declaration_status="BLOCKED")
            return report
        report["declaration_status"] = "PASS"
        path = load_config(project).storage_dir(project) / "passport.duckdb"
        with duckdb.connect(str(path), read_only=True) as db:
            db.execute("SET TimeZone='UTC'")
            db.execute("BEGIN")
            schema = db.execute("SELECT max(version) FROM schema_version").fetchone()
            if not schema or schema[0] not in (1, SCHEMA_VERSION):
                raise IntegrityError(
                    "Unsupported DuckDB schema. Use a compatible Passport release."
                )
            evidence = Evidence(db)
            result = [verify_one(r, db, evidence, cutoff, op) for r in rows]
            db.execute("COMMIT")
        counts = dict(sorted(Counter(r["status"] for r in result).items()))
        report.update(
            run_status="OK", rows=result, counts=dict(checked=len(result), by_outcome=counts)
        )
    except IntegrityError as exc:
        report["findings"] = [dict(code="INVALID_EVIDENCE", message=str(exc))]
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        ArithmeticError,
        duckdb.Error,
        yaml.YAMLError,
        etree.LxmlError,
    ):
        report["findings"] = [
            dict(
                code="INVALID_SOURCE",
                message=(
                    "Check project configuration, declaration, filing clocks, lineage and hashes. "
                    "Restore intact evidence or repeat collection."
                ),
            )
        ]
    return report


def markdown(report: Record) -> str:
    def safe(value: Any) -> str:
        return (
            re.sub(r"([^\w\s])", r"\\\1", escape(str(value))).replace("\n", " ").replace("\r", " ")
        )

    cutoff = report["cutoff"]
    flagged = [r for r in report["rows"] if not r["status"].startswith("MATCH_")]
    if report["run_status"] == "BLOCKED":
        decision = "Source declaration blocked. Ask the source owner to review the findings."
    elif report["run_status"] != "OK":
        decision = "Verification stopped. Ask the source owner to check the local evidence."
    elif flagged:
        decision = (
            "One row needs attention."
            if len(flagged) == 1
            else f"{len(flagged)} rows need attention."
        ) + " See the reviewer handoff below."
    else:
        decision = "All submitted rows match their cited filing cells."
    lines = [
        "# Passport verification",
        "",
        decision,
        f"Run {report['run_status']} · {report['counts']['checked']} rows checked.",
        f"Cutoff {safe(cutoff['raw'])} · usable time `{cutoff['comparator']}` "
        f"{cutoff['utc_boundary']} · Declaration {report['declaration_status']}.",
        "",
    ]
    for status, count in report["counts"]["by_outcome"].items():
        lines.append(f"- {status} · {count}")
    for finding in report["findings"]:
        lines.append(safe(finding["message"]))
    actions = {
        "VALUE_MISMATCH": "Accounting reviewer: compare the source cell and the submitted scale.",
        "UNIT_MISMATCH": "Data owner: check the submitted scale against USD, USDk or USDm.",
        "UNKNOWN_SERIES": "Source owner: check the issuer and metric in the chosen project.",
        "MISSING_REFERENCE": "Source owner: inspect filing coverage for this interval and cutoff.",
        "REVIEW_DERIVED": "Accounting reviewer: locate a directly reported quarterly cell.",
        "REVIEW_AMBIGUOUS": "Accounting reviewer: inspect the competing statement cells.",
        "REVIEW_EVIDENCE": "Source owner: inspect inventory coverage and unresolved filings.",
    }
    for row in flagged:
        status = row["status"]
        lines.extend(
            [
                "",
                f"## Line {row['line']} · {status}",
                actions.get(status, "Source owner: inspect the row and its evidence."),
                f"{safe(row['series_id'])} · {row['period_start']} to {row['period_end']}",
                f"Submitted {safe(row['input_value'])} {safe(row['input_unit'])}. "
                f"{row['explanation']}",
            ]
        )
        ref = row["reference"]
        if ref:
            lines.append(f"Reported {safe(ref['value_usd'])} USD.")
            if row["delta_usd"] is not None:
                lines.append(
                    f"Signed difference {row['delta_usd']} USD (submitted minus reported)."
                )
            lines.append(
                f"[{ref['accession']}]({ref['statement_url']}) · {safe(ref['line_label'])} · "
                f"{safe(ref['fiscal_column'])} · row {ref['statement_row']}, "
                f"column {ref['statement_column']} · accepted {ref['accepted_at']}"
                f" · usable {ref['usable_from']}."
            )
            if ref.get("scope_note"):
                lines.append(safe(ref["scope_note"]))
        trace = row["candidate_trace"]
        if not row["inventory_id"] and not ref and not trace:
            lines.append("No frozen inventory identified for this row.")
            continue
        lines.extend(["", "<details><summary>Candidate and receipt details</summary>", ""])
        lines.append(f"Inventory `{row['inventory_id'] or 'unknown'}` · {row['inventory_state']}")
        for candidate in trace:
            lines.append(
                f"- {candidate['accession']} · {candidate['status']} · {candidate['reason_code']}"
            )
        if ref:
            if ref.get("context_id"):
                lines.append(f"XBRL context {safe(ref['context_id'])}.")
            for name, receipt in ref["receipts"].items():
                lines.append(
                    f"- {safe(name)} · `{receipt['fetch_id']}` · SHA-256 `{receipt['sha256']}`"
                )
        lines.extend(["", "</details>"])
    matched = [r for r in report["rows"] if r["status"].startswith("MATCH_") and r["reference"]]
    if matched:
        lines.extend(["", "<details><summary>Matched filing cells</summary>", ""])
        for row in matched:
            ref = row["reference"]
            lines.append(
                f"- Line {row['line']} · {safe(row['series_id'])} "
                f"· {row['period_start']} to {row['period_end']} · "
                f"[{ref['accession']}]({ref['statement_url']}) "
                f"· row {ref['statement_row']}, column {ref['statement_column']} "
                f"· {safe(ref['value_usd'])} USD."
            )
        lines.extend(["", "</details>"])
    return "\n".join(lines) + "\n"
