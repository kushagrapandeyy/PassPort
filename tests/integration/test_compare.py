import json
from pathlib import Path

import duckdb
import pytest

from passport import compare_bundles
from passport.feed import checksum


def snapshot(directory: Path, rows):
    directory.mkdir()
    table = directory / "observations.parquet"
    with duckdb.connect() as db:
        db.execute(
            "CREATE TABLE obs(series_id TEXT,period_start DATE,period_end DATE,"
            "value DOUBLE,unit TEXT,vintage_id TEXT)"
        )
        db.executemany("INSERT INTO obs VALUES (?,DATE '2025-01-01',DATE '2025-03-31',?,?,?)", rows)
        db.sql(
            "SELECT *,NULL AS usable_from,NULL AS observed_at,'assumed' AS availability_basis,"
            "'v1' AS timing_policy,false AS derived,'sha' AS blob_hash,'fetch' AS fetch_id,"
            "'example' AS source_url FROM obs"
        ).write_parquet(str(table))
    manifest = {
        "schema_version": 1,
        "as_of": "2026-01-01T00:00:00Z",
        "purpose": "inspection",
        "declaration_status": "BLOCKED",
        "sources": {},
        "sha256": {table.name: checksum(table)},
    }
    (directory / "manifest.json").write_text(json.dumps(manifest))
    return directory


def test_markers_units_and_checksum(tmp_path):
    before = snapshot(tmp_path / "a", [(k, 10, "USD", "first") for k in "abcde"])
    after = snapshot(
        tmp_path / "b",
        [
            ("a", 9, "USD", "later"),
            ("b", 10, "EUR", "later"),
            ("c", 10, "USD", "later"),
            ("d", 10, "USD", "first"),
            ("f", 1, "USD", "new"),
        ],
    )
    diff = compare_bundles(before, after)
    assert [(r["marker"], r["delta"]) for r in diff["observations"]] == [
        ("VALUE_CHANGED", -1),
        ("UNIT_CHANGED", None),
        ("EVIDENCE_CHANGED", 0),
        ("UNCHANGED", 0),
        ("REMOVED", None),
        ("ADDED", None),
    ]
    assert diff["before"]["declaration_status"] == "BLOCKED"
    (before / "observations.parquet").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        compare_bundles(before, after)


def test_offline_example_via_cli_and_library():
    from datetime import date

    from typer.testing import CliRunner

    from passport import read_bundle
    from passport.cli import app

    path = Path(__file__).resolve().parents[2] / "examples/etsy/before"
    records = read_bundle(path, period_end=date(2025, 9, 30))
    result = CliRunner().invoke(app, ["read", str(path), "--period-end", "2025-09-30"])
    assert result.exit_code == 0
    assert json.loads(result.output) == records
    assert records["declaration_status"] == "BLOCKED"
    assert records["returned_rows"] == 1
    assert records["observations"][0]["value"] == 678026000
