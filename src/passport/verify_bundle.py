"""Validate the envelope of a saved bundle and compare with the existing snapshot rules."""

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

import duckdb
import yaml

from passport.feed import checksum
from passport.passport_.gate import gate
from passport.passport_.schema import Passport
from passport.reconcile import SubmittedRow, compare_extract, parse_extract
from passport.render import read_bundle
from passport.verify_input import InputError, parse_cutoff


def bundle_input(body: bytes) -> list[SubmittedRow]:
    try:
        return parse_extract(body)
    except UnicodeDecodeError as exc:
        raise InputError("Save the snapshot CSV as UTF-8.") from exc
    except (csv.Error, ValueError) as exc:
        raise InputError(str(exc)) from exc


def bundle_metadata(bundle: Path) -> tuple[dict[str, Any], str]:
    """Check only locally recorded bundle members. The digest identifies the manifest bytes."""
    raw = (bundle / "manifest.json").read_bytes()
    manifest = json.loads(raw)
    hashes = manifest["sha256"]
    sources = manifest["sources"]
    if (
        manifest["schema_version"] != 1
        or manifest["purpose"] not in {"declared_feed", "inspection"}
        or not isinstance(sources, dict)
        or not sources
    ):
        raise ValueError("Unsupported snapshot.")
    _, comparator, _ = parse_cutoff(manifest["as_of"])
    if comparator != "<=":
        raise ValueError("The bundle cutoff must be an offset-aware timestamp.")
    names = {"observations.parquet", "lineage.parquet"}
    blocked = False
    for source, description in sources.items():
        name = description["file"]
        if not isinstance(name, str) or Path(name).name != name or not name.endswith(".yaml"):
            raise ValueError("Invalid bundled declaration name.")
        names.add(name)
        declaration_path = bundle / name
        if declaration_path.is_symlink():
            raise ValueError("Invalid bundle member.")
        declaration = Passport.model_validate(yaml.safe_load(declaration_path.read_bytes()))
        findings = gate(declaration)
        if declaration.source.id != source or [f.code for f in findings] != [
            f["code"] for f in description["findings"]
        ]:
            raise ValueError("Bundle declaration conflicts with recorded source.")
        blocked |= bool(findings)
    if set(hashes) != names:
        raise ValueError("Unexpected bundle file inventory.")
    for name in names:
        path = bundle / name
        if path.is_symlink() or checksum(path) != hashes[name]:
            raise ValueError("Bundle file integrity check failed.")
    if manifest["declaration_status"] != ("BLOCKED" if blocked else "PASS") or (
        blocked and manifest["purpose"] == "declared_feed"
    ):
        raise ValueError("Bundle declaration status conflicts with its contents.")
    return manifest, hashlib.sha256(raw).hexdigest()


def verify_bundle(extract: Path, bundle: Path) -> dict[str, Any]:
    """Return the explicit bundle facade. CSV usage errors propagate to the caller."""
    bundle = bundle.resolve()
    report: dict[str, Any] = {
        "schema_version": 1,
        "kind": "snapshot_comparison",
        "mode": "bundle",
        "run_status": "INVALID",
        "bundle": str(bundle),
        "bundle_sha256": None,
        "as_of": None,
        "purpose": None,
        "declaration_status": "UNCHECKED",
        "counts": {"checked": 0, "matched": 0, "exceptions": 0},
        "exceptions": [],
        "findings": [],
    }
    try:
        body = extract.read_bytes()
    except OSError:
        report["findings"] = [dict(code="input_unreadable", message="Choose a readable local CSV.")]
        return report
    rows = bundle_input(body)
    try:
        manifest, digest = bundle_metadata(bundle)
        snapshot = read_bundle(bundle)
        if checksum(bundle / "manifest.json") != digest:
            raise ValueError("Bundle changed during verification.")
        result = compare_extract(rows, snapshot, hashlib.sha256(body).hexdigest())
        report.update(
            run_status="OK",
            bundle_sha256=digest,
            extract_sha256=result["extract_sha256"],
            as_of=manifest["as_of"],
            purpose=manifest["purpose"],
            declaration_status=manifest["declaration_status"],
            counts=dict(
                checked=result["checked"],
                matched=result["matched"],
                exceptions=len(result["exceptions"]),
            ),
            exceptions=result["exceptions"],
        )
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        ArithmeticError,
        duckdb.Error,
        yaml.YAMLError,
    ):
        report["findings"] = [
            dict(
                code="invalid_bundle",
                message=(
                    "Restore the manifest, observations, lineage and declarations "
                    "from the same export."
                ),
            )
        ]
    return report
