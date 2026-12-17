import gzip
import hashlib
import json
import socket
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest
from lxml import html
from typer.testing import CliRunner
from verify_test_inventory import declare

from passport.cli import app
from passport.comparison import compare_documents
from passport.connectors import edgar
from passport.connectors.http import Response
from passport.filing_proof import ingest
from passport.project import Project
from passport.store.duck import open_store
from passport.store.raw import record_fetch
from passport.verify import markdown, verify_rows

FIXTURES = Path(__file__).parents[1] / "fixtures"
CORPUS = FIXTURES / "verify_corpus"
SEED = FIXTURES / "verify_seed"
LABELS = json.loads((CORPUS / "seed-labels.json").read_bytes())
HEADER = "series_id,period_start,period_end,value,unit\n"
BRK = "edgar:BRK-B:revenue:annual"


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    root = tmp_path_factory.mktemp("verify")
    Project.init(root)
    (root / "passports/edgar.yaml").write_bytes((SEED / "test-only-edgar.yaml").read_bytes())
    sources = {s["url"]: s for s in json.loads((CORPUS / "sources.json").read_bytes())}
    with open_store(root / ".passport/passport.duckdb") as db:

        def receipt(url, body):
            return record_fetch(
                db,
                root / ".passport/raw",
                body=body,
                source_id="sec-edgar",
                url=url,
                requested_at=datetime(2026, 1, 1, tzinfo=UTC),
                response_received_at=datetime(2026, 1, 1, tzinfo=UTC),
                http_status=200,
                response_headers={},
                client_label="offline fixture",
            )

        def read(url):
            s = sources[url]
            body = (CORPUS / s["path"]).read_bytes()
            if s.get("encoding") == "gzip":
                body = gzip.decompress(body)
            assert hashlib.sha256(body).hexdigest() == s["sha256"]
            return Response(200, receipt(url, body), body)

        for cik, ticker, year in [("1067983", "BRK-B", 2016), ("1364479", "HTZ", 2013)]:
            data = gzip.decompress((SEED / f"{int(cik):010d}-revenues.json.gz").read_bytes())
            event = receipt(
                f"https://data.sec.gov/api/xbrl/companyconcept/CIK{int(cik):010d}/us-gaap/Revenues.json",
                data,
            )
            facts = []
            filings = []
            for row in json.loads(data)["units"]["USD"]:
                if row.get("start") != f"{year}-01-01" or row["end"] != f"{year}-12-31":
                    continue
                acc = row["accn"]
                prefix = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}"
                index = f"{prefix}/{acc}-index.htm"
                if index not in sources:
                    continue
                doc = html.fromstring(read(index).payload)
                stamp = doc.xpath("string(//div[text()='Accepted']/following-sibling::div[1])")
                observed = datetime.fromisoformat(stamp).replace(tzinfo=edgar.ET)
                filings.append((acc, row["form"], row["filed"], observed))
                usable = edgar.usable_time(date.fromisoformat(row["filed"]), observed)
                facts.append(
                    edgar.Fact(
                        date.fromisoformat(row["start"]),
                        date.fromisoformat(row["end"]),
                        acc,
                        row["val"],
                        "annual",
                        observed,
                        usable,
                        False,
                        event,
                    )
                )
            edgar.persist(db, f"edgar:{ticker}:revenue", "test fixture", facts)
            for fact in facts:
                assert ingest(db, read, ticker, "revenue", fact.accession, cik) > 0
            declare(db, root, cik, ticker, filings)
    return root


def extract(
    tmp_path, value="223604", series=BRK, start="2016-01-01", end="2016-12-31", unit="USDm"
):
    path = tmp_path / "extract.csv"
    path.write_text(HEADER + f"{series},{start},{end},{value},{unit}\n")
    return path


def snapshot(root):
    return {
        p.relative_to(root): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
        for p in root.rglob("*")
        if p.is_file()
    }


def test_labeled_seeds(project, tmp_path, monkeypatch):
    def offline(*args, **kwargs):
        pytest.fail("verify attempted network access")

    monkeypatch.setattr(socket.socket, "connect", offline)
    before = snapshot(project)
    for case in LABELS["cases"]:
        for replay in case["replay"]:
            ref = LABELS["references"][replay["expected_reference"]]
            file = extract(
                tmp_path,
                replay["input_usd"],
                case["series_id"],
                ref["period_start"],
                ref["period_end"],
                "USD",
            )
            report = verify_rows(file, project=project, as_of=replay["cutoff"])
            assert report["run_status"] == "OK", report["findings"]
            (r,) = report["rows"]
            assert (r["status"], r["delta_usd"]) == (replay["expected_status"], replay["delta_usd"])
            observed = r["reference"]
            for actual, expected in [
                ("accession", "accession"),
                ("context_id", "context_id"),
                ("value_usd", "normalized_usd"),
                ("decimals", "decimals"),
                ("statement_row", "table_row_one_based"),
                ("statement_column", "cell_one_based"),
            ]:
                assert observed[actual] == ref[expected]
            assert report == verify_rows(file, project=project, as_of=replay["cutoff"])
    assert snapshot(project) == before


