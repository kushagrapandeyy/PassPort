"""Compare rows from a warehouse extract with a dated Passport bundle."""

import csv
import hashlib
import io
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from passport.render import read_bundle


@dataclass(frozen=True)
class SubmittedRow:
    key: tuple[str, str, str]
    value: Decimal
    original: dict[str, str]


def parse_extract(body: bytes, expected_series: str | None = None) -> list[SubmittedRow]:
    """Read the snapshot CSV format without opening a bundle or comparing any values."""
    reader = csv.DictReader(io.StringIO(body.decode("utf-8-sig"), newline=""), strict=True)
    columns = ["series_id", "period_start", "period_end", "value", "unit"]
    if reader.fieldnames != columns:
        raise ValueError(f"Expected CSV header: {','.join(columns)}")
    seen = set()
    rows = []
    for row in reader:
        try:
            if None in row or any(not row[c] or not row[c].strip() for c in columns):
                raise ValueError
            value = Decimal(row["value"])
            start, end = (date.fromisoformat(row[c]) for c in columns[1:3])
            key = (row["series_id"], start.isoformat(), end.isoformat())
            if start > end or not value.is_finite() or key in seen:
                raise ValueError
        except (ValueError, InvalidOperation) as exc:
            raise ValueError(f"Invalid or duplicate extract row on line {reader.line_num}") from exc
        if expected_series is not None and key[0] != expected_series:
            raise ValueError(f"Line {reader.line_num}: expected series {expected_series}")
        seen.add(key)
        rows.append(SubmittedRow(key, value, row))
    if not rows:
        raise ValueError("The extract contains no data rows")
    return rows


def compare_extract(
    rows: list[SubmittedRow], snapshot: dict[str, Any], input_digest: str
) -> dict[str, Any]:
    reference = {
        (row["series_id"], row["period_start"], row["period_end"]): row
        for row in snapshot["observations"]
    }
    exceptions = []
    for submitted in rows:
        row = submitted.original
        fact = reference.get(submitted.key)
        if fact is None:
            reason = "MISSING_REFERENCE"
        elif fact["unit"] != row["unit"]:
            reason = "UNIT_MISMATCH"
        elif fact["derived"]:
            reason = "REVIEW_DERIVED"
        elif submitted.value != Decimal(str(fact["value"])):
            reason = "VALUE_MISMATCH"
        else:
            continue
        exceptions.append({"reason": reason, "input": row, "reference": fact})
    return {
        "reconciliation_version": 1,
        "extract_sha256": input_digest,
        "as_of": snapshot["as_of"],
        "purpose": snapshot["purpose"],
        "declaration_status": snapshot["declaration_status"],
        "sources": snapshot["sources"],
        "checked": len(rows),
        "matched": len(rows) - len(exceptions),
        "exceptions": exceptions,
    }


def reconcile(
    extract: str | Path, bundle: str | Path, *, expected_series: str | None = None
) -> dict[str, Any]:
    """Check the submitted rows only. Report exact differences in the supplied unit."""
    snapshot = read_bundle(bundle)
    body = Path(extract).read_bytes()
    return compare_extract(
        parse_extract(body, expected_series), snapshot, hashlib.sha256(body).hexdigest()
    )
