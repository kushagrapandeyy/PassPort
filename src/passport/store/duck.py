"""Versioned local DuckDB schema. Connections belong to the caller."""

from importlib.resources import files
from pathlib import Path

import duckdb

SCHEMA_VERSION = 1


def open_store(path: Path) -> duckdb.DuckDBPyConnection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = duckdb.connect(str(path))
    try:
        connection.execute("SET TimeZone = 'UTC'")
        connection.execute("BEGIN TRANSACTION")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY)"
        )
        version = connection.execute("SELECT max(version) FROM schema_version").fetchone()
        current = version[0] if version else None
        if current is None:
            connection.execute(files("passport.store").joinpath("schema.sql").read_text())
            connection.execute("INSERT INTO schema_version VALUES (?)", [SCHEMA_VERSION])
        elif current != SCHEMA_VERSION:
            raise ValueError(f"Unsupported store schema {current}; expected {SCHEMA_VERSION}.")
        connection.execute("COMMIT")
    except Exception:
        connection.close()
        raise
    return connection
