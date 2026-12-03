"""Compare rows from a warehouse extract with a dated Passport bundle."""

import csv
import hashlib
import io
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from passport.render import read_bundle


def reconcile(
    extract: str | Path, bundle: str | Path, *, expected_series: str | None = None
) -> dict[str, Any]:
    """Check the submitted rows only. Report exact differences in the supplied unit."""
    snapshot = read_bundle(bundle)
    reference = {
        (row["series_id"], row["period_start"], row["period_end"]): row
        for row in snapshot["observations"]
    }
    body = Path(extract).read_bytes()
    reader = csv.DictReader(io.StringIO(body.decode("utf-8-sig"), newline=""), strict=True)
    columns = ["series_id", "period_start", "period_end", "value", "unit"]
    if reader.fieldnames != columns:
        raise ValueError(f"Expected CSV header: {','.join(columns)}")
    seen = set()
    exceptions = []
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
        fact = reference.get(key)
        if fact is None:
            reason = "MISSING_REFERENCE"
        elif fact["unit"] != row["unit"]:
            reason = "UNIT_MISMATCH"
        elif fact["derived"]:
            reason = "REVIEW_DERIVED"
        elif value != Decimal(str(fact["value"])):
            reason = "VALUE_MISMATCH"
        else:
            continue
        exceptions.append({"reason": reason, "input": row, "reference": fact})
    if not seen:
        raise ValueError("The extract contains no data rows")
    return {
        "reconciliation_version": 1,
        "extract_sha256": hashlib.sha256(body).hexdigest(),
        "as_of": snapshot["as_of"],
        "purpose": snapshot["purpose"],
        "declaration_status": snapshot["declaration_status"],
        "sources": snapshot["sources"],
        "checked": len(seen),
        "matched": len(seen) - len(exceptions),
        "exceptions": exceptions,
    }
