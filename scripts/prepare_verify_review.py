"""Draw the private final-review queue from a custodian's local event eligibility list."""

import argparse
import csv
import hashlib
import io
import json
import re
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

REPO = Path(__file__).resolve().parents[1]
REVIEW = REPO / "benchmarks/verify/v1/review"
FINAL_QUOTAS = {"restatement": 10, "presentation": 8, "unchanged": 12}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_url(url: str, cik: str, accession: str | None) -> bool:
    parsed = urlsplit(url)
    prefix = "/Archives/edgar/data/" + str(int(cik)) + "/"
    if accession:
        prefix += accession.replace("-", "") + "/"
    return (
        parsed.scheme == "https"
        and parsed.netloc == "www.sec.gov"
        and parsed.path.startswith(prefix)
        and ".." not in parsed.path
        and not parsed.query
    )


def read_eligibility(path: Path) -> list[dict[str, str]]:
    expected = (REVIEW / "templates/final-events.csv").read_text().strip().split(",")
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        if reader.fieldnames != expected:
            raise ValueError("Use the exact final-events.csv header.")
        rows = []
        seen = set()
        for line in reader:
            if set(line) != set(expected) or any(not line[k] for k in expected):
                raise ValueError(f"Incomplete eligibility record at line {reader.line_num}.")
            row = {k: line[k].strip() for k in expected}
            cik = row["cik"]
            if not re.fullmatch(r"[0-9]{10}", cik) or int(cik) == 0:
                raise ValueError("CIK must be a positive ten-digit string.")
            if row["proposed_event_type"] not in FINAL_QUOTAS:
                raise ValueError("Unsupported event category.")
            for which in ("original", "change"):
                acc = row[which + "_accession"]
                if not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", acc) or not validate_url(
                    row[which + "_statement_url"], cik, acc
                ):
                    raise ValueError("Verify the accession and its SEC statement URL.")
            if not validate_url(row["classification_source_url"], cik, None):
                raise ValueError("Classification needs a public SEC filing or disclosure URL.")
            key = (cik, row["change_accession"])
            if row["change_accession"] == row["original_accession"] or key in seen:
                raise ValueError(
                    "Original and successor must differ and each event must be unique."
                )
            seen.add(key)
            rows.append(row)
        return rows


def draw(rows: list[dict[str, str]], seed: str, exposed: set[str]) -> list[dict[str, str]]:
    """A deterministic draw without looking at verifier decisions or cell values."""
    processed = []
    episodes: set[str] = set()
    totals: Counter[str] = Counter()
    for row in rows:
        event = row["cik"] + "/" + row["change_accession"]
        processed.append(dict(row, event_id=event, draw_order=digest(f"{seed}/{event}".encode())))
    for row in sorted(processed, key=lambda r: (r["draw_order"], r["event_id"])):
        category = row["proposed_event_type"]
        if row["cik"] in exposed:
            reason = "issuer previously exposed to development"
        elif row["episode_id"] in episodes:
            reason = "accounting episode already drawn"
        elif totals[category] >= FINAL_QUOTAS[category]:
            reason = "category quota filled"
        else:
            reason = ""
            episodes.add(row["episode_id"])
            totals[category] += 1
        row.update(status="excluded" if reason else "queued", reason=reason)
    return sorted(processed, key=lambda r: r["draw_order"])


