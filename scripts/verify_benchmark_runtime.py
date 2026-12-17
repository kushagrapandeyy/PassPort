"""Offline fixture import and verifier execution. This module receives no gold records."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import socket
from contextlib import contextmanager
from datetime import date, datetime
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

from verify_benchmark_corpus import source_bytes

from passport import Project
from passport.store.duck import open_store
from passport.store.raw import record_fetch
from passport.verify import verify_bytes
from passport.verify_inventory import freeze


def snapshot(root):
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


@contextmanager
def offline():
    def unavailable(*args, **kwargs):
        raise RuntimeError("network access during offline benchmark")

    with (
        patch.object(socket.socket, "connect", unavailable),
        patch.object(socket.socket, "connect_ex", unavailable),
        patch.object(socket, "getaddrinfo", unavailable),
    ):
        yield


def materialize(project, corpus_root, inputs, sources, inventories):
    Project.init(project)
    (project / "passports/edgar.yaml").write_bytes(
        (corpus_root / "fixture-edgar.yaml").read_bytes()
    )
    ids = {}
    with open_store(project / ".passport/passport.duckdb") as db:
        for s in sources.values():
            if s["http_status"] != 200:
                continue
            at = datetime.fromisoformat(s["captured_at"])
            generated = record_fetch(
                db,
                project / ".passport/raw",
                body=source_bytes(corpus_root, s),
                url=s["url"],
                source_id="sec-edgar",
                requested_at=at,
                response_received_at=at,
                http_status=s["http_status"],
                response_headers={"content-type": s["content_type"] or ""},
                client_label="Offline import of pinned public benchmark response",
            )
            # Distinct historical retrievals retain their own IDs. Give this imported event
            # the same identity on each fresh fixture build, before any FK refers to it.
            stable = str(
                uuid5(
                    NAMESPACE_URL,
                    json.dumps([s["url"], s["sha256"], s["captured_at"], s["source_id"]]),
                )
            )
            db.execute("UPDATE fetch_event SET fetch_id=? WHERE fetch_id=?", [stable, generated])
        issuers = {}
        for r in inputs.values():
            ticker = r["series_id"].split(":")[1]
            inv_id = r["inventory_id"]
            if ticker in issuers and inv_id != issuers[ticker]:
                raise ValueError("materialize distinct archives for overlapping issuer windows")
            issuers[ticker] = inv_id
        for ticker, inv_id in issuers.items():
            inv = inventories[inv_id]
            ids[inv_id] = freeze(
                db,
                ticker,
                inv["cik"],
                date.fromisoformat(inv["window_start"]),
                date.fromisoformat(inv["window_end"]),
            )
    return ids


def csv_body(row):
    text = io.StringIO(newline="")
    writer = csv.writer(text)
    writer.writerow(("series_id", "period_start", "period_end", "value", "unit", "rounded_to"))
    writer.writerow(
        (
            row["series_id"],
            row["fiscal_key"]["period_start"],
            row["fiscal_key"]["period_end"],
            row["submitted_value"],
            row["submitted_unit"],
            row["rounded_to"],
        )
    )
    return text.getvalue().encode()


def execute(inputs, project, inventory_ids):
    results = []
    errors = []
    for ident, row in sorted(inputs.items()):
        body = csv_body(row)
        report = verify_bytes(body, project=project, as_of=row["cutoff"])
        if report["run_status"] != "OK" or len(report["rows"]) != 1:
            errors.append(
                {
                    "input_id": ident,
                    "code": "infrastructure_error",
                    "run_status": report["run_status"],
                    "findings": report["findings"],
                }
            )
            continue
        actual = report["rows"][0]
        if (
            report["input_sha256"] != hashlib.sha256(body).hexdigest()
            or datetime.fromisoformat(report["cutoff"]["utc_boundary"])
            != datetime.fromisoformat(row["effective_cutoff"])
            or report["cutoff"]["comparator"] != row["comparator"]
            or actual.get("inventory_id") != inventory_ids[row["inventory_id"]]
        ):
            errors.append(
                {
                    "input_id": ident,
                    "code": "infrastructure_error",
                    "reason": "report/call identity mismatch",
                }
            )
        results.append((ident, actual))
    return results, errors
