import hashlib
import json
from datetime import UTC, datetime, timedelta

import duckdb
import pytest

from passport.store.duck import open_store
from passport.store.raw import record_fetch


def fetch(connection, directory, body=b'{"synthetic": true}', **overrides):
    stamp = datetime(2026, 11, 30, 12, tzinfo=UTC)
    arguments = dict(
        body=body,
        source_id="synthetic",
        url="https://example.org/data",
        requested_at=stamp,
        response_received_at=stamp + timedelta(seconds=1),
        http_status=200,
        response_headers={"Content-Type": "application/json", "Set-Cookie": "secret"},
        client_label="Passport test (analyst@example.org)",
    )
    arguments.update(overrides)
    return record_fetch(connection, directory, **arguments)


def test_repeated_content_has_distinct_events(tmp_path):
    db = open_store(tmp_path / "db.duckdb")
    try:
        first = fetch(db, tmp_path / "raw")
        second = fetch(db, tmp_path / "raw", http_status=429)
        assert first != second
        assert db.execute("SELECT count(*) FROM content_blob").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM fetch_event").fetchone()[0] == 2
        row = db.execute(
            "SELECT response_received_at, response_headers FROM fetch_event LIMIT 1"
        ).fetchone()
        assert row[0].utcoffset() == timedelta(0)
        assert json.loads(row[1]) == {"content-type": "application/json"}
        assert db.execute("SELECT body_path FROM content_blob").fetchone()[0]
    finally:
        db.close()


def test_distinct_bodies_and_corruption_detection(tmp_path):
    db = open_store(tmp_path / "db.duckdb")
    try:
        fetch(db, tmp_path / "raw", body=b"one")
        fetch(db, tmp_path / "raw", body=b"two")
        assert db.execute("SELECT count(*) FROM content_blob").fetchone()[0] == 2
        digest = hashlib.sha256(b"one").hexdigest()
        (tmp_path / "raw" / digest[:2] / digest).write_bytes(b"corrupt")
        with pytest.raises(ValueError, match="hash verification"):
            fetch(db, tmp_path / "raw", body=b"one")
        assert db.execute("SELECT count(*) FROM fetch_event").fetchone()[0] == 2
    finally:
        db.close()


@pytest.mark.parametrize(
    "changes",
    [
        {"requested_at": datetime(2026, 11, 30)},
        {"response_received_at": datetime(2026, 11, 29, tzinfo=UTC)},
        {"http_status": 999},
        {"client_label": " "},
    ],
)
def test_invalid_retrieval_has_no_records(tmp_path, changes):
    db = open_store(tmp_path / "db.duckdb")
    try:
        with pytest.raises(ValueError):
            fetch(db, tmp_path / "raw", **changes)
        assert db.execute("SELECT count(*) FROM fetch_event").fetchone()[0] == 0
    finally:
        db.close()


def test_future_schema_is_rejected(tmp_path):
    path = tmp_path / "db.duckdb"
    db = open_store(path)
    db.execute("UPDATE schema_version SET version = 999")
    db.close()
    with pytest.raises(ValueError, match="Unsupported store schema"):
        open_store(path)


def test_foreign_keys_and_run_status_constraint(tmp_path):
    db = open_store(tmp_path / "db.duckdb")
    try:
        with pytest.raises(duckdb.ConstraintException):
            db.execute("INSERT INTO series VALUES ('bad', 'flow', 'quarterly', 'missing')")
        with pytest.raises(duckdb.ConstraintException):
            db.execute(
                "INSERT INTO run VALUES "
                "('bad', now(), '{}', 'dev', 'BLOCKED', 'SKILL_OBSERVED', NULL)"
            )
    finally:
        db.close()