def read_assignments(path: Path, selected: list[dict[str, str]]) -> list[dict[str, str]]:
    from passport.verify_input import COLUMNS, UNIT_SCALE, parse_csv, parse_cutoff

    fields = (REVIEW / "templates/final-assignments.csv").read_text().strip().split(",")
    by_event = {row["event_id"]: row for row in selected}
    assignments = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != fields:
            raise ValueError("Use the exact neutral final-assignments.csv header.")
        for row in reader:
            if set(row) != set(fields) or any(row[k] is None for k in fields):
                raise ValueError("Incomplete assignment row.")
            event = by_event.get(row["event_id"])
            if event is None or event["cik"] != row["cik"]:
                raise ValueError("Every assignment must match a selected event and CIK.")
            if (
                row["metric"] not in {"revenue", "operating_income"}
                or row["interval_kind"] not in {"annual", "quarterly"}
                or row["submitted_unit"] not in UNIT_SCALE
            ):
                raise ValueError("Unsupported assignment metric, period kind or unit.")
            cutoff, comparator, _ = parse_cutoff(row["cutoff"])
            series = "edgar:ISSUER:" + row["metric"]
            if row["interval_kind"] == "annual":
                series += ":annual"
            csv_text = io.StringIO()
            writer = csv.writer(csv_text)
            writer.writerow([*COLUMNS, "rounded_to"])
            writer.writerow(
                [
                    series,
                    row["period_start"],
                    row["period_end"],
                    row["submitted_text"],
                    row["submitted_unit"],
                    row["rounded_to"],
                ]
            )
            parse_csv(csv_text.getvalue().encode())
            identifier = "input-" + digest(
                json.dumps(row, sort_keys=True, separators=(",", ":")).encode()
            )
            if identifier in assignments:
                raise ValueError("Duplicate neutral assignment.")
            assignments[identifier] = dict(
                row,
                input_id=identifier,
                effective_cutoff=cutoff.isoformat(),
                comparator=comparator,
                original_statement_url=event["original_statement_url"],
                change_statement_url=event["change_statement_url"],
            )
    if not assignments or {r["event_id"] for r in assignments.values()} != set(by_event):
        raise ValueError("Supply at least one assignment for every selected event.")
    return [assignments[k] for k in sorted(assignments)]


def prepare(source: Path, output: Path, assignments: Path | None = None) -> dict:
    for path in (source, output, assignments):
        if path is not None and path.resolve().is_relative_to(REPO):
            raise ValueError("Keep prospective final cases outside the coding checkout.")
    if output.exists():
        raise ValueError("Choose a new review directory to preserve prior transcriptions.")
    policy = REPO / "benchmarks/verify/v1/policy.json"
    exposed = set(json.loads(policy.read_bytes())["development_ciks"])
    intake = REVIEW / "discovery/development-leads.jsonl"
    exposed.update(json.loads(line)["cik"] for line in intake.read_text().splitlines())
    seed = json.loads(policy.read_bytes())["sampling_seed"]
    sampled = draw(read_eligibility(source), seed, exposed)
    selected = [row for row in sampled if row["status"] == "queued"]
    questions = read_assignments(assignments, selected) if assignments else []
    counts = Counter(row["proposed_event_type"] for row in selected)
    summary = {
        "version": 1,
        "status": "assignments_prepared" if questions else "event_draw_awaiting_assignments",
        "assigned_inputs": len(questions),
        "assignments_sha256": digest(assignments.read_bytes()) if assignments else None,
        "policy_sha256": digest(policy.read_bytes()),
        "eligibility_sha256": digest(source.read_bytes()),
        "development_intake_sha256": digest(intake.read_bytes()),
        "seed": seed,
        "eligible_records": len(sampled),
        "selected": len(selected),
        "selected_issuers": len({r["cik"] for r in selected}),
        "by_proposed_type": dict(counts),
        "unfilled": {c: q - counts[c] for c, q in FINAL_QUOTAS.items()},
        "human_labels_accepted": 0,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "packet"
        stage.mkdir()
        audit = stage / "eligibility-audit.jsonl"
        audit.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in sampled))
        summary["eligibility_audit_sha256"] = digest(audit.read_bytes())
        templates = REVIEW / "templates"
        if questions:
            fields = (templates / "independent-transcription.csv").read_text().strip().split(",")
            with (stage / "reviewer-A.csv").open("w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fields)
                writer.writeheader()
                writer.writerows(questions)
            sheet = (stage / "reviewer-A.csv").read_bytes()
            (stage / "reviewer-B.csv").write_bytes(sheet)
            summary["blank_assignment_sheet_sha256"] = digest(sheet)
        (stage / "reconciliation.csv").write_bytes((templates / "reconciliation.csv").read_bytes())
        (stage / "intake-status.json").write_text(json.dumps(summary, indent=2) + "\n")
        stage.rename(output)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eligibility", type=Path, required=True)
    parser.add_argument("--assignments", type=Path, help="Optional private neutral question CSV.")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = prepare(args.eligibility, args.out, args.assignments)
    except (ValueError, OSError, csv.Error) as exc:
        parser.exit(2, str(exc) + "\n")
    print(json.dumps(result, sort_keys=True))
    if result["selected_issuers"] < 10 or any(result["unfilled"].values()):
        parser.exit(1, "The draw is incomplete. Preserve this attempt and expand the pool.\n")


if __name__ == "__main__":
    main()
