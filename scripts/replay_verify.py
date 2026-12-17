"""Replay frozen public holdout labels against real SEC captures, entirely offline."""

import argparse
import csv
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory

from passport import Project
from passport.connectors import edgar
from passport.connectors.http import Response
from passport.filing_proof import MAPPING, ingest
from passport.store.duck import open_store
from passport.store.raw import record_fetch
from passport.verify import verify_rows

FIXTURES = Path(__file__).resolve().parents[1] / "tests/fixtures"
CAPTURES = FIXTURES / "verify_holdout"


@dataclass(frozen=True)
class Replay:
    case: str
    series: str
    start: str
    end: str
    input_variant: str
    amount: str
    cutoff: str
    accession: str
    expected: str
    delta: str


def load_labels():
    amendments = json.loads((FIXTURES / "verify_amendments/labels.json").read_bytes())
    controls = json.loads((FIXTURES / "verify_controls/manifest.json").read_bytes())
    issuers = defaultdict(set)
    for accession, filing in amendments["filings"].items():
        issuers[filing["ticker"], int(filing["cik"])].add(accession)
    for key, filing in controls["filings"].items():
        issuers[key.split("-")[0], int(filing["cik"])].add(filing["accession"])
    rows = []
    for case in amendments["cases"]:
        for event in case["replays"]:
            source = "original" if event["input"] == "old" else "revised"
            rows.append(
                Replay(
                    case["case_id"],
                    case["series_id"],
                    case["period_start"],
                    case["period_end"],
                    event["input"],
                    case[source]["usd"],
                    event["cutoff"],
                    event["expected_accession"],
                    event["expected_status"],
                    event["delta_usd"],
                )
            )
    for case in controls["cases"]:
        for event in case["expected_replays"]:
            # An unchanged pair supplies the same numeric input twice in the four-way replay.
            for variant in ("old", "new"):
                rows.append(
                    Replay(
                        case["case_id"],
                        case["series_id"],
                        case["period_start"],
                        case["period_end"],
                        variant,
                        case["input_usd"],
                        event["cutoff"],
                        event["reference"],
                        event["status"],
                        event["delta_usd"],
                    )
                )
    return issuers, rows


def populate(project, issuers, inputs, *, complete_keys=False):
    captures = json.loads((CAPTURES / "receipts.json").read_bytes())
    if any(project.iterdir()):
        raise ValueError("Replay requires an empty temporary directory.")
    Project.init(project)
    # This isolated benchmark project uses the checked-in test declaration.
    (project / "passports/edgar.yaml").write_bytes((CAPTURES / "fixture-edgar.yaml").read_bytes())
    storage = project / ".passport"
    with open_store(storage / "passport.duckdb") as db:

        @cache
        def fetch(url):
            artifact = captures[url]
            if artifact["status"] == 404:
                return Response(404, "", None)
            body = gzip.decompress((FIXTURES / artifact["file"]).read_bytes())
            if hashlib.sha256(body).hexdigest() != artifact["sha256"]:
                raise ValueError(f"Corrupt benchmark fixture for {url}")
            captured = datetime.fromisoformat(artifact["captured_utc"])
            event = record_fetch(
                db,
                storage / "raw",
                body=body,
                url=url,
                source_id="sec-edgar",
                requested_at=captured,
                response_received_at=captured,
                http_status=200,
                client_label="Offline benchmark replay",
                response_headers={},
            )
            return Response(200, event, body)

        def read_json(url):
            response = fetch(url)
            return Response(
                response.status,
                response.fetch_id,
                json.loads(response.payload) if response.status == 200 else None,
            )

        for (ticker, cik), accessions in sorted(issuers.items()):
            for concept in ("revenue", "operating_income"):
                all_facts = edgar.collect(read_json, ticker, concept, cik)
                intervals = {
                    (row.start, row.end)
                    for row in inputs
                    if row.series.split(":")[1:3] == [ticker, concept]
                }
                facts = [
                    fact
                    for fact in all_facts
                    if fact.accession in accessions
                    or (
                        complete_keys
                        and (fact.start.isoformat(), fact.end.isoformat()) in intervals
                    )
                ]
                edgar.persist(db, f"edgar:{ticker}:{concept}", "edgar.yaml", facts)
                for accession in sorted({fact.accession for fact in facts}):
                    if accession not in accessions:
                        # All unlisted same-key vintages enter selection. Proof is optional if
                        # the fixture archive has no statement for a non-winning accession.
                        index = (
                            f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                            f"{accession.replace('-', '')}/index.json"
                        )
                        if index not in captures:
                            continue
                    ingest(db, fetch, ticker, concept, accession, str(cik))


