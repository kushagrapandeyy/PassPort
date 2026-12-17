"""Read-only readiness checks, snapshot context and failures outside numeric scoring."""

import hashlib
import json
import runpy
import shutil
import socket
from datetime import date
from pathlib import Path

import duckdb
import pytest

from passport import Project
from passport.store.duck import open_store
from passport.verify_input import InputError
from passport.verify_inventory import freeze, identity
from passport.verify_plan import report_exit, report_markdown, verification_plan, verify_bundle

ROOT = Path(__file__).resolve().parents[2]
BUNDLE = ROOT / "examples/etsy"
EXTRACT = ROOT / "examples/fundamentals.csv"
CUTOFF = "2024-10-09T04:00:00Z"
TICKER = "COST"
CIK = "0000909832"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Read-only plan attempted network I/O")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)


def files(path):
    return {
        file.relative_to(path): hashlib.sha256(file.read_bytes()).digest()
        for file in path.rglob("*")
        if file.is_file()
    }


def prepare(path):
    runpy.run_path(str(ROOT / "examples/verify_agent/prepare.py"))["prepare"](path)


def test_ready_plan_hashes_project_before_and_after(tmp_path):
    path = tmp_path / "p"
    prepare(path)
    before = files(path)
    plan = verification_plan(EXTRACT, project=path, as_of=CUTOFF)
    assert report_exit(plan) == 0
    assert plan["context"]["comparator"] == "<="
    (window,) = plan["context"]["evidence_windows"]
    assert window["inventory_id"]
    assert (window["ticker"], window["cik"]) == (TICKER, CIK)
    assert all(k not in plan for k in ("rows", "reference", "delta_usd"))
    assert before == files(path)


def test_ingested_project_without_the_front_filing_identifies_missing_document(tmp_path):
    path = tmp_path / "p"
    prepare(path)
    with duckdb.connect(str(path / ".passport/passport.duckdb")) as db:
        # Omit the newest index from the active inventory while preserving the original archive.
        ticker, _, data = db.execute("SELECT * FROM verify_inventory").fetchone()
        manifest = json.loads(data)
        prefix = "https://www.sec.gov/Archives/edgar/data/909832/000090983224000049/"
        del manifest["sources"][prefix + "index.json"]

        db.execute(
            "UPDATE verify_inventory SET inventory_id=?,manifest=? WHERE ticker=?",
            [identity(manifest), json.dumps(manifest), ticker],
        )
    before = files(path)
    plan = verification_plan(EXTRACT, project=path, as_of=CUTOFF)
    assert report_exit(plan) == 3
    (issue,) = plan["checks"]
    assert issue["code"] == "missing_filing_document"
    assert "0000909832-24-000049" in issue["message"] and "index.json" in issue["message"]
    assert files(path) == before


def test_partial_inventory_and_bad_fingerprint_are_distinct(tmp_path):
    path = tmp_path / "p"
    prepare(path)
    database = path / ".passport/passport.duckdb"
    with open_store(database) as db:
        freeze(db, TICKER, CIK, date(2023, 9, 3), date(2024, 10, 1))
    plan = verification_plan(EXTRACT, project=path, as_of=CUTOFF)
    assert report_exit(plan) == 3
    assert "partial_inventory" in {c["code"] for c in plan["checks"]}
    with duckdb.connect(str(database)) as db:
        db.execute("UPDATE verify_inventory SET inventory_id='invalid'")
    failed = verification_plan(EXTRACT, project=path, as_of=CUTOFF)
    assert report_exit(failed) == 1 and failed["state"] == "invalid_context"


def test_unsigned_declaration_then_missing_inventory(tmp_path):
    path = tmp_path / "p"
    Project.init(path)
    plan = verification_plan(EXTRACT, project=path, as_of="2024-10-09")
    assert plan["context"]["comparator"] == "<"
    assert plan["context"]["effective_cutoff"] == "2024-10-10T04:00:00+00:00"
    assert plan["context"]["declaration_status"] == "BLOCKED"
    assert report_exit(plan) == 3 and "source owner" in plan["next_actions"][0]
    shutil.copyfile(
        ROOT / "tests/fixtures/verify_seed/test-only-edgar.yaml", path / "passports/edgar.yaml"
    )
    plan = verification_plan(EXTRACT, project=path, as_of=CUTOFF)
    assert report_exit(plan) == 3
    assert {"missing_inventory", "unknown_series"} == {c["code"] for c in plan["checks"]}


def test_snapshot_metadata_and_tampered_lineage(tmp_path):
    snapshot = tmp_path / "bundle"
    shutil.copytree(BUNDLE / "before", snapshot)
    extract = BUNDLE / "warehouse.csv"
    plan = verification_plan(extract, bundle=snapshot)
    assert report_exit(plan) == 0 and plan["context"]["declaration_status"] == "BLOCKED"
    assert plan["context"]["purpose"] == "inspection"
    result = verify_bundle(extract, snapshot)
    assert plan["context"]["bundle_sha256"] == result["bundle_sha256"]
    (snapshot / "lineage.parquet").write_bytes(b"different")
    plan = verification_plan(extract, bundle=snapshot)
    assert report_exit(plan) == 1 and plan["checks"][0]["code"] == "invalid_bundle"
    blocked = verify_bundle(extract, snapshot)
    assert report_exit(blocked) == 1
    assert blocked["counts"]["checked"] == 0 and not blocked["exceptions"]
    assert "before scoring" in report_markdown(blocked)


def test_bad_input_is_usage_error_even_for_missing_context(tmp_path):
    csv = tmp_path / "bad.csv"
    csv.write_bytes(b"invalid")
    for context in ({"bundle": tmp_path}, {"project": tmp_path, "as_of": CUTOFF}):
        with pytest.raises(InputError):
            verification_plan(csv, **context)
    for context in ({"as_of": "2024-10-09T04:00"}, {"project": tmp_path, "bundle": tmp_path}):
        with pytest.raises(InputError):
            verification_plan(EXTRACT, **context)
