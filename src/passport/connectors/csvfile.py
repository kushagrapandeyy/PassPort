"""Capture a user's CSV snapshot at the time Passport reads its bytes."""

import csv
import io
import math
import re
from datetime import UTC, date, datetime
from pathlib import Path

import yaml

from passport.config import load_config
from passport.passport_.schema import Passport
from passport.store.duck import open_store
from passport.store.raw import record_fetch


def import_csv(project: Path, source: str, path: Path) -> int:
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,62}", source) or source in {
        "edgar",
        "sec-edgar",
        "wikimedia",
        "wikimedia-pageviews",
    }:
        raise ValueError("Use a unique lowercase source ID containing letters, numbers or hyphens.")
    declaration = (project / "passports" / f"{source}.yaml").read_text()
    passport = Passport.model_validate(yaml.safe_load(declaration))
    if passport.source.id != source or passport.timing.timing_policy != "file_receipt_v1":
        raise ValueError("Set source.id to the source ID and timing_policy to file_receipt_v1.")
    storage = load_config(project).storage_dir(project)
    start = datetime.now(UTC)
    body = path.read_bytes()
    received = datetime.now(UTC)
    with open_store(storage / "passport.duckdb") as db:
        event = record_fetch(
            db,
            storage / "raw",
            body=body,
            source_id=source,
            url=path.resolve().as_uri(),
            requested_at=start,
            response_received_at=received,
            http_status=None,
            response_headers={},
            client_label="Passport local CSV import",
        )
        parser = csv.DictReader(io.StringIO(body.decode("utf-8-sig"), newline=""), strict=True)
        if parser.fieldnames != ["series", "period_start", "period_end", "value", "unit"]:
            raise ValueError("Expected CSV header: series,period_start,period_end,value,unit")
        db.execute("BEGIN")
        count = 0
        try:
            db.execute(
                "INSERT INTO passport VALUES (?,?,'draft',NULL,NULL,NULL,NULL) "
                "ON CONFLICT DO NOTHING",
                [source, declaration],
            )
            seen = set()
            for row in parser:
                name = row["series"]
                if None in row or not re.fullmatch(r"[A-Za-z0-9_-]+", name or ""):
                    raise ValueError(f"Invalid series or extra field on line {parser.line_num}")
                ident = f"csv:{source}:{name}"
                first, last = (
                    date.fromisoformat(row["period_start"]),
                    date.fromisoformat(row["period_end"]),
                )
                value = float(row["value"])
                unit = row["unit"].strip()
                key = (ident, first, last)
                if (
                    not unit
                    or not math.isfinite(value)
                    or key in seen
                    or not first <= last <= received.date()
                ):
                    raise ValueError(f"Invalid or duplicate observation on line {parser.line_num}")
                seen.add(key)
                db.execute(
                    "INSERT INTO series VALUES (?, 'flow', ?, ?) ON CONFLICT DO NOTHING",
                    [ident, passport.timing.period_granularity, source],
                )
                db.execute(
                    "INSERT INTO observation VALUES (?,?,?,?,?,?,NULL,?,"
                    "'file_receipt_v1','verified',false,?)",
                    [ident, first, last, value, unit, event, received, event],
                )
                count += 1
            if not count:
                raise ValueError("CSV contains no observations.")
            db.execute("COMMIT")
        except Exception:
            db.execute("ROLLBACK")
            raise
    return count
