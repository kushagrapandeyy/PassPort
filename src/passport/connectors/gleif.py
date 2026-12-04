"""Current GLEIF legal entity candidates for a desk investigation."""

import json
import re
import sqlite3
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from passport import watch
from passport.config import load_config
from passport.connectors.http import json_reader
from passport.project import Project
from passport.store.duck import open_store

RECORDS = "https://api.gleif.org/api/v1/lei-records"


def lookup(account: Path, db: sqlite3.Connection, ident: int, name: str) -> dict[str, Any]:
    watch.details(db, ident)
    name = name.strip()
    if not 2 <= len(name) <= 200:
        raise ValueError("Enter a legal name between 2 and 200 characters.")
    url = RECORDS + "?" + urlencode({"filter[entity.legalName]": name, "page[size]": 5})
    Project.init(account)
    storage = load_config(account).storage_dir(account)
    with open_store(storage / "passport.duckdb") as receipts:
        response = json_reader(receipts, storage / "raw", "Passport research", "gleif", 0)(url)
        payload = response.payload
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise ValueError("Unexpected GLEIF response.")
        matches = []
        for record in payload["data"]:
            lei = record["id"]
            if not isinstance(lei, str) or not re.fullmatch("[A-Z0-9]{20}", lei):
                raise ValueError("Invalid GLEIF record identifier.")
            entity = record["attributes"]["entity"]
            parents = {}
            for level in ("direct-parent", "ultimate-parent"):
                links = record.get("relationships", {}).get(level, {}).get("links", {})
                parents[level] = {
                    k: v
                    for k, v in links.items()
                    if isinstance(v, str) and v.startswith(f"{RECORDS}/{lei}/")
                }
            matches.append(
                dict(
                    lei=lei,
                    name=entity["legalName"]["name"],
                    jurisdiction=entity["jurisdiction"],
                    status=entity["status"],
                    registration=record["attributes"]["registration"]["status"],
                    parents=parents,
                )
            )
        receipt = receipts.execute(
            "SELECT response_received_at,blob_hash FROM fetch_event WHERE fetch_id=?",
            [response.fetch_id],
        ).fetchone()
        assert receipt is not None
    result = dict(
        query=name,
        candidates=matches,
        total=payload["meta"]["pagination"]["total"],
        retrieved_at=receipt[0].isoformat(),
        sha256=receipt[1],
        fetch_id=response.fetch_id,
        source=url,
    )
    with db:
        db.execute(
            "INSERT INTO entity_lookup(incident_id,record) VALUES (?,?)",
            (ident, json.dumps(result)),
        )
    return result
