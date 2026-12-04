"""Query a FRED series as it stood on a given vintage date (API version 1)."""

import json
import os
import re
import ssl
from contextlib import closing
from datetime import UTC, date, datetime
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import certifi
from dotenv import dotenv_values

from passport.config import load_config
from passport.project import Project
from passport.store.duck import open_store
from passport.store.raw import record_fetch

HOST = "api.stlouisfed.org"
ENDPOINT = "/fred/series/observations"


def fred_observations(
    series_id: str,
    *,
    project: str | Path = ".",
    as_of: date | None = None,
    start: date | None = None,
    end: date | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Return up to limit observations newest first. Values retain FRED's decimal strings."""
    root = Path(project)
    series = series_id.strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", series):
        raise ValueError("Use a FRED series ID, for example GDP or UNRATE.")
    if not 1 <= limit <= 100000 or (start and end and start > end):
        raise ValueError("Use a limit from 1 to 100000 and a start date on or before end.")
    key = os.getenv("FRED_API_KEY") or dotenv_values(root / ".env.local", interpolate=False).get(
        "FRED_API_KEY"
    )
    if not key or not re.fullmatch(r"[a-z0-9]{32}", key):
        raise ValueError(
            "Set a 32-character lowercase alphanumeric FRED_API_KEY in the environment "
            "or the project's .env.local."
        )
    vintage = as_of or datetime.now(ZoneInfo("America/Chicago")).date()
    params = dict(
        series_id=series,
        realtime_start=vintage.isoformat(),
        realtime_end=vintage.isoformat(),
        file_type="json",
        order_by="observation_date",
        sort_order="desc",
        limit=str(limit),
    )
    if start:
        params["observation_start"] = start.isoformat()
    if end:
        params["observation_end"] = end.isoformat()
    path = ENDPOINT + "?" + urlencode(params)
    public_url = f"https://{HOST}{path}"
    Project.init(root)
    storage = load_config(root).storage_dir(root)
    started = datetime.now(UTC)
    try:
        with closing(
            HTTPSConnection(
                HOST, timeout=30, context=ssl.create_default_context(cafile=certifi.where())
            )
        ) as conn:
            conn.request(
                "GET", path + "&api_key=" + key, headers={"User-Agent": "Passport research"}
            )
            response = conn.getresponse()
            body = response.read()
            received = datetime.now(UTC)
            status = response.status
    except (OSError, HTTPException):
        raise ValueError(
            "Unable to retrieve observations from FRED. Check network access and retry."
        ) from None
    # Some upstream errors echo query parameters. Never persist credential-bearing content.
    if key.encode() in body:
        raise ValueError(f"FRED returned HTTP {status} with a credential-bearing response.")
    with open_store(storage / "passport.duckdb") as db:
        fetch_id = record_fetch(
            db,
            storage / "raw",
            body=body,
            source_id="fred",
            url=public_url,
            requested_at=started,
            response_received_at=received,
            http_status=status,
            response_headers={},
            client_label="Passport research",
        )
    if status != 200:
        raise ValueError(
            f"FRED returned HTTP {status} for {series}. Check the key, series ID and vintage date. "
            f"Receipt {fetch_id}."
        )
    data = json.loads(body)
    return dict(
        series_id=series,
        as_of=vintage.isoformat(),
        retrieved_at=received.isoformat(),
        fetch_id=fetch_id,
        source_url=public_url,
        total_available=data["count"],
        observations=[
            {**row, "value": None if row["value"] == "." else row["value"]}
            for row in data["observations"]
        ],
    )
