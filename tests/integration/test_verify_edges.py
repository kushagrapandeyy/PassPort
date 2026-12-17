"""Synthetic filing and timing edge cases. These cases are excluded from the public corpus."""

import json
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest
from verify_test_inventory import declare

from passport.connectors import edgar
from passport.connectors.http import Response
from passport.filing_proof import ingest
from passport.project import Project
from passport.store.duck import open_store
from passport.store.raw import record_fetch
from passport.verify import verify_rows

SERIES = "edgar:TEST:revenue"
LARGE = 9007199254740993
ANNUAL = "0000000001-24-000001"
NINE = "0000000001-23-000002"
ANNUAL_DAY = "2024-02-16"
START, END = date(2023, 1, 1), date(2023, 12, 31)


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "synthetic"
    Project.init(root)
    declaration = Path(__file__).parents[1] / "fixtures/verify_seed/test-only-edgar.yaml"
    (root / "passports/edgar.yaml").write_bytes(declaration.read_bytes())
    return root


def receipt(db, root, url, data):
    stamp = datetime(2025, 1, 1, tzinfo=UTC)
    return record_fetch(
        db,
        root / ".passport/raw",
        body=data,
        source_id="sec-edgar",
        url=url,
        requested_at=stamp,
        response_received_at=stamp,
        http_status=200,
        response_headers={},
        client_label="synthetic fixture",
    )


def seed(root, values=(LARGE,), *, with_parent=False, annual_accepted=True, later=False, tied=None):
    """Create the same observations, archival receipts and filing proof as explicit ingestion."""
    inputs = [(ANNUAL, ANNUAL_DAY, END, "annual", values, annual_accepted)]
    if with_parent:
        inputs.append((NINE, "2023-11-01", date(2023, 9, 30), "nine_months", (3000,), True))
    if later:
        inputs.append(("0000000001-24-000003", "2024-02-20", END, "annual", (9,), True))
    if tied is not None:
        inputs.append(("0000000001-24-000004", ANNUAL_DAY, END, "annual", (tied,), True))
    with open_store(root / ".passport/passport.duckdb") as db:
        event = receipt(
            db,
            root,
            "https://data.sec.gov/api/xbrl/companyconcept/CIK0000000001/us-gaap/Revenues.json",
            b"{}",
        )
        facts = []
        for acc, day, end, kind, numbers, accepted in inputs:
            stamp = (
                datetime.fromisoformat(day + "T12:00:00").replace(tzinfo=edgar.ET)
                if accepted
                else None
            )
            usable = edgar.usable_time(date.fromisoformat(day), stamp)
            facts.append(
                edgar.Fact(
                    START, end, acc, float(numbers[0]), kind, stamp, usable, not accepted, event
                )
            )
        edgar.persist(db, SERIES, "synthetic CI fixture", facts)
        for acc, day, end, kind, numbers, accepted in inputs:
            if not accepted or (later and acc.endswith("000003")):
                continue
            months = 12 if kind == "annual" else 9
            label = end.strftime("%b. %d, %Y")
            form = "10-K" if months == 12 else "10-Q"
            tags = ["Revenues", "SalesRevenueNet"]
            rows = "".join(
                f'<tr><td><a onclick="defref_us-gaap_{tags[i]}">Total revenue</a></td>'
                f"<td>{value}</td></tr>"
                for i, value in enumerate(numbers)
            )
            xbrl = "".join(
                f'<us-gaap:{tags[i]} contextRef="whole" unitRef="usd" id="f{i}" decimals="0">'
                f"{value}</us-gaap:{tags[i]}>"
                for i, value in enumerate(numbers)
            )
            pages = {
                "index.json": json.dumps(
                    {"directory": {"item": [{"name": "R3.htm"}, {"name": "test.xml"}]}}
                ),
                acc + "-index.htm": f"""<title>EDGAR Filing Documents for {acc}</title>
                <section id="formName"><strong>Form {form}</strong></section>
                <a href="?CIK=0000000001"></a>
                <div class="infoHead">Filing Date</div><div>{day}</div>
                <div class="infoHead">Accepted</div><div>{day} 12:00:00</div>""",
                "FilingSummary.xml": """<FilingSummary><MyReports><Report instance="test.xml">
                <ShortName>Consolidated Statements of Income</ShortName>
                <LongName>101 - Statement - Consolidated Statements of Income</LongName>
                <HtmlFileName>R3.htm</HtmlFileName></Report></MyReports></FilingSummary>""",
                "R3.htm": f"""<table class="report"><tr><th>Consolidated income in USD</th>
                <th>{months} Months Ended</th></tr><tr><th>{label}</th></tr>{rows}</table>""",
                "test.xml": f"""<xbrl xmlns="http://www.xbrl.org/2003/instance"
                xmlns:iso4217="http://www.xbrl.org/2003/iso4217"
                xmlns:us-gaap="http://fasb.org/us-gaap/2023"><context id="whole">
                <entity><identifier>1</identifier></entity><period><startDate>{START}</startDate>
                <endDate>{end}</endDate></period></context><unit id="usd">
                <measure>iso4217:USD</measure></unit>{xbrl}</xbrl>""",
            }

            def read(url, pages=pages):
                data = pages[url.rsplit("/", 1)[-1]].encode()
                return Response(200, receipt(db, root, url, data), data)

            assert ingest(db, read, "TEST", "revenue", acc, "1") == len(numbers)
        declare(
            db,
            root,
            "1",
            "TEST",
            [
                (
                    acc,
                    "10-K" if kind == "annual" else "10-Q",
                    day,
                    datetime.fromisoformat(day + "T12:00:00").replace(tzinfo=edgar.ET)
                    if ok
                    else None,
                )
                for acc, day, _, kind, _, ok in inputs
            ],
        )


