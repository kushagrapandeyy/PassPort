"""Compare selected observations in two previously exported Passport bundles."""

from pathlib import Path
from typing import Any

from passport.render import read_bundle


def compare_bundles(before: str | Path, after: str | Path) -> dict[str, Any]:
    """Compare periods across bundles, including absences and changes in source vintage."""

    return compare_documents(read_bundle(before), read_bundle(after))


def compare_documents(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Compare two already validated observation documents."""

    def read(data: dict[str, Any]) -> tuple[dict[str, Any], dict[tuple[str, ...], dict[str, Any]]]:
        rows: dict[tuple[str, ...], dict[str, Any]] = {
            (r["series_id"], r["period_start"], r["period_end"]): r for r in data["observations"]
        }
        return {k: data[k] for k in ("as_of", "purpose", "declaration_status", "sources")}, rows

    left, old = read(before)
    right, new = read(after)
    changes = []
    counts: dict[str, int] = {}
    for key in sorted(old.keys() | new.keys()):
        a, b = old.get(key), new.get(key)
        delta = None
        if a is None:
            marker = "ADDED"
        elif b is None:
            marker = "REMOVED"
        elif a["unit"] != b["unit"]:
            marker = "UNIT_CHANGED"
        else:
            delta = b["value"] - a["value"]
            if delta:
                marker = "VALUE_CHANGED"
            elif any(
                a[k] != b[k]
                for k in (
                    "vintage_id",
                    "usable_from",
                    "observed_at",
                    "availability_basis",
                    "timing_policy",
                    "derived",
                    "blob_hash",
                    "fetch_id",
                    "source_url",
                )
            ):
                marker = "EVIDENCE_CHANGED"
            else:
                marker = "UNCHANGED"
        counts[marker] = counts.get(marker, 0) + 1
        changes.append(
            dict(
                series_id=key[0],
                period_start=key[1],
                period_end=key[2],
                marker=marker,
                delta=delta,
                before=a,
                after=b,
            )
        )
    return {
        "comparison_version": 1,
        "before": left,
        "after": right,
        "counts": counts,
        "observations": changes,
    }
