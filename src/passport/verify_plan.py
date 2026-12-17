"""Read-only preflight for proof-qualified filings and saved snapshot comparisons."""

import re
import shlex
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path
from typing import Any, Literal

import duckdb
import yaml
from lxml import etree

from passport.config import load_config
from passport.filing_proof import accession_base, is_income_statement, xml
from passport.passport_.gate import gate
from passport.passport_.schema import Passport
from passport.store.duck import SCHEMA_VERSION
from passport.verify_bundle import bundle_input, bundle_metadata
from passport.verify_bundle import verify_bundle as verify_bundle
from passport.verify_input import EASTERN, UNIT_SCALE, InputError, InputRow, parse_csv, parse_cutoff
from passport.verify_inventory import Filing, IntegrityError, Inventory
from passport.verify_selection import Candidate, ProofState, select

State = Literal["ready", "needs_preparation", "invalid_context"]


@dataclass
class Check:
    code: str
    message: str
    status: Literal["passed", "blocked", "invalid"]
    hint: str | None = None


@dataclass
class Plan:
    mode: Literal["filing", "bundle"]
    context: dict[str, Any]
    state: State = "ready"
    checks: list[Check] = field(default_factory=list)
    next_actions: list[str] = field(default_factory=list)
    schema_version: int = 1
    kind: str = "verification_plan"
    effects: tuple[str, ...] = ("local_read_only",)

    def issue(self, code: str, message: str, hint: str, *, invalid: bool = False) -> None:
        if invalid:
            self.state = "invalid_context"
        elif self.state == "ready":
            self.state = "needs_preparation"
        self.checks.append(Check(code, message, "invalid" if invalid else "blocked", hint))
        if hint not in self.next_actions:
            self.next_actions.append(hint)


def _missing_document(inventory: Inventory, filing: Filing) -> str | None:
    base = accession_base(inventory.cik, filing.accession)
    for name in ("index.json", filing.accession + "-index.htm", "FilingSummary.xml"):
        document = inventory.read(base + name)
        if document is None:
            return name
    assert document is not None
    for report in xml(document[0]).findall(".//MyReports/Report"):
        if is_income_statement(report):
            name = report.findtext("HtmlFileName")
            if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", name):
                return "a named primary statement"
            if inventory.read(base + name) is None:
                return name
    return None


def _candidate_readiness(
    plan: Plan, inventory: Inventory, period_end: date, cutoff: datetime, op: str, day: date
) -> None:
    filings = {
        f.accession: f for f in inventory.filings if f.eligible_at(period_end, cutoff, op, day)
    }
    # Leave all candidates unresolved. The production selector locates the newest
    # possible filing(s) using the clocks alone; this helper never opens a statement cell.
    pending = [
        Candidate(
            f.accession,
            f.usable if f.accepted else None,
            f.accepted,
            ProofState.UNRESOLVED,
            "PREFLIGHT",
        )
        for f in filings.values()
    ]
    front = select(pending, complete=True).unresolved_accessions
    for accession in front:
        filing = filings[accession]
        if not filing.accepted:
            plan.issue(
                "missing_acceptance",
                f"Acceptance time is missing for {accession}.",
                f"Ask the source owner to inspect the SEC acceptance index for {accession}.",
            )
        else:
            missing = _missing_document(inventory, filing)
            if missing:
                plan.issue(
                    "missing_filing_document",
                    f"{accession} is missing {missing}.",
                    f"Prepare the {missing} receipt for {accession}, then refreeze the inventory.",
                )