def run(root, start=START, value=LARGE, cutoff="2024-02-22"):
    suffix = ":annual" if start == START else ""
    path = root.parent / "fundamentals.csv"
    path.write_text(
        "series_id,period_start,period_end,value,unit\n"
        f"{SERIES}{suffix},{start},{END},{value},USD\n"
    )
    return verify_rows(path, project=root, as_of=cutoff)


def test_decimal_comes_from_filing_and_conflicting_tags_need_review(project):
    seed(project, (LARGE, LARGE - 1))
    (row,) = run(project)["rows"]
    assert row["status"] == "REVIEW_AMBIGUOUS"
    assert row["reference"] is None and row["selection_state"] == "unresolved"
    assert row["delta_usd"] is None


def test_filing_fact_preserves_one_dollar_delta(project):
    seed(project, (LARGE,))
    (row,) = run(project, value=LARGE - 1)["rows"]
    assert row["status"] == "VALUE_MISMATCH" and row["delta_usd"] == "-1"
    assert row["reference"]["context_id"] == "whole" and row["reference"]["accession"] == ANNUAL


def test_newer_unsupported_vintage_never_falls_back(project):
    seed(project, later=True)
    (old,) = run(project, cutoff="2024-02-20")["rows"]
    (current,) = run(project, cutoff="2024-02-21")["rows"]
    assert old["status"] == "MATCH_EXACT"
    assert current["status"] == "REVIEW_EVIDENCE" and current["reference"] is None
    assert current["candidate_trace"][-1]["accession"].endswith("000003")


def test_assumed_availability_applies_second_business_day_but_cannot_score(project):
    seed(project, annual_accepted=False)
    # Friday filing followed by the federal Washington's Birthday holiday.
    (old,) = run(project, cutoff="2024-02-20")["rows"]
    (current,) = run(project, cutoff="2024-02-21")["rows"]
    assert old["status"] == current["status"] == "REVIEW_EVIDENCE"
    assert current["reference"] is None


