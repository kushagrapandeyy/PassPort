"""Versioned local DuckDB schema. Connections belong to the caller."""

from importlib.resources import files
from pathlib import Path

import duckdb

SCHEMA_VERSION = 2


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
        elif current == 1:
            # DuckDB requires dependent foreign keys to be removed to relax a column.
            tables = ("fetch_event", "observation", "derivation_input")
            for table in tables:
                connection.execute(f"CREATE TEMP TABLE saved_{table} AS SELECT * FROM {table}")
            for table in reversed(tables):
                connection.execute(f"DROP TABLE {table}")
            ddl = files("passport.store").joinpath("schema.sql").read_text().split(";")
            for table in tables:
                statement = next(s for s in ddl if s.strip().startswith(f"CREATE TABLE {table} ("))
                connection.execute(statement)
                connection.execute(f"INSERT INTO {table} SELECT * FROM saved_{table}")
                connection.execute(f"DROP TABLE saved_{table}")
            connection.execute("INSERT INTO schema_version VALUES (?)", [SCHEMA_VERSION])
        elif current != SCHEMA_VERSION:
            raise ValueError(f"Unsupported store schema {current}; expected {SCHEMA_VERSION}.")
        connection.execute("COMMIT")
    except Exception:
        connection.close()
        raise
    return connection
