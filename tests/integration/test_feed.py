import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest
import yaml
from typer.testing import CliRunner

from passport.cli import app
from passport.connectors.csvfile import import_csv
from passport.connectors.http import Response
from passport.connectors.wikimedia import collect_views
from passport.feed import checksum, export_feed
from passport.store.duck import open_store

EXAMPLE = Path(__file__).parents[2] / "examples/csv_snapshot"


def test_receipt_gate_and_parquet_as_of(tmp_path):
    runner = CliRunner()
    assert runner.invoke(app, ["init", str(tmp_path)]).exit_code == 0
    passport = tmp_path / "passports/sample-file.yaml"
    passport.write_bytes((EXAMPLE / "sample-file.yaml").read_bytes())
    path = tmp_path / "input.csv"
    path.write_bytes((EXAMPLE / "sample.csv").read_bytes())
    series = ["csv:sample-file:activity"]
    before = datetime.now(UTC) - timedelta(seconds=1)
    assert import_csv(tmp_path, "sample-file", path) == 2
    cutoff = datetime.now(UTC)
    path.write_text(path.read_text().replace("42,count", "44,count"))
    import_csv(tmp_path, "sample-file", path)
    dest = tmp_path / "feed"
    with pytest.raises(ValueError, match="BLOCKED"):
        export_feed(tmp_path, series, cutoff, dest)
    with pytest.raises(ValueError, match="No eligible"):
        export_feed(tmp_path, series, before, dest, True)
    assert not dest.exists()
    # This attestation belongs to a synthetic fixture.
    data = yaml.safe_load(passport.read_text())
    data.update(
        declaration={"declared_by": "Fixture Author", "declared_at": before},
        review={"reviewer": "Fixture Reviewer", "reviewed_at": cutoff},
    )
    passport.write_text(yaml.safe_dump(data))
    assert export_feed(tmp_path, series, cutoff, dest) == 2
    manifest = json.loads((dest / "manifest.json").read_text())
    assert manifest["declaration_status"] == "PASS"
    assert all(checksum(dest / name) == digest for name, digest in manifest["sha256"].items())
    with duckdb.connect() as db:
        assert db.execute(
            "SELECT value,availability_basis FROM read_parquet(?) ORDER BY period_start",
            [str(dest / "observations.parquet")],
        ).fetchall() == [(42, "verified"), (48, "verified")]
    with pytest.raises(ValueError, match="already exists"):
        export_feed(tmp_path, series, cutoff, dest)
    path.write_text(path.read_text() + "activity,2025-09-02,2025-09-02,9,count\n")
    with pytest.raises(ValueError, match="duplicate"):
        import_csv(tmp_path, "sample-file", path)
    with open_store(tmp_path / ".passport/passport.duckdb") as db:
        assert db.execute("select count(*) from observation").fetchone() == (4,)
        assert db.execute("select count(*) from fetch_event").fetchone() == (3,)
        blob = db.execute(
            "SELECT body_path FROM content_blob JOIN fetch_event USING(blob_hash) "
            "ORDER BY requested_at LIMIT 1"
        ).fetchone()[0]
    Path(blob).write_bytes(b"changed")
    with pytest.raises(ValueError, match="INVALID raw"):
        export_feed(tmp_path, series, cutoff, tmp_path / "invalid")
    assert not (tmp_path / "invalid").exists()


def test_incomplete_wiki_response_yields_no_partial_observations(tmp_path):
    day = date(2025, 1, 1)
    answer = Response(
        200,
        "event",
        {
            "items": [
                {
                    "timestamp": "2025010100",
                    "views": 12,
                    "article": "Etsy",
                    "agent": "user",
                    "project": "en.wikipedia",
                    "access": "all-access",
                    "granularity": "daily",
                }
            ]
        },
    )
    with open_store(tmp_path / "db") as db:
        with pytest.raises(ValueError, match="Incomplete"):
            collect_views(db, lambda _: answer, "Etsy", day, day + timedelta(days=1))
        assert db.execute("select count(*) from observation").fetchone() == (0,)


def test_upgrade_old_fetches_and_foreign_keys(tmp_path):
    from importlib.resources import files

    path = tmp_path / "old.duckdb"
    legacy = (
        files("passport.store")
        .joinpath("schema.sql")
        .read_text()
        .replace("http_status INTEGER CHECK", "http_status INTEGER NOT NULL CHECK")
    )
    with duckdb.connect(str(path)) as db:
        db.execute(legacy)
        db.execute(
            "CREATE TABLE schema_version(version INTEGER PRIMARY KEY); "
            "INSERT INTO schema_version VALUES (1)"
        )
        db.execute("INSERT INTO content_blob VALUES ('abc','raw/abc',0)")
        db.execute(
            "INSERT INTO fetch_event VALUES ('old','abc','source','https://example.org',"
            "now(),now(),200,'{}','test')"
        )
    with open_store(path) as db:
        assert db.execute(
            "SELECT http_status FROM fetch_event WHERE fetch_id='old'"
        ).fetchone() == (200,)
        with pytest.raises(duckdb.ConstraintException):
            db.execute(
                "INSERT INTO fetch_event VALUES ('bad','missing','source','file:///data',"
                "now(),now(),NULL,'{}','test')"
            )
