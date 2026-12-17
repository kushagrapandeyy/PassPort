"""Investigate a revenue discrepancy against the referenced SEC XBRL filing."""

import gzip
import hashlib
import io
import json
import re
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from importlib.resources import files
from pathlib import Path
from typing import Any, cast
from xml.etree import ElementTree as ET

from passport import watch
from passport.config import load_config
from passport.connectors import edgar
from passport.connectors.http import json_reader
from passport.project import Project
from passport.store.duck import open_store

X = "{http://www.xbrl.org/2003/instance}"
D = "{http://xbrl.org/2006/xbrldi}"
DISPOSAL = "DisposalGroupIncludingDiscontinuedOperationRevenue"


def inspect_facts(
    body: bytes, cik: str, old: dict[str, Any], new: dict[str, Any]
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Require a consolidated reference and one discontinued-operations fact for the delta."""
    namespaces: dict[str, str] = {}
    parser = ET.iterparse(io.BytesIO(body), events=("start-ns", "end"))
    root: ET.Element | None = None
    for _, item in cast(Iterator[tuple[str, tuple[str, str] | ET.Element]], parser):
        if isinstance(item, tuple):
            prefix, uri = item
            if prefix in namespaces and uri != namespaces[prefix]:
                return None, None
            namespaces[prefix] = uri
        else:
            root = item
    if root is None:
        return None, None
    units = set()
    for unit in root.findall(X + "unit"):
        measures = list(unit)
        if len(measures) == 1 and measures[0].tag == X + "measure":
            prefix, _, name = (measures[0].text or "").partition(":")
            if name == "USD" and namespaces.get(prefix) == "http://www.xbrl.org/2003/iso4217":
                units.add(unit.get("id"))
    contexts = {}
    for period in root.findall(X + "context"):
        if (
            period.findtext(f"{X}entity/{X}identifier", "").lstrip("0") == cik
            and period.findtext(f"{X}period/{X}startDate") == old["period_start"]
            and period.findtext(f"{X}period/{X}endDate") == old["period_end"]
        ):
            contexts[period.get("id")] = period
    previous, current = Decimal(str(old["value"])), Decimal(str(new["value"]))
    delta = previous - current
    reference_tag = new["source_url"].rsplit("/", 1)[-1].removesuffix(".json")
    consolidated = None
    candidates: dict[tuple[str, ...], dict[str, Any]] = {}
    for fact in root:
        context = contexts.get(fact.get("contextRef"))
        if context is None or fact.get("unitRef") not in units:
            continue
        tag = re.fullmatch(r"\{https?://fasb.org/us-gaap/\d{4}\}(\w+)", fact.tag)
        if not tag or tag[1] not in {reference_tag, DISPOSAL}:
            continue
        try:
            value = Decimal(fact.text or "")
        except InvalidOperation:
            continue
        if tag[1] != DISPOSAL:
            if (
                value == current
                and context.find(f"{X}entity/{X}segment") is None
                and context.find(X + "scenario") is None
            ):
                consolidated = dict(
                    tag=tag[1],
                    fact_id=fact.get("id"),
                    context_id=fact.get("contextRef"),
                    value=str(value),
                    unit="USD",
                )
            continue
        members = sorted((m.text or "") for m in context.iter(D + "explicitMember"))
        discontinued = any(
            m.partition(":")[2].startswith("DiscontinuedOperations")
            and re.fullmatch(
                r"https?://fasb.org/us-gaap/\d{4}", namespaces.get(m.partition(":")[0], "")
            )
            for m in members
        )
        if reference_tag in edgar.TAGS["revenue"] and delta > 0 and value == delta and discontinued:
            candidates[tuple(members)] = dict(
                tag=tag[1],
                value=str(value),
                unit="USD",
                period_start=old["period_start"],
                period_end=old["period_end"],
                members=members,
                context_id=fact.get("contextRef"),
                fact_id=fact.get("id"),
            )
    return consolidated, (
        next(iter(candidates.values())) if consolidated and len(candidates) == 1 else None
    )


def archive_document(account: Path, base: str) -> tuple[bytes, dict[str, Any]] | None:
    samples = Path(str(files("passport").joinpath("legacy_incident")))
    if not samples.is_dir():
        samples = Path(__file__).resolve().parents[2] / "examples/etsy"
    sample = json.loads((samples / "filing.json").read_text())
    if sample["url"].startswith(base):
        body = gzip.decompress((samples / "filing.xml.gz").read_bytes())
        if hashlib.sha256(body).hexdigest() != sample["sha256"]:
            raise ValueError("Recorded filing checksum mismatch")
        return body, dict(**sample, mode="packaged SEC capture")
    Project.init(account)
    config = load_config(account)
    label = config.require_client_label()
    storage = config.storage_dir(account)
    with open_store(storage / "passport.duckdb") as db:
        index = edgar.reader(db, storage / "raw", label)(base + "index.json")
        if index.status == 404:
            return None
        names = [
            i["name"]
            for i in index.payload["directory"]["item"]
            if re.fullmatch(r"[A-Za-z0-9_.-]+_htm\.xml", i["name"])
        ]
        if len(names) != 1:
            return None
        url = base + names[0]
        response = json_reader(db, storage / "raw", label, "sec-edgar", 0.25, decode_json=False)(
            url
        )
        if response.status == 404:
            return None
        received = db.execute(
            "SELECT response_received_at FROM fetch_event WHERE fetch_id=?", [response.fetch_id]
        ).fetchone()
        assert received is not None
        return response.payload, dict(
            url=url,
            retrieved_at=received[0].isoformat(),
            fetch_id=response.fetch_id,
            index_fetch_id=index.fetch_id,
            sha256=hashlib.sha256(response.payload).hexdigest(),
            mode="live SEC retrieval",
        )


def investigate(account: Path, db: sqlite3.Connection, ident: int) -> dict[str, Any]:
    case = watch.details(db, ident)
    issue = case["evidence"]["exception"]
    old, new = issue["input"], issue["reference"]
    report: dict[str, Any] = dict(
        status="unresolved",
        run_at=datetime.now(UTC).isoformat(),
        summary={
            "UNIT_MISMATCH": "Confirm unit and scale before comparing the two amounts.",
            "UNIT_CHANGED": "Check the filing units and the mapping used in each delivery.",
            "REVIEW_DERIVED": "Review both parent filing vintages for consistent accounting scope.",
            "MISSING_REFERENCE": "Check issuer coverage, fiscal dates and reference cutoff.",
            "REMOVED": "Review prior coverage before treating this value as absent.",
        }.get(issue["reason"], "A directly reported USD amount and filing accession are required."),
    )
    if (
        case["concept"] in edgar.TAGS
        and new
        and issue["reason"] in {"VALUE_CHANGED", "VALUE_MISMATCH"}
        and not new.get("derived")
        and not old.get("derived")
        and old["unit"] == new["unit"] == "USD"
    ):
        acc = str(new.get("vintage_id", ""))
        cik = re.fullmatch(
            r"https://data\.sec\.gov/api/xbrl/companyconcept/CIK(\d{10})/us-gaap/\w+\.json",
            str(new.get("source_url", "")),
        )
        if cik and re.fullmatch(r"\d{10}-\d{2}-\d{6}", acc):
            issuer = str(int(cik[1]))
            base = f"https://www.sec.gov/Archives/edgar/data/{issuer}/{acc.replace('-', '')}/"
            document = archive_document(account, base)
            report.update(
                accession=acc,
                summary="No unique extracted XBRL document was available for this filing.",
            )
            if document:
                body, receipt = document
                report["receipt"] = receipt
                corroboration, match = inspect_facts(body, issuer, old, new)
                report["reference_fact"] = corroboration
                report["summary"] = (
                    "Reference amount corroborated. The cause of the difference is unresolved."
                    if corroboration
                    else "The filing did not corroborate the selected reference amount."
                )
                if match:
                    report.update(
                        status="candidate",
                        fact=match,
                        summary=(
                            "Discontinued-operations revenue in the filing equals the decrease. "
                            "Review the disclosure and accounting basis before changing history."
                        ),
                    )
    with db:
        db.execute(
            "INSERT INTO investigation(incident_id,report) VALUES (?,?)",
            (ident, json.dumps(report)),
        )
    return report