def _filing_readiness(
    plan: Plan,
    project: Path,
    rows: list[InputRow],
    last_day: date,
    cutoff: datetime,
    comparator: str,
) -> None:
    if not project.is_dir():
        plan.issue(
            "project_missing",
            "The chosen project directory does not exist.",
            "Choose an existing project, or explicitly initialize a new one.",
            invalid=True,
        )
        return
    if not (project / "passport.yaml").is_file():
        plan.issue(
            "project_uninitialized",
            "This directory has no passport.yaml.",
            "Choose the prepared project, or initialize this directory explicitly with "
            + shlex.join(["passport", "init", str(project)]),
        )
        return
    config = load_config(project)
    declaration = Passport.model_validate(
        yaml.safe_load((project / "passports/edgar.yaml").read_bytes())
    )
    if declaration.source.id != "sec-edgar":
        raise IntegrityError("Unexpected source declaration.")
    findings = gate(declaration)
    plan.context["declaration_status"] = "BLOCKED" if findings else "PASS"
    if findings:
        for finding in findings:
            plan.issue(
                finding.code,
                finding.message,
                "Ask the source owner to review "
                + str(project / "passports/edgar.yaml")
                + " and resolve the declaration findings.",
            )
        return
    if any(r.unit not in UNIT_SCALE for r in rows):
        plan.issue(
            "unsupported_unit",
            "Filing proof supports USD, USDk or USDm.",
            "Confirm the submitted unit with the source owner before running verification.",
        )
    path = config.storage_dir(project) / "passport.duckdb"
    if not path.is_file():
        plan.issue(
            "missing_store",
            "There is no local evidence store in the configured data directory.",
            "Choose a prepared project or prepare evidence for the submitted issuer.",
        )
        return
    by_ticker: dict[str, list[InputRow]] = {}
    for row in rows:
        by_ticker.setdefault(row.series_id.split(":")[1], []).append(row)
    with duckdb.connect(str(path), read_only=True) as db:
        db.execute("SET TimeZone='UTC'")
        db.execute("BEGIN")
        schema = db.execute("SELECT max(version) FROM schema_version").fetchone()
        if not schema or schema[0] not in (1, SCHEMA_VERSION):
            raise IntegrityError("Unsupported local store schema.")
        for ticker, submitted in by_ticker.items():
            start = min(r.end for r in submitted)
            window: dict[str, Any] = dict(
                ticker=ticker,
                required_start=start.isoformat(),
                required_end=last_day.isoformat(),
                metrics=sorted({r.series_id.split(":")[2] for r in submitted}),
            )
            inventory = Inventory.load(db, ticker)
            if inventory is None:
                plan.context["evidence_windows"].append(window)
                plan.issue(
                    "missing_inventory",
                    f"{ticker} has no active frozen filing inventory for "
                    f"{start} through {last_day}.",
                    "Confirm the issuer CIK and review the submissions coverage before freezing "
                    f"the {ticker} inventory for this window.",
                )
                ids = sorted({r.series_id for r in submitted})
                known = db.execute(
                    "SELECT series_id FROM series WHERE series_id IN (SELECT unnest(?))", [ids]
                ).fetchall()
                if len(known) < len(ids):
                    plan.issue(
                        "unknown_series",
                        f"The catalog lacks a submitted series for {ticker}.",
                        f"Check the {ticker} series and issuer identity against the extract.",
                    )
                continue
            window.update(
                inventory_id=inventory.ident,
                cik=inventory.manifest["cik"],
                start=inventory.start.isoformat(),
                end=inventory.end.isoformat(),
            )
            plan.context["evidence_windows"].append(window)
            if not inventory.complete or inventory.start > start or inventory.end < last_day:
                plan.issue(
                    "partial_inventory",
                    f"The frozen {ticker} inventory does not establish "
                    f"full submissions coverage for {start} through {last_day}.",
                    f"Inspect {ticker} submissions and linked history pages within this window, "
                    "then explicitly freeze the updated receipts.",
                )
            else:
                _candidate_readiness(plan, inventory, start, cutoff, comparator, last_day)
        db.execute("COMMIT")