def test_derived_quarter_names_both_parents_and_invalid_lineage_fails_run(project):
    seed(project, with_parent=True)
    quarter = date(2023, 10, 1)
    (row,) = run(project, start=quarter)["rows"]
    assert row["status"] == "REVIEW_DERIVED" and row["delta_usd"] is None
    assert row["reference"] is None
    assert any(c["reason_code"] == "REVIEW_DERIVED" for c in row["candidate_trace"])
    with duckdb.connect(str(project / ".passport/passport.duckdb")) as db:
        db.execute("DELETE FROM derivation_input WHERE role='annual'")
    report = run(project, start=quarter)
    assert report["run_status"] == "INVALID" and report["rows"] == []


@pytest.mark.parametrize("amount", [LARGE, LARGE - 1])
def test_same_acceptance_different_accession(project, amount):
    seed(project, tied=amount)
    (row,) = run(project)["rows"]
    assert row["status"] == "REVIEW_AMBIGUOUS"
    assert row["reference"] is None
    assert {r["accession"] for r in row["candidate_trace"]} == {ANNUAL, "0000000001-24-000004"}


def test_equal_clock_direct_takes_precedence_over_derived(project):
    seed(project, with_parent=True)
    quarter = date(2023, 10, 1)
    with open_store(project / ".passport/passport.duckdb") as db:
        db.execute(
            """INSERT INTO observation
            SELECT series_id,period_start,period_end,value,unit,?,?,
              usable_from,timing_policy,'rule_based',false,fetch_id
            FROM observation WHERE derived""",
            [
                "0000000001-24-000005",
                datetime.fromisoformat(ANNUAL_DAY + "T12:00:00").replace(tzinfo=edgar.ET),
            ],
        )
    (row,) = run(project, start=quarter)["rows"]
    assert row["status"] == "REVIEW_EVIDENCE"
    assert row["reference"] is None
    assert row["candidate_trace"][-1]["accession"].endswith("000005")


def test_ingest_emits_reviewed_table_proof_when_instance_is_unavailable(project):
    import gzip

    accession = "0001193125-19-048926"
    folder = Path(__file__).parents[1] / "fixtures/verify_corpus/sec" / accession
    accepted = datetime.fromisoformat("2019-02-25T06:20:28-05:00")
    day = date(2019, 2, 25)
    with open_store(project / ".passport/passport.duckdb") as db:
        event = receipt(
            db,
            project,
            "https://data.sec.gov/api/xbrl/companyconcept/CIK0001067983/us-gaap/Revenues.json",
            b"{}",
        )
        fact = edgar.Fact(
            date(2016, 1, 1),
            date(2016, 12, 31),
            accession,
            215114000000,
            "annual",
            accepted,
            edgar.usable_time(day, accepted),
            False,
            event,
        )
        edgar.persist(db, "edgar:BRK-B:revenue", "synthetic archive gap", [fact])

        def read(url):
            name = url.rsplit("/", 1)[-1]
            if name == "index.json":
                # Simulate an archive without its XBRL instance. Preserve actual statement bytes.
                data = json.dumps(
                    {"directory": {"item": [{"name": "R4.htm"}, {"name": "R9.htm"}]}}
                ).encode()
            elif name == "FilingSummary.xml":
                data = gzip.decompress((folder / (name + ".gz")).read_bytes())
            else:
                data = (folder / name).read_bytes()
            return Response(200, receipt(db, project, url, data), data)

        assert ingest(db, read, "BRK-B", "revenue", accession, "1067983") == 1
        declare(db, project, "1067983", "BRK-B", [(accession, "10-K", day, accepted)])
        evidence = json.loads(db.execute("SELECT evidence FROM filing_fact_evidence").fetchone()[0])
    assert evidence["locator_kind"] == "html_cell" and evidence["instance_url"] is None
    assert evidence["value_usd"] == "215114000000" and evidence["raw_lexeme"] == "215114"
    assert evidence["mapping_override"] == "berkshire_fy2016_total_revenues_v1"
    assert evidence["caveat"] == "PRESENTATION_CHANGE" and "R9.htm" in evidence["fetch_ids"]

    csv = project.parent / "berkshire.csv"
    csv.write_text(
        "series_id,period_start,period_end,value,unit\n"
        "edgar:BRK-B:revenue:annual,2016-01-01,2016-12-31,223604,USDm\n"
    )
    (row,) = verify_rows(csv, project=project, as_of="2019-02-26")["rows"]
    assert row["status"] == "VALUE_MISMATCH" and row["delta_usd"] == "8490000000"


