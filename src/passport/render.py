"""Portable observation documents derived from a published Passport feed."""

import json
from datetime import date
from html import escape
from pathlib import Path
from typing import Any

import duckdb

from passport.feed import checksum


def read_bundle(
    directory: str | Path, *, period_end: date | None = None, limit: int | None = None
) -> dict[str, Any]:
    """Return JSON-compatible rows, newest period first, with a matched-row count."""
    if limit is not None and limit < 1:
        raise ValueError("limit must be positive")
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text())
    if manifest["schema_version"] != 1:
        raise ValueError("Unsupported bundle schema")
    if checksum(directory / "observations.parquet") != manifest["sha256"]["observations.parquet"]:
        raise ValueError("Observation checksum mismatch")
    query = "SELECT * FROM read_parquet(?)"
    params: list[Any] = [str(directory / "observations.parquet")]
    if period_end is not None:
        query += " WHERE period_end=?"
        params.append(period_end)
    with duckdb.connect() as db:
        db.execute("SET TimeZone='UTC'")
        matched = db.execute("SELECT count(*) FROM (" + query + ")", params).fetchall()[0][0]
        query += " ORDER BY period_end DESC, series_id, period_start"
        if limit is not None:
            query += " LIMIT ?"
            params.append(limit)
        cursor = db.execute(query, params)
        fields = [c[0] for c in cursor.description]
        rows = [
            {
                k: (v.isoformat() if isinstance(v, date) else v)
                for k, v in zip(fields, row, strict=True)
            }
            for row in cursor.fetchall()
        ]
    return {
        "document_version": 1,
        "as_of": manifest["as_of"],
        "purpose": manifest["purpose"],
        "declaration_status": manifest["declaration_status"],
        "sources": manifest["sources"],
        "period_end_filter": period_end.isoformat() if period_end else None,
        "matched_rows": matched,
        "returned_rows": len(rows),
        "observations": rows,
    }


def markdown(data: dict[str, Any]) -> str:
    def cell(value: object) -> str:
        return escape(str(value)).replace("|", "&#124;").replace("\n", " ").replace("\r", " ")

    lines = [
        "# Passport observations",
        "",
        f"As of {data['as_of']} · {data['purpose']} · declarations {data['declaration_status']}",
        "",
        f"Showing {data['returned_rows']} of {data['matched_rows']} matching observations.",
        "",
    ]
    for source, details in data["sources"].items():
        for finding in details["findings"]:
            lines.append(f"- {cell(source)} — {cell(finding['message'])}")
    columns = {
        "Series": "series_id",
        "Start": "period_start",
        "End": "period_end",
        "Value": "value",
        "Unit": "unit",
        "Vintage": "vintage_id",
        "Observed at": "observed_at",
        "Usable from": "usable_from",
        "Timing basis": "availability_basis",
        "Fetch ID": "fetch_id",
    }
    lines.extend(
        ["", "| " + " | ".join(columns) + " |", "| " + " | ".join("---" for _ in columns) + " |"]
    )
    for row in data["observations"]:
        lines.append(
            "| "
            + " | ".join(cell(row[k]) if row[k] is not None else "—" for k in columns.values())
            + " |"
        )
    return "\n".join(lines) + "\n"