def verification_plan(
    extract: Path,
    *,
    project: Path | None = None,
    bundle: Path | None = None,
    as_of: str | None = None,
) -> dict[str, Any]:
    """Validate the selected mode and check readiness without running either comparison."""
    if project is not None and bundle is not None:
        raise InputError("Choose either --project or --bundle.")
    if bundle is not None and as_of is not None:
        raise InputError("Omit --as-of to use the snapshot's recorded cutoff.")
    if bundle is None and as_of is None:
        raise InputError(
            "Filing proof requires an explicit --as-of date or offset-aware timestamp."
        )
    source = (bundle if bundle is not None else project or Path(".")).resolve()
    plan = Plan(
        "bundle" if bundle is not None else "filing",
        {
            "source": str(source),
            "interval_count": None,
            "requested_cutoff": as_of,
            "effective_cutoff": None,
            "comparator": None,
            "timezone": None,
            "evidence_windows": [],
            "declaration_status": "UNCHECKED",
        },
    )
    if as_of is not None:
        cutoff, comparator, timezone = parse_cutoff(as_of)
        plan.context.update(
            effective_cutoff=cutoff.isoformat(), comparator=comparator, timezone=timezone
        )
    try:
        body = extract.read_bytes()
    except OSError:
        plan.issue(
            "input_unreadable",
            "The input CSV could not be read.",
            "Choose a readable local CSV file.",
            invalid=True,
        )
        return asdict(plan)
    if bundle is not None:
        plan.context["interval_count"] = len(bundle_input(body))
        try:
            manifest, digest = bundle_metadata(source)
            plan.context.update(
                effective_cutoff=manifest["as_of"],
                comparator="<=",
                bundle_sha256=digest,
                purpose=manifest["purpose"],
                declaration_status=manifest["declaration_status"],
            )
            plan.checks.append(
                Check(
                    "snapshot_ready",
                    "The saved bundle's members match its manifest hashes. "
                    "The comparison will use the recorded cutoff and source status.",
                    "passed",
                )
            )
        except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
            plan.issue(
                "invalid_bundle",
                "The saved snapshot metadata or a member failed validation.",
                "Restore the complete bundle from the original export.",
                invalid=True,
            )
    else:
        rows = parse_csv(body)
        plan.context["interval_count"] = len(rows)
        try:
            last_day = (
                (cutoff - timedelta(microseconds=int(comparator == "<"))).astimezone(EASTERN).date()
            )
            _filing_readiness(plan, source, rows, last_day, cutoff, comparator)
            if plan.state == "ready":
                plan.checks.append(
                    Check(
                        "filing_ready",
                        "The source declaration and inventory window passed "
                        "preflight. Verification will check individual filing cells.",
                        "passed",
                    )
                )
        except IntegrityError:
            plan.issue(
                "invalid_evidence",
                "The pinned SEC archive, source identity or store metadata failed validation.",
                "Restore the original receipt bytes and inventory from the same project snapshot.",
                invalid=True,
            )
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            ArithmeticError,
            duckdb.Error,
            etree.LxmlError,
            yaml.YAMLError,
        ):
            plan.issue(
                "invalid_project",
                "The configuration, declaration, store or frozen submissions evidence "
                "could not be validated.",
                "Restore the original local project and receipt bytes "
                "before checking this extract.",
                invalid=True,
            )
    if plan.state == "ready":
        argv = ["passport", "verify", str(extract.resolve())]
        argv.extend(
            ["--bundle", str(source)]
            if bundle is not None
            else ["--project", str(source), "--as-of", str(as_of)]
        )
        plan.next_actions.append(shlex.join(argv))
    return asdict(plan)


def report_exit(report: dict[str, Any]) -> int:
    if report["kind"] == "verification_plan":
        return {"ready": 0, "needs_preparation": 3, "invalid_context": 1}[report["state"]]
    if report["run_status"] != "OK":
        return 1
    return 3 if report["exceptions"] else 0


def report_markdown(report: dict[str, Any]) -> str:
    def text(value: object) -> str:
        escaped = escape(str(value), quote=False).replace("\n", " ").replace("\r", " ")
        return re.sub(r"([\\*_`\[\]])", r"\\\1", escaped)

    if report["kind"] == "verification_plan":
        context = report["context"]
        lines = [
            f"# {report['mode'].capitalize()} preflight · {report['state']}",
            "",
            f"Source {text(context['source'])}. Intervals {context['interval_count']}.",
            f"Effective cutoff {text(context['comparator'])} {text(context['effective_cutoff'])}. "
            f"Declaration {text(context['declaration_status'])}.",
            "",
            "This plan only reads local files.",
        ]
        for window in context["evidence_windows"]:
            lines.append(
                f"- {text(window['ticker'])} · required {window['required_start']} "
                f"to {window['required_end']}, "
                f"frozen inventory {text(window.get('inventory_id', 'unavailable'))}."
            )
        lines.extend(f"- {text(check['message'])}" for check in report["checks"])
        lines.extend(f"- {text(action)}" for action in report["next_actions"])
    else:
        counts = report["counts"]
        lines = [
            f"# Saved snapshot comparison · {report['run_status']}",
            "",
            (
                f"{counts['matched']} of {counts['checked']} rows match the saved snapshot."
                if report["run_status"] == "OK"
                else "Comparison stopped before scoring any rows."
            ),
            f"Cutoff {text(report['as_of'])}. Purpose {text(report['purpose'])}. "
            f"Declaration {text(report['declaration_status'])}.",
            "Snapshot agreement compares saved observations. Use filing proof to check a cell.",
        ]
        lines.extend(f"- {text(f['message'])}" for f in report["findings"])
        for item in report["exceptions"]:
            row = item["input"]
            lines.append(
                f"- {text(item['reason'])} · {text(row['series_id'])} · "
                f"{text(row['period_start'])} to {text(row['period_end'])} · "
                f"submitted {text(row['value'])} {text(row['unit'])}."
            )
    return "\n".join(lines) + "\n"
