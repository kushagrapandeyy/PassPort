"""Immutable response bytes and a distinct event for every retrieval."""

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

import duckdb

# Retain reproducibility metadata, never cookies or authorization headers.
SAFE_HEADERS = {"content-type", "content-encoding", "etag", "last-modified", "date", "retry-after"}


def record_fetch(
    connection: duckdb.DuckDBPyConnection,
    raw_dir: Path,
    *,
    body: bytes,
    source_id: str,
    url: str,
    requested_at: datetime,
    response_received_at: datetime,
    http_status: int | None,
    response_headers: dict[str, str],
    client_label: str,
) -> str:
    """Record before parsing, including non-2xx responses. Caller supplies a public URL."""
    for stamp in (requested_at, response_received_at):
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ValueError("Retrieval timestamps must be timezone-aware.")
    if response_received_at < requested_at:
        raise ValueError("Response cannot precede request.")
    if http_status is None and not url.startswith("file:"):
        raise ValueError("Only local file receipts can omit HTTP status.")
    if http_status is not None and not 100 <= http_status <= 599:
        raise ValueError("Invalid HTTP status.")
    if not source_id.strip() or not client_label.strip():
        raise ValueError("Source and client label are required.")
    blob_hash = hashlib.sha256(body).hexdigest()
    path = raw_dir.resolve() / blob_hash[:2] / blob_hash
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        # A crash cannot expose partially written bytes under a valid digest.
        with NamedTemporaryFile(dir=path.parent) as staging:
            staging.write(body)
            staging.flush()
            os.fsync(staging.fileno())
            try:
                os.link(staging.name, path)
            except FileExistsError:
                pass
    if path.read_bytes() != body:
        raise ValueError(f"Raw content failed hash verification: {blob_hash}")
    fetch_id = str(uuid4())
    headers = {
        key.lower(): value for key, value in response_headers.items() if key.lower() in SAFE_HEADERS
    }
    connection.execute("BEGIN TRANSACTION")
    try:
        connection.execute(
            "INSERT INTO content_blob VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
            [blob_hash, str(path), len(body)],
        )
        connection.execute(
            "INSERT INTO fetch_event VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                fetch_id,
                blob_hash,
                source_id,
                url,
                requested_at,
                response_received_at,
                http_status,
                json.dumps(headers),
                client_label,
            ],
        )
        connection.execute("COMMIT")
    except Exception:
        connection.execute("ROLLBACK")
        raise
    return fetch_id
