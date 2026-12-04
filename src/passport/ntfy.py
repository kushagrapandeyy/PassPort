"""Opt-in notification delivery for committed account events."""

import hashlib
import os
import re
import sqlite3
import ssl
from contextlib import closing
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from pathlib import Path
from urllib.parse import urlsplit

import certifi
from dotenv import dotenv_values


def settings(account: Path) -> tuple[str, str]:
    local = dotenv_values(account / ".env.local", interpolate=False)
    url = os.getenv("NTFY_TOPIC_URL") or local.get("NTFY_TOPIC_URL") or ""
    token = os.getenv("NTFY_TOKEN") or local.get("NTFY_TOKEN") or ""
    validate_url(url)
    return url, token


def validate_url(url: str) -> None:
    parsed = urlsplit(url)
    loopback = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if not (parsed.scheme == "https" or (parsed.scheme == "http" and loopback)) or (
        not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or not re.fullmatch(r"/[a-zA-Z0-9_-]{1,64}", parsed.path)
    ):
        raise ValueError("Set NTFY_TOPIC_URL to an HTTPS topic URL in the account's .env.local.")


def publish(url: str, token: str, message: str) -> None:
    endpoint = urlsplit(url)
    assert endpoint.hostname
    headers = {"Title": "Passport incident desk", "Content-Type": "text/plain; charset=utf-8"}
    if token:
        headers["Authorization"] = "Bearer " + token
    conn: HTTPConnection
    if endpoint.scheme == "https":
        conn = HTTPSConnection(
            endpoint.hostname,
            endpoint.port,
            timeout=8,
            context=ssl.create_default_context(cafile=certifi.where()),
        )
    else:
        conn = HTTPConnection(endpoint.hostname, endpoint.port, timeout=8)
    try:
        with closing(conn):
            conn.request("POST", endpoint.path, message.encode(), headers)
            status = conn.getresponse().status
    except (OSError, HTTPException, ValueError):
        raise ValueError("ntfy delivery failed. Check connectivity, topic URL and token.") from None
    if not 200 <= status < 300:
        raise ValueError(f"ntfy returned HTTP {status}. Check topic permissions and retry.")


def enable(account: Path, db: sqlite3.Connection) -> None:
    url, _ = settings(account)
    destination = hashlib.sha256(url.encode()).hexdigest()
    with db:
        db.execute("INSERT OR IGNORE INTO ntfy_config VALUES (1,?)", (destination,))
        if db.execute("SELECT destination FROM ntfy_config").fetchone()[0] != destination:
            raise ValueError("Disable delivery before enabling a different destination.")


def flush(account: Path, db: sqlite3.Connection) -> int:
    sent = 0
    while True:
        with db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT p.id,p.incident_id,p.kind,i.ticker,c.destination "
                "FROM ntfy_pending p JOIN incident i ON i.id=p.incident_id "
                "CROSS JOIN ntfy_config c ORDER BY p.id LIMIT 1"
            ).fetchone()
            if row is None:
                return sent
            url, token = settings(account)
            if hashlib.sha256(url.encode()).hexdigest() != row["destination"]:
                raise ValueError(
                    "Configured ntfy destination changed. Restore it to flush pending alerts."
                )
            publish(url, token, f"Incident #{row['incident_id']} · {row['ticker']} · {row['kind']}")
            db.execute("DELETE FROM ntfy_pending WHERE id=?", (row["id"],))
        sent += 1


def attempt(account: Path, db: sqlite3.Connection) -> str | None:
    try:
        flush(account, db)
    except (ValueError, OSError, sqlite3.Error) as exc:
        return str(exc)
    return None
