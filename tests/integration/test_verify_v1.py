"""Public Costco exclusion regression and fail-closed inventory checks."""

import gzip
import hashlib
import json
from datetime import date, datetime
from pathlib import Path

import duckdb
import pytest

from passport import Project
from passport.store.duck import open_store
from passport.store.raw import record_fetch
from passport.verify import verify_bytes
from passport.verify_inventory import freeze

ROOT = Path(__file__).resolve().parents[2]
CIK = "0000909832"
BEFORE = "2024-10-09T03:59:59.999999Z"
BOUNDARY = "2024-10-09T04:00:00Z"
HEADER = b"series_id,period_start,period_end,value,unit\n"


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    path = tmp_path_factory.mktemp("costco")
    Project.init(path)
    (path / "passports/edgar.yaml").write_bytes(
        (ROOT / "tests/fixtures/verify_seed/test-only-edgar.yaml").read_bytes()
    )
    inventory = ROOT / "benchmarks/verify/v1/decisions/costco-sources.json"
    with open_store(path / ".passport/passport.duckdb") as db:
        for s in json.loads(inventory.read_bytes()):
            if s["http_status"] != 200:
                continue
            data = (ROOT / s["raw_path"]).read_bytes()
            if s["compression"] == "gzip":
                data = gzip.decompress(data)
            assert hashlib.sha256(data).hexdigest() == s["sha256"]
            stamp = datetime.fromisoformat(s["captured_at"])
            record_fetch(
                db,
                path / ".passport/raw",
                body=data,
                source_id="sec-edgar",
                url=s["url"],
                requested_at=stamp,
                response_received_at=stamp,
                http_status=200,
                response_headers={},
                client_label="offline SEC capture",
            )
        freeze(db, "COST", CIK, date(2023, 9, 3), date(2024, 10, 10))
    return path


def csv(operating="8114"):
    return (
        HEADER
        + b"edgar:COST:revenue:annual,2022-08-29,2023-09-03,242290,USDm\n"
        + (f"edgar:COST:operating_income:annual,2022-08-29,2023-09-03,{operating},USDm\n").encode()
    )


@pytest.mark.parametrize(
    ("cutoff", "accession"),
    [
        (BEFORE, "0000909832-23-000042"),
        (BOUNDARY, "0000909832-24-000049"),
        ("2024-10-09T04:00:00.000001Z", "0000909832-24-000049"),
    ],
)
def test_quarterly_annual_tags_require_annual_primary_statement(project, cutoff, accession):
    report = verify_bytes(csv(), project=project, as_of=cutoff)
    assert report["run_status"] == "OK", report["findings"]
    for row in report["rows"]:
        assert row["reference"]["accession"] == accession, row
        assert row["selection_state"] == "exact"
        assert row["status"] == "MATCH_EXACT"
        assert row["delta_usd"] == "0"
        rejected = [c for c in row["candidate_trace"] if c["status"] == "EXCLUDED"]
        assert len(rejected) == 3
        assert {c["reason_code"] for c in rejected} == {"PRIMARY_COLUMNS_OUTSIDE_INTERVAL"}
        if cutoff == BEFORE:
            assert "0000909832-24-000049" not in json.dumps(row)
    changed = verify_bytes(csv("1"), project=project, as_of=cutoff)
    assert [r["candidate_trace"] for r in changed["rows"]] == [
        r["candidate_trace"] for r in report["rows"]
    ]
    assert changed["rows"][1]["status"] == "VALUE_MISMATCH"


def test_no_inventory_abstains_without_asserting_reference(project, tmp_path):
    import shutil

    path = tmp_path / "copy"
    shutil.copytree(project, path)
    with duckdb.connect(str(path / ".passport/passport.duckdb")) as db:
        db.execute("DELETE FROM verify_inventory")
        db.execute(
            "INSERT INTO passport VALUES ('sec-edgar','fixture','draft',NULL,NULL,NULL,NULL)"
        )
        db.execute(
            "INSERT INTO series VALUES ('edgar:COST:revenue:annual','flow','annual','sec-edgar')"
        )
    report = verify_bytes(csv(), project=path, as_of=BEFORE)
    assert report["rows"][0]["status"] == "REVIEW_EVIDENCE"
    assert report["rows"][0]["reference"] is None


def test_refreeze_preserves_both_inventory_versions(tmp_path):
    path = tmp_path / "history.duckdb"
    with open_store(path) as db:
        first = freeze(db, "COST", CIK, date(2023, 1, 1), date(2024, 1, 1))
        second = freeze(db, "COST", CIK, date(2023, 1, 1), date(2024, 2, 1))
        assert db.execute("SELECT inventory_id FROM verify_inventory").fetchone() == (second,)
        ids = db.execute("SELECT inventory_id FROM verify_inventory_history").fetchall()
        assert set(ids) == {(first,), (second,)}