def amendment_locators():
    """Independent cell labels and source hashes for each expected changed reference."""
    manifest = json.loads((FIXTURES / "verify_amendments/labels.json").read_bytes())
    result = {}
    for case in manifest["cases"]:
        for cell in (case["original"], case["revised"]):
            accession = cell["accession"]
            statement = manifest["filings"][accession]["statement"]
            result[case["case_id"], accession] = (
                statement["url"],
                statement["sha256"],
                cell["context_id"],
                cell["tag"],
                cell["namespace"],
                case["period_start"],
                case["period_end"],
                cell["line"],
                cell["data_column"] + 1,
                cell["usd"],
            )
    return result


def evaluate(project, inputs):
    locators = amendment_locators()
    batches = defaultdict(list)
    for replay in inputs:
        batches[replay.cutoff, replay.input_variant].append(replay)
    matrix = defaultdict(Counter)
    details = []
    totals = Counter()
    path = project / "input.csv"
    for (cutoff, _), group in sorted(batches.items()):
        with path.open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["series_id", "period_start", "period_end", "value", "unit"])
            writer.writerows((r.series, r.start, r.end, r.amount, "USD") for r in group)
        report = verify_rows(path, project=project, as_of=cutoff)
        if report["run_status"] != "OK":
            raise ValueError(report["findings"])
        for expected, actual in zip(group, report["rows"], strict=True):
            status = actual["status"]
            matrix[expected.expected][status] += 1
            ref = actual["reference"] or {}
            accession = ref.get("accession")
            cutoff_utc = datetime.fromisoformat(report["cutoff"]["utc_boundary"])
            timestamp = ref.get("usable_from")
            future = False
            if timestamp:
                usable = datetime.fromisoformat(timestamp)
                future = (
                    usable >= cutoff_utc
                    if report["cutoff"]["comparator"] == "<"
                    else usable > cutoff_utc
                )
            totals["future_references"] += future
            wrong_vintage = accession is not None and accession != expected.accession
            totals["wrong_selected_vintage"] += wrong_vintage
            totals["absent_selected_vintage"] += accession is None
            url = ref.get("statement_url")
            receipt = next((v for v in ref.get("receipts", {}).values() if v["url"] == url), {})
            locator = locators.get((expected.case, accession)) == (
                url,
                receipt.get("sha256"),
                ref.get("context_id"),
                ref.get("tag"),
                ref.get("namespace"),
                ref.get("period_start"),
                ref.get("period_end"),
                ref.get("line_label"),
                ref.get("statement_column"),
                ref.get("value_usd"),
            )
            if status == "VALUE_MISMATCH":
                totals["mismatches_with_locator"] += locator
            if status not in {"MATCH_EXACT", "MATCH_ROUNDED", "VALUE_MISMATCH"}:
                totals["review_or_missing"] += 1
            if (
                expected.expected != status
                or wrong_vintage
                or future
                or actual["delta_usd"] != expected.delta
                or (status == "VALUE_MISMATCH" and not locator)
            ):
                details.append(
                    dict(
                        case_id=expected.case,
                        cutoff=cutoff,
                        input=expected.input_variant,
                        expected=expected.expected,
                        actual=status,
                        accession=accession,
                        expected_accession=expected.accession,
                    )
                )
    return dict(
        mapping=MAPPING,
        unique_cases=len({r.case for r in inputs}),
        replay_inputs=len(inputs),
        matrix=dict(matrix),
        numeric_decisions=len(inputs) - totals["review_or_missing"],
        confusion=dict(
            true_positive=matrix["VALUE_MISMATCH"]["VALUE_MISMATCH"],
            false_positive=matrix["MATCH_EXACT"]["VALUE_MISMATCH"],
            true_negative=matrix["MATCH_EXACT"]["MATCH_EXACT"],
            false_negative=matrix["VALUE_MISMATCH"]["MATCH_EXACT"],
        ),
        diagnostics=dict(totals),
        discrepancies=details,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--complete-keys",
        action="store_true",
        help="Admit every companyconcept vintage for the submitted fiscal keys.",
    )
    parser.add_argument(
        "--qualified",
        action="store_true",
        help="Exclude both quarantined Costco FY2023 annual keys in their entirety.",
    )
    args = parser.parse_args()
    issuers, rows = load_labels()
    with TemporaryDirectory(prefix="passport-verify-") as temp:
        root = Path(temp)
        populate(root, issuers, rows, complete_keys=args.complete_keys)
        if args.qualified:
            rows = [
                r
                for r in rows
                if r.case not in {"COST-2023-09-03-revenue", "COST-2023-09-03-operating_income"}
            ]
        print(json.dumps(evaluate(root, rows), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
