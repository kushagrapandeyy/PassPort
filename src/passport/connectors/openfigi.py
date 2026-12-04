"""Current instrument candidates for an operator-selected incident."""

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from passport import watch
from passport.config import load_config
from passport.connectors.http import json_reader
from passport.project import Project
from passport.store.duck import open_store

MAPPING = "https://api.openfigi.com/v3/mapping"
FIELDS = ("figi", "ticker", "name", "exchCode", "securityType", "compositeFIGI", "shareClassFIGI")


def candidates(payload: Any) -> list[dict[str, str | None]]:
    if not isinstance(payload, list) or len(payload) != 1 or not isinstance(payload[0], dict):
        raise ValueError("Unexpected OpenFIGI mapping response")
    job = payload[0]
    if job.get("warning") == "No identifier found.":
        return []
    if not isinstance(job.get("data"), list) or "error" in job or "warning" in job:
        raise ValueError(
            f"OpenFIGI lookup failed: {job.get('error') or job.get('warning') or 'missing data'}"
        )
    rows = []
    for row in job["data"]:
        if not isinstance(row, dict) or not isinstance(row.get("figi"), str) or not row["figi"]:
            raise ValueError("OpenFIGI returned a candidate without a FIGI")
        if any(row.get(k) is not None and not isinstance(row[k], str) for k in FIELDS):
            raise ValueError("Unexpected OpenFIGI candidate fields")
        rows.append({k: row.get(k) for k in FIELDS})
    return rows


def lookup(
    account: Path, db: sqlite3.Connection, ident: int, exchange: str = "US"
) -> dict[str, Any]:
    ticker = watch.details(db, ident)["ticker"]
    exchange = exchange.strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{1,8}", exchange):
        raise ValueError("Use an OpenFIGI exchange code, such as US.")
    query = dict(idType="TICKER", idValue=ticker, exchCode=exchange, marketSecDes="Equity")
    Project.init(account)
    storage = load_config(account).storage_dir(account)
    with open_store(storage / "passport.duckdb") as receipts:
        read = json_reader(
            receipts,
            storage / "raw",
            "Passport research",
            "openfigi",
            0,
            request_json=json.dumps([query]).encode(),
        )
        response = read(MAPPING)
        matches = candidates(response.payload)
        receipt = receipts.execute(
            "SELECT response_received_at, blob_hash FROM fetch_event WHERE fetch_id=?",
            [response.fetch_id],
        ).fetchone()
        assert receipt is not None
    record = dict(
        query=query,
        candidates=matches,
        retrieved_at=receipt[0].isoformat(),
        fetch_id=response.fetch_id,
        sha256=receipt[1],
        source=MAPPING,
    )
    with db:
        db.execute(
            "INSERT INTO instrument_lookup(incident_id,record) VALUES (?,?)",
            (ident, json.dumps(record)),
        )
    return record
