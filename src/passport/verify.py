"""Read-only, cutoff-aware verification against accession-level statement proof."""

import hashlib
import json
import re
from collections import Counter
from dataclasses import asdict
from datetime import date, datetime
from decimal import Decimal
from html import escape
from importlib.metadata import version
from pathlib import Path
from typing import Any

import duckdb
import yaml

from passport._version import __version__
from passport.config import load_config
from passport.connectors.edgar import usable_time
from passport.feed import VINTAGE_RANK, checksum
from passport.filing_proof import BERKSHIRE_FY2016, MAPPING, accession_base
from passport.passport_.gate import gate
from passport.passport_.schema import Passport
from passport.store.duck import SCHEMA_VERSION
from passport.verify_input import UNIT_SCALE, InputRow, parse_csv, parse_cutoff, score

Record = dict[str, Any]
REASONS = {
    "UNIT_MISMATCH": "The input or reference unit is outside the supported USD scales.",
    "UNKNOWN_SERIES": "This project contains no catalog entry for the submitted series.",
    "MISSING_REFERENCE": "No eligible local observation for this exact fiscal interval and cutoff.",
    "REVIEW_AMBIGUOUS": "Equally ranked filing candidates disagree in amount or accounting scope.",
    "REVIEW_DERIVED": "This quarter is calculated from annual and nine-month parents.",
    "REVIEW_EVIDENCE": "Missing filing proof or acceptance. Collect accession proof and retry.",
    "MATCH_EXACT": "The normalized input equals the reported fact.",
    "MATCH_ROUNDED": "The reported fact rounds to the submitted amount using ties-to-even.",
    "VALUE_MISMATCH": "Submitted and reported values differ under the requested rounding rule.",
}


def records(db: duckdb.DuckDBPyConnection, sql: str, params: list[Any]) -> list[Record]:
    cursor = db.execute(sql, params)
    columns = [col[0] for col in cursor.description]
    return [dict(zip(columns, r, strict=True)) for r in cursor.fetchall()]


class IntegrityError(ValueError):
    """A safe diagnostic about a failed local provenance check."""