def replace_capture(db, root, suffix, transform, *, headers=None):
    url, path = db.execute(
        "SELECT url,body_path FROM fetch_event JOIN content_blob USING(blob_hash) "
        "WHERE ends_with(url,?) ORDER BY response_received_at DESC LIMIT 1",
        [suffix],
    ).fetchone()
    stamp = datetime(2026, 2, 1, tzinfo=UTC)
    record_fetch(
        db,
        root / ".passport/raw",
        body=transform(Path(path).read_bytes()),
        source_id="sec-edgar",
        url=url,
        requested_at=stamp,
        response_received_at=stamp,
        http_status=200,
        response_headers=headers or {},
        client_label="explicit synthetic archive mutation",
    )


def freeze_replacement(db):
    from passport.verify_inventory import freeze

    freeze(db, "TEST", "1", date(2010, 1, 1), date(2025, 12, 30))


def test_corrupt_compressed_receipt_on_second_row_invalidates_entire_run(project):
    from passport.verify import verify_bytes

    seed(project)
    with open_store(project / ".passport/passport.duckdb") as db:
        replace_capture(
            db, project, "/test.xml", lambda _: b"corrupt", headers={"content-encoding": "gzip"}
        )
        freeze_replacement(db)
    report = verify_bytes(
        b"series_id,period_start,period_end,value,unit\n"
        b"edgar:OTHER:revenue,2023-01-01,2023-03-31,3,USD\n"
        b"edgar:TEST:revenue:annual,2023-01-01,2023-12-31,3,USD\n",
        project=project,
        as_of="2024-02-22",
    )
    assert report["run_status"] == "INVALID"
    assert report["rows"] == [] and report["counts"]["checked"] == 0


def test_unmatched_independent_context_supersedes_cached_proof(project):
    seed(project)
    with open_store(project / ".passport/passport.duckdb") as db:
        replace_capture(db, project, "/test.xml", lambda b: b.replace(b"2023-01-01", b"2023-01-02"))
        freeze_replacement(db)
    (row,) = run(project)["rows"]
    assert row["status"] == "REVIEW_EVIDENCE"
    assert row["reference"] is None and row["candidate_trace"][0]["reason_code"] == "UNPROVEN_CELL"


def test_missing_required_submissions_page_bounds_no_winner(project):
    seed(project)

    def add_page(b):
        data = json.loads(b)
        data["filings"]["files"] = [
            dict(
                name="CIK0000000001-submissions-001.json",
                filingCount=1,
                filingFrom="2024-02-16",
                filingTo="2024-02-22",
            )
        ]
        return json.dumps(data).encode()

    with open_store(project / ".passport/passport.duckdb") as db:
        replace_capture(db, project, "CIK0000000001.json", add_page)
        freeze_replacement(db)
    (row,) = run(project)["rows"]
    assert row["inventory_state"] == "partial"
    assert row["reference"] is None and row["status"] == "REVIEW_EVIDENCE"


def test_quarterly_form_can_present_a_proven_annual_primary_column(project):
    seed(project)
    with open_store(project / ".passport/passport.duckdb") as db:
        for name in ["CIK0000000001.json", "-index.htm"]:
            replace_capture(db, project, name, lambda b: b.replace(b"10-K", b"10-Q"))
        freeze_replacement(db)
    (row,) = run(project)["rows"]
    assert row["status"] == "MATCH_EXACT"
    assert row["reference"]["form"] == "10-Q"
    assert row["reference"]["period_start"] == "2023-01-01"
