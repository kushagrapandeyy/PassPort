"""Retrieve JSON from public sources and preserve each HTTP response before parsing."""

import gzip
import json
import ssl
import time
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import certifi
import duckdb

from passport.store.raw import record_fetch


@dataclass
class Response:
    status: int
    fetch_id: str
    payload: Any


def json_reader(
    db: duckdb.DuckDBPyConnection,
    raw: Path,
    label: str,
    source_id: str,
    delay: float,
    *,
    decode_json: bool = True,
    request_json: bytes | None = None,
) -> Callable[[str], Response]:

    def read(url: str) -> Response:
        time.sleep(delay)
        headers = {"User-Agent": label, "Accept-Encoding": "gzip, deflate"}
        if request_json is not None:
            headers["Content-Type"] = "application/json"
        request = Request(url, headers=headers, data=request_json)
        start = datetime.now(UTC)
        try:
            context = ssl.create_default_context()
            context.load_verify_locations(certifi.where())
            stream = urlopen(request, timeout=30, context=context)
        except HTTPError as exc:
            stream = exc
        with stream:
            body = stream.read()
            event = record_fetch(
                db,
                raw,
                body=body,
                source_id=source_id,
                url=url,
                requested_at=start,
                response_received_at=datetime.now(UTC),
                http_status=stream.status,
                response_headers=dict(stream.headers.items()),
                client_label=label,
            )
            if stream.status == 404:
                return Response(404, event, None)
            if stream.status != 200:
                raise ValueError(
                    f"{source_id} returned HTTP {stream.status} for {url} (fetch {event})"
                )
            encoding = stream.headers.get("Content-Encoding", "").lower()
            if encoding == "gzip":
                body = gzip.decompress(body)
            elif encoding == "deflate":
                body = zlib.decompress(body)
            return Response(200, event, json.loads(body) if decode_json else body)

    return read
