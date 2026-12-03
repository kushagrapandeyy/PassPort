"""Retrieve SEC evidence before parsing and join duration facts by accession."""

import gzip
import json
import re
import ssl
import time
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import certifi
import duckdb
from holidays.countries.united_states import UnitedStates

from passport.store.raw import record_fetch

BASE = "https://data.sec.gov"
TICKERS = "https://www.sec.gov/files/company_tickers.json"
TAGS = {
    "revenue": [
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
    ],
    "operating_income": ["OperatingIncomeLoss"],
}
ET = ZoneInfo("America/New_York")
FEDERAL = UnitedStates()  # type: ignore[no-untyped-call]


@dataclass
class Response:
    status: int
    fetch_id: str
    payload: Any


def reader(db: duckdb.DuckDBPyConnection, raw: Path, label: str) -> Callable[[str], Response]:
    if not re.search(r"[^\s(),@]+@[^\s(),@]+\.[^\s(),@]+", label):
        raise ValueError("SEC client_label requires a name and contact email.")

    def read(url: str) -> Response:
        time.sleep(0.25)
        request = Request(url, headers={"User-Agent": label, "Accept-Encoding": "gzip, deflate"})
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
                source_id="sec-edgar",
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
                raise ValueError(f"SEC returned HTTP {stream.status} for {url} (fetch {event})")
            encoding = stream.headers.get("Content-Encoding", "").lower()
            if encoding == "gzip":
                body = gzip.decompress(body)
            elif encoding == "deflate":
                body = zlib.decompress(body)
            return Response(200, event, json.loads(body))

    return read


@dataclass(frozen=True)
class Fact:
    start: date
    end: date
    accession: str
    value: float
    kind: str
    observed: datetime | None
    usable: datetime
    assumed: bool
    fetch_id: str


def usable_time(filed: date, accepted: datetime | None) -> datetime:
    day = accepted.astimezone(ET).date() if accepted else filed
    remaining = 1 if accepted else 2
    while remaining:
        day += timedelta(days=1)
        if day.weekday() < 5 and day not in FEDERAL:
            remaining -= 1
    return datetime.combine(day, datetime.min.time(), ET)


def collect(
    read: Callable[[str], Response], ticker: str, concept: str, cik: int | None = None
) -> list[Fact]:
    if concept not in TAGS:
        raise ValueError(f"Choose a concept from {', '.join(TAGS)}")
    if cik is None:
        entries = read(TICKERS).payload
        cik = next((int(r["cik_str"]) for r in entries.values() if r["ticker"] == ticker), None)
        if cik is None:
            raise ValueError(f"Unknown SEC ticker {ticker}")
    prefix = f"CIK{cik:010d}"
    company = read(f"{BASE}/submissions/{prefix}.json").payload
    if not company or ticker not in company["tickers"]:
        raise ValueError(f"Ticker {ticker} does not match {prefix}")
    filings = company["filings"]
    accepted: dict[str, datetime] = {}

    def index(rows: dict[str, Any]) -> None:
        for acc, stamp in zip(rows["accessionNumber"], rows["acceptanceDateTime"], strict=True):
            if stamp:
                instant = datetime.fromisoformat(stamp)
                if instant.utcoffset() is None:
                    raise ValueError(f"Ambiguous SEC acceptance time for {acc}")
                accepted[acc] = instant

    index(filings["recent"])
    for archive in filings["files"]:
        name = archive["name"]
        if not re.fullmatch(r"CIK\d{10}-submissions-\d+\.json", name):
            raise ValueError("Unexpected SEC submissions archive name")
        index(read(f"{BASE}/submissions/{name}").payload)
    facts: dict[tuple[date, date, str], Fact] = {}
    for tag in TAGS[concept]:
        response = read(f"{BASE}/api/xbrl/companyconcept/{prefix}/us-gaap/{tag}.json")
        if response.status == 404:
            continue
        for row in response.payload["units"].get("USD", []):
            if row["form"] not in {"10-Q", "10-K", "10-Q/A", "10-K/A"} or "start" not in row:
                continue
            start, end = (date.fromisoformat(row[field]) for field in ("start", "end"))
            length = (end - start).days + 1
            if 77 <= length <= 105:
                kind = "quarterly"
            elif 250 <= length <= 290:
                kind = "nine_months"
            elif 350 <= length <= 378:
                kind = "annual"
            else:
                continue
            acc = row["accn"]
            observed = accepted.get(acc)
            usable = usable_time(date.fromisoformat(row["filed"]), observed)
            facts.setdefault(
                (start, end, acc),
                Fact(
                    start,
                    end,
                    acc,
                    row["val"],
                    kind,
                    observed,
                    usable,
                    observed is None,
                    response.fetch_id,
                ),
            )
    if not facts:
        raise ValueError(f"No supported USD duration facts for {ticker} {concept}")
    return list(facts.values())


def derive(facts: list[Fact]) -> list[tuple[Fact, Fact, Fact]]:
    latest: dict[tuple[date, str], Fact] = {}
    result = []
    for fact in sorted(facts, key=lambda f: (f.usable, f.observed or f.usable, f.accession)):
        if fact.kind == "quarterly":
            continue
        latest[fact.start, fact.kind] = fact
        annual = latest.get((fact.start, "annual"))
        ytd = latest.get((fact.start, "nine_months"))
        if annual and ytd and 77 <= (annual.end - ytd.end).days <= 105:
            quarter = Fact(
                ytd.end + timedelta(days=1),
                annual.end,
                f"q4:{annual.accession}:{ytd.accession}",
                annual.value - ytd.value,
                "quarterly",
                None,
                max(annual.usable, ytd.usable),
                annual.assumed or ytd.assumed,
                fact.fetch_id,
            )
            result.append((quarter, annual, ytd))
    return result


def persist(db: duckdb.DuckDBPyConnection, series: str, draft: str, facts: list[Fact]) -> int:
    """Store parsed rows and their lineage together after a successful collection."""

    def series_id(f: Fact) -> str:
        return series if f.kind == "quarterly" else f"{series}:{f.kind}"

    def key(f: Fact) -> list[Any]:
        return [series_id(f), f.start, f.end, f.accession]

    derived = derive(facts)
    db.execute("BEGIN")
    try:
        db.execute(
            "INSERT INTO passport VALUES (?, ?, 'draft', NULL, NULL, NULL, NULL) "
            "ON CONFLICT DO NOTHING",
            ["sec-edgar", draft],
        )
        for kind in {f.kind for f in facts} | {"quarterly"}:
            ident = series if kind == "quarterly" else f"{series}:{kind}"
            db.execute(
                "INSERT INTO series VALUES (?, 'flow', ?, 'sec-edgar') ON CONFLICT DO NOTHING",
                [ident, kind],
            )
        for f in facts + [q for q, _, _ in derived]:
            db.execute(
                "INSERT INTO observation VALUES (?, ?, ?, ?, 'USD', ?, ?, ?, "
                "'sec_conservative_v1', ?, ?, ?) ON CONFLICT DO NOTHING",
                [
                    series_id(f),
                    f.start,
                    f.end,
                    f.value,
                    f.accession,
                    f.observed,
                    f.usable,
                    "assumed" if f.assumed else "rule_based",
                    f.accession.startswith("q4:"),
                    f.fetch_id,
                ],
            )
        for q, annual, ytd in derived:
            for parent, role in [(annual, "annual"), (ytd, "ytd_9m")]:
                db.execute(
                    "INSERT INTO derivation_input VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT DO NOTHING",
                    key(q) + key(parent) + [role],
                )
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise
    return len(derived)