def test_change_boundary_and_cli(project, tmp_path):
    file = extract(tmp_path)
    runner = CliRunner()

    def run(cutoff, fmt="json"):
        return runner.invoke(
            app,
            ["verify", str(file), "--project", str(project), "--as-of", cutoff, "--format", fmt],
        )

    before = run("2019-02-26T04:59:59.999999Z")
    assert before.exit_code == 0 and "0001193125-19-048926" not in before.stdout
    after = run("2019-02-26T05:00:00Z")
    assert after.exit_code == 3
    report = json.loads(after.stdout)
    assert report["rows"][0]["reference"]["caveat"] == "PRESENTATION_CHANGE"
    assert run("2019-02-26T05:00:00Z", "md").stdout == markdown(report)
    assert run("2019-02-26T00:00:00").exit_code == 2


def test_review_and_integrity(project, tmp_path):
    # Copy database only; production raw content stays read-only throughout the test.
    import shutil

    root = tmp_path / "project"
    Project.init(root)
    (root / "passports/edgar.yaml").write_bytes((project / "passports/edgar.yaml").read_bytes())
    dest = root / ".passport/passport.duckdb"
    shutil.copyfile(project / ".passport/passport.duckdb", dest)
    file = extract(tmp_path)

    def run():
        return verify_rows(file, project=root, as_of="2019-02-26")

    with duckdb.connect(str(dest)) as db:
        db.execute("DELETE FROM filing_fact_evidence WHERE vintage_id='0001193125-19-048926'")
    assert run()["rows"][0]["status"] == "VALUE_MISMATCH"  # Reparse retained source bytes.
    with duckdb.connect(str(dest)) as db:
        blob = db.execute(
            "SELECT blob_hash FROM fetch_event WHERE url LIKE '%Revenues.json' "
            "AND url LIKE '%1067983%' LIMIT 1"
        ).fetchone()[0]
        corrupt = tmp_path / "bad"
        corrupt.write_bytes(b"damaged")
        db.execute("UPDATE content_blob SET body_path=? WHERE blob_hash=?", [str(corrupt), blob])
    assert run()["run_status"] == "INVALID" and run()["rows"] == []


def test_paired_cost_control():
    def doc(key):
        ref = LABELS["references"][key + "/costs_and_expenses"]
        row = dict(
            series_id="paired:costs",
            period_start=ref["period_start"],
            period_end=ref["period_end"],
            vintage_id=key,
            value=int(ref["normalized_usd"]),
            unit="USD",
            usable_from=ref["usable_utc"],
            observed_at=ref["accepted_utc"],
            availability_basis="rule_based",
            timing_policy="sec_conservative_v1",
            derived=False,
            blob_hash=ref["statement_sha256"],
            fetch_id=key,
            source_url=ref["statement"],
        )
        return dict(
            as_of=ref["usable_utc"],
            purpose="benchmark",
            declaration_status="PASS",
            sources=[],
            observations=[row],
        )

    assert compare_documents(doc("0001193125-17-056969"), doc("0001193125-19-048926"))[
        "counts"
    ] == {"EVIDENCE_CHANGED": 1}


def test_blocked_unknown_and_missing(project, tmp_path):
    file = extract(tmp_path)
    draft = tmp_path / "draft"
    Project.init(draft)
    args = ["verify", str(file), "--as-of", "2019-02-25", "--project", str(draft)]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 1 and json.loads(result.stdout)["run_status"] == "BLOCKED"
    for options, expected in [
        ({"series": "edgar:NONE:revenue", "unit": "JPY"}, "UNIT_MISMATCH"),
        ({"series": "edgar:NONE:revenue"}, "UNKNOWN_SERIES"),
        ({"end": "2016-12-30"}, "MISSING_REFERENCE"),
    ]:
        file = extract(tmp_path, **options)
        assert (
            verify_rows(file, project=project, as_of="2019-02-25")["rows"][0]["status"] == expected
        )


def test_collection_reuses_archived_receipts(tmp_path, project, monkeypatch):
    import shutil

    from passport.filing_proof import collect_proof

    root = tmp_path / "cached"
    shutil.copytree(project, root)
    monkeypatch.setenv("PASSPORT_USER_AGENT", "Offline Agent (offline@example.org)")
    monkeypatch.setattr(socket.socket, "connect", lambda *_: pytest.fail("unexpected network"))
    path = root / ".passport/passport.duckdb"
    with duckdb.connect(str(path), read_only=True) as db:
        before = db.execute("SELECT count(*) FROM fetch_event").fetchone()
    assert collect_proof(root, "BRK-B", "revenue", "0001193125-19-048926", 1067983) == 1
    with duckdb.connect(str(path), read_only=True) as db:
        assert db.execute("SELECT count(*) FROM fetch_event").fetchone() == before