class Evidence:
    def __init__(self, db: duckdb.DuckDBPyConnection) -> None:
        self.db = db
        self.checked: set[str] = set()
        self.has_proof = bool(
            db.execute(
                "SELECT 1 FROM information_schema.tables WHERE table_name='filing_fact_evidence'"
            ).fetchone()
        )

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

    def references(self, o: Record) -> list[Record]:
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
        base = dict(
            accession=o["vintage_id"],
            period_start=o["period_start"].isoformat(),
            period_end=o["period_end"].isoformat(),
            accepted_at=obs.isoformat() if obs else None,
            usable_from=time.isoformat(),
            timing_policy=o["timing_policy"],
            basis=o["availability_basis"],
            observation_receipt=receipt,
            unit=o["unit"],
            value_usd=None,
            filing_url=None,
            context_id=None,
            cik=(
                str(int(cik.group(1)))
                if (cik := re.search(r"/CIK(\d{10})/", receipt["url"]))
                else None
            ),
        )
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
            base["parents"] = [dict(role=p["role"], references=self.references(p)) for p in parents]
            return [base]
        if not self.has_proof:
            return [base]
        rows = self.db.execute(
            """SELECT schema_version,evidence FROM filing_fact_evidence WHERE
            (series_id,period_start,period_end,vintage_id)=(?,?,?,?) ORDER BY candidate_id""",
            key,
        ).fetchall()
        result = []
        for schema_version, payload in rows:
            fact = json.loads(payload)
            if (
                schema_version != 1
                or fact["mapping_version"] != MAPPING
                or fact["accession"] != o["vintage_id"]
            ):
                raise IntegrityError("Invalid stored filing proof version or vintage.")
            if base["cik"] and fact["cik"] != base["cik"]:
                raise IntegrityError("Filing CIK differs from the SEC observation receipt.")
            prefix = accession_base(fact["cik"], fact["accession"])
            names = fact["fetch_ids"]
            attachments = {}
            for name, event in sorted(names.items()):
                if not re.fullmatch(r"[\w-][\w.-]*", name):
                    raise IntegrityError("Invalid filing document name.")
                attachments[name] = self.receipt(event, prefix + name)
            urls = {a["url"] for a in attachments.values()}
            required = {fact["statement_url"], fact["filing_url"]}
            if fact.get("instance_url"):
                required.add(fact["instance_url"])
            if fact.get("note_url"):
                required.add(fact["note_url"])
            if fact.get("locator_kind") == "html_cell":
                rule = BERKSHIRE_FY2016.get(fact["accession"])
                statement = attachments.get("R4.htm", {})
                if (
                    rule
                    != (statement.get("sha256"), fact["statement_row"], fact["statement_column"])
                    or fact.get("mapping_override") != "berkshire_fy2016_total_revenues_v1"
                    or (fact["cik"], o["period_start"], o["period_end"], fact["line_label"])
                    != ("1067983", date(2016, 1, 1), date(2016, 12, 31), "Total revenues")
                ):
                    raise IntegrityError(
                        "Reviewed statement cell does not match its pinned mapping."
                    )
            elif not fact.get("instance_url"):
                raise IntegrityError("XBRL filing proof has no instance URL.")
            if (
                not required <= urls
                or datetime.fromisoformat(fact["accepted_at"]) > time
                or (obs is not None and datetime.fromisoformat(fact["accepted_at"]) != obs)
                or usable_time(date.fromisoformat(fact["filed"]), obs) != time
                or Decimal(fact["value_usd"]) != Decimal(f"{fact['raw_lexeme']}e{fact['scale']}")
                or not re.fullmatch(r"INF|-?\d+", str(fact.get("decimals") or ""))
                and fact.get("decimals") is not None
                or not Decimal(fact["value_usd"]).is_finite()
            ):
                raise IntegrityError("Invalid filing locator, reported amount or filing timeline.")
            result.append({**base, **fact, "receipts": attachments})
        return result or [base]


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

    if row.unit not in UNIT_SCALE:
        return finish("UNIT_MISMATCH")
    catalog = db.execute(
        "SELECT passport_id FROM series WHERE series_id=?", [row.series_id]
    ).fetchone()
    if not catalog:
        return finish("UNKNOWN_SERIES")
    if catalog[0] != "sec-edgar":
        raise IntegrityError("Series belongs to an unexpected source.")
    candidates = records(
        db,
        f"""SELECT *, dense_rank() OVER (ORDER BY {VINTAGE_RANK}) AS priority
        FROM observation WHERE
        (series_id,period_start,period_end)=(?,?,?) AND usable_from {comparator} ?
        ORDER BY priority, vintage_id DESC""",
        [row.series_id, row.start, row.end, cutoff],
    )
    if not candidates:
        return finish("MISSING_REFERENCE")
    winners = []
    refs = []
    for observation in candidates:
        validated = evidence.references(observation)
        if observation["priority"] == 1:
            winners.append(observation)
            refs.extend(validated)
    ref = refs[0]
    output.update(reference=ref, cik=ref["cik"])
    if any(o["unit"] != "USD" for o in winners):
        return finish("UNIT_MISMATCH")
    if winners[0]["derived"]:
        return finish("REVIEW_DERIVED")
    known = {(Decimal(r["value_usd"]), r["scope"]) for r in refs if r["value_usd"] is not None}
    if len(known) > 1:
        output["reference"] = {"candidates": refs}
        return finish("REVIEW_AMBIGUOUS")
    if any(
        r.get("basis") == "assumed"
        or not r.get("accepted_at")
        or r.get("scope") != "consolidated"
        or (not r.get("context_id") and r.get("locator_kind") != "html_cell")
        or not r.get("corroborated")
        or r.get("decimals") is None
        for r in refs
    ):
        return finish("REVIEW_EVIDENCE")
    outcome = score(row.value, row.unit, row.quantum, Decimal(ref["value_usd"]))
    output.update(outcome)
    return finish(str(outcome["status"]))


def verify_rows(extract: str | Path, *, project: str | Path = ".", as_of: str) -> Record:
    """Verify a complete CSV in order against one immutable database snapshot."""
    project = Path(project)
    body = Path(extract).read_bytes()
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

    lines = [
        "# Passport verification",
        "",
        f"Run {report['run_status']} · {report['counts']['checked']} rows checked.",
        f"Cutoff {safe(report['cutoff']['raw'])} · Declaration {report['declaration_status']}.",
        "",
    ]
    for status, count in report["counts"]["by_outcome"].items():
        lines.append(f"- {status} · {count}")
    for f in report["findings"]:
        lines.append(safe(f["message"]))
    for r in report["rows"]:
        if r["status"].startswith("MATCH_"):
            continue
        lines.extend(
            [
                "",
                f"## Line {r['line']} · {r['status']}",
                f"{safe(r['series_id'])} · {r['period_start']} to {r['period_end']}",
                f"Submitted {safe(r['input_value'])} {safe(r['input_unit'])}. {r['explanation']}",
            ]
        )
        ref = r["reference"] or {}
        if ref.get("filing_url"):
            lines.append(
                f"[{ref['accession']}]({ref['statement_url']}) · {safe(ref['line_label'])} · "
                f"{safe(ref['fiscal_column'])} · row {ref['statement_row']}, "
                f"column {ref['statement_column']} · "
                f"{safe(ref['value_usd'])} USD · accepted {ref['accepted_at']}"
                f" · usable {ref['usable_from']}."
            )
            if ref.get("context_id"):
                lines.append(f"XBRL context {safe(ref['context_id'])}.")
            if ref.get("scope_note"):
                lines.append(safe(ref["scope_note"]))
        if r["delta_usd"] is not None:
            lines.append(f"Signed difference {r['delta_usd']} USD.")
    return "\n".join(lines) + "\n"
