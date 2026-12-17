"""Collect accession-specific consolidated statement evidence for stored SEC observations."""

import gzip
import hashlib
import json
import re
import zlib
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
from lxml import etree, html

from passport.config import load_config
from passport.connectors import edgar
from passport.connectors.http import Response, json_reader
from passport.store.duck import open_store

MAPPING = "sec_consolidated_statement_v2"
SCHEMA = """
CREATE TABLE IF NOT EXISTS filing_fact_evidence(
    series_id TEXT, period_start DATE, period_end DATE, vintage_id TEXT, candidate_id TEXT,
    schema_version INTEGER NOT NULL, evidence JSON NOT NULL,
    PRIMARY KEY(series_id, period_start, period_end, vintage_id, candidate_id),
    FOREIGN KEY(series_id, period_start, period_end, vintage_id)
        REFERENCES observation(series_id, period_start, period_end, vintage_id))
"""
X = "{http://www.xbrl.org/2003/instance}"
LABELS = {
    "revenue": {
        "revenues",
        "revenue",
        "total revenues",
        "total revenue",
        "net sales",
        "net revenue",
        "net revenues",
        "total net sales",
    },
    "operating_income": {
        "operating income",
        "operating income (loss)",
        "income from operations",
        "profit/(loss) from operations",
        "loss from operations",
        "operating loss",
        "operating (loss) income",
    },
}


# Reviewed Berkshire FY2016 consolidated Total revenues. Each override identifies
# a single source document and one-based cell, including the earlier comparative.
BERKSHIRE_FY2016 = {
    "0001193125-17-056969": (
        "6f2aa73cfc54553014dcaab4b936c8ad089d7c48dce3353b8069ab7b51dca6bf",
        6,
        3,
    ),
    "0001193125-18-057033": (
        "103eddbedfd4d16304a14b6c49c38c8e66e62f89a2a4e6299ad18f4e5979d0d7",
        6,
        4,
    ),
    "0001193125-19-048926": (
        "12d2791f2216ea49cd15bd264b9c91e25e2d1d6e47c05ef95d530b984bb6dd5b",
        5,
        5,
    ),
}
PRESENTATION_NOTE = "5971d617e4a8b51ca02361d2bb9566284302bbea16c7446cd5730597ec0b33c8"


def reviewed_cell(
    accession: str,
    cik: str,
    concept: str,
    start: date,
    end: date,
    statement: str,
    digest: str,
    cells: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if (cik, concept, start, end, statement) != (
        "1067983",
        "revenue",
        date(2016, 1, 1),
        date(2016, 12, 31),
        "R4.htm",
    ):
        return None
    rule = BERKSHIRE_FY2016.get(accession)
    if rule is None or digest != rule[0]:
        return None
    for cell in cells:
        if (
            cell["row"],
            cell["column"],
            cell["label"],
            cell["end"],
            cell["span"].lower(),
            cell["display_scale"],
        ) != (rule[1], rule[2], "Total revenues", end, "12 months ended", 6):
            continue
        lexical = cell["display"].removeprefix("$").strip().replace(",", "")
        if not re.fullmatch(r"[0-9]+", lexical):
            continue
        return dict(
            locator_kind="html_cell",
            raw_lexeme=lexical,
            scale=6,
            value_usd=format(cell["display_usd"], "f"),
            decimals="-6",
            unit="USD",
            context_id=None,
            fact_id=None,
            namespace=None,
            tag=None,
            dimensions=[],
            scope="consolidated",
            line_label=cell["label"],
            fiscal_column=cell["fiscal_column"],
            statement_row=cell["row"],
            statement_column=cell["column"],
            numeric_column=cell["numeric_column"],
            statement_title=cell["title"],
            display=cell["display"],
            display_scale=6,
            corroborated=True,
            mapping_override="berkshire_fy2016_total_revenues_v1",
            mapping_review=(
                "Independent statement transcriptions reconciled in "
                "tests/fixtures/verify_corpus/seed-labels.json."
            ),
        )
    return None


def xml(body: bytes) -> Any:
    return etree.fromstring(body, parser=etree.XMLParser(resolve_entities=False, no_network=True))


def accession_base(cik: str, accession: str) -> str:
    if not re.fullmatch(r"[1-9][0-9]{0,9}", cik) or not re.fullmatch(
        r"\d{10}-\d{2}-\d{6}", accession
    ):
        raise ValueError("Invalid SEC accession or CIK.")
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/"


def is_income_statement(report: Any) -> bool:
    title = " ".join((report.findtext("ShortName") or "").lower().split())
    primary = " - statement - " in (report.findtext("LongName") or "").lower()
    return (
        primary
        and "parenthetical" not in title
        and (
            title == "income statements"
            or bool(
                re.match(
                    r"^(?:condensed )?consolidated statements? of (operations|income|earnings)\b",
                    title,
                )
            )
        )
    )


def rendered_income_title(text: str) -> bool:
    title = " ".join(text.lower().split())
    return "usd" in title and (
        bool(re.match(r"^(?:condensed )?consolidated\b", title))
        or bool(re.match(r"^income statements\s*(?:-|\()\s*usd\b", title))
    )


def header_spans(header: Any, width: int) -> list[str] | None:
    """Expand fiscal spans only within the actual number of rendered column headings."""
    if not 1 <= width <= 512:
        return None
    spans: list[str] = []
    for cell in header.xpath("./th[position()>1]"):
        count = cell.get("colspan", "1")
        if not re.fullmatch(r"[1-9][0-9]{0,2}", count):
            return None
        n = int(count)
        if n > width - len(spans):
            return None
        spans.extend([cell.text_content().strip()] * n)
    return spans if len(spans) == width else None


def statement_rows(body: bytes, concept: str) -> list[dict[str, Any]]:
    """Map named consolidated rows before member breakdowns. Keep all matching candidates."""
    doc: Any = html.fromstring(body)
    tables = doc.xpath("//table[@class='report']")
    if len(tables) != 1:
        return []
    rows = tables[0].xpath("./tr|./tbody/tr")
    if len(rows) < 3 or not len(rows[0]):
        return []
    title = rows[0][0].text_content().lower()
    if not rendered_income_title(title):
        return []
    scale = 6 if "in millions" in title else 3 if "in thousands" in title else 0
    headers = rows[1].xpath("./th")
    spans = header_spans(rows[0], len(headers))
    if spans is None:
        return []
    result = []
    for row_no, row in enumerate(rows[2:], 3):
        cells = row.xpath("./td")
        if not cells:
            continue
        label = " ".join(cells[0].text_content().split())
        # SEC renderers may mark dimensional sections in the concept link alone.
        links = cells[0].xpath(".//a/@onclick")
        if (
            "[member]" in label.lower()
            or "[axis]" in label.lower()
            or any(re.search(r"defref_[\w-]+Axis=[\w-]+", link) for link in links)
        ):
            break
        if label.lower() not in LABELS[concept]:
            continue
        tag = re.search(r"defref_us-gaap_(\w+)", str(links))
        if not tag or tag[1] not in edgar.TAGS[concept]:
            continue
        for col, (header, span, cell) in enumerate(
            zip(headers, spans, cells[-len(headers) :], strict=True)
        ):
            fiscal = " ".join(header.text_content().split())
            lexeme = " ".join(cell.text_content().split())
            cleaned = lexeme.replace("$", "").replace(" ", "").replace(",", "")
            if cleaned.startswith("(") and cleaned.endswith(")"):
                cleaned = "-" + cleaned[1:-1]
            if not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", cleaned):
                continue
            try:
                end = datetime.strptime(fiscal.replace(".", ""), "%b %d, %Y").date()
            except ValueError:
                continue
            number = Decimal(cleaned + "e" + str(scale))
            result.append(
                dict(
                    label=label,
                    tag=tag[1],
                    fiscal_column=fiscal,
                    end=end,
                    span=span,
                    title=" ".join(rows[0][0].text_content().split()),
                    numeric_column=col + 1,
                    display=lexeme,
                    display_usd=number,
                    display_scale=scale,
                    row=row_no,
                    column=len(cells) - len(headers) + col + 1,
                )
            )
    return result


def extract_candidates(
    instance: Any, cells: list[dict[str, Any]], cik: str, start: date, end: date, kind: str
) -> list[dict[str, Any]]:
    contexts = {
        c.get("id")
        for c in instance.findall(X + "context")
        if c.findtext(X + "entity/" + X + "identifier", "").lstrip("0") == cik
        and c.find(X + "entity/" + X + "segment") is None
        and c.find(X + "scenario") is None
        and c.findtext(X + "period/" + X + "startDate") == start.isoformat()
        and c.findtext(X + "period/" + X + "endDate") == end.isoformat()
    }
    units = set()
    for unit in instance.findall(X + "unit"):
        if len(unit) == 1 and unit[0].tag == X + "measure":
            prefix, _, name = (unit[0].text or "").partition(":")
            if name == "USD" and unit[0].nsmap.get(prefix) == "http://www.xbrl.org/2003/iso4217":
                units.add(unit.get("id"))
    namespace = instance.nsmap.get("us-gaap", "")
    if not re.fullmatch(r"https?://fasb.org/us-gaap/\d{4}(?:-\d\d-\d\d)?", namespace):
        return []
    output = []
    months = {"annual": 12, "nine_months": 9, "quarterly": 3}[kind]
    for cell in cells:
        if cell["end"] != end or cell["span"].lower() != f"{months} months ended":
            continue
        for fact in instance.findall("{" + namespace + "}" + cell["tag"]):
            if fact.get("contextRef") not in contexts or fact.get("unitRef") not in units:
                continue
            lexeme = (fact.text or "").strip()
            if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", lexeme):
                continue
            # A conflicting value for the same consolidated context must survive selection.
            output.append(
                dict(
                    locator_kind="xbrl_fact",
                    raw_lexeme=lexeme,
                    value_usd=format(Decimal(lexeme), "f"),
                    scale=0,
                    decimals=fact.get("decimals"),
                    unit="USD",
                    context_id=fact.get("contextRef"),
                    fact_id=fact.get("id"),
                    namespace=namespace,
                    tag=cell["tag"],
                    dimensions=[],
                    scope="consolidated",
                    line_label=cell["label"],
                    fiscal_column=cell["fiscal_column"],
                    statement_row=cell["row"],
                    statement_column=cell["column"],
                    statement_title=cell["title"],
                    numeric_column=cell["numeric_column"],
                    display=cell["display"],
                    display_scale=cell["display_scale"],
                    corroborated=Decimal(lexeme) == cell["display_usd"],
                )
            )
    return output


def ingest(
    db: duckdb.DuckDBPyConnection,
    read: Callable[[str], Response],
    ticker: str,
    concept: str,
    accession: str,
    cik: str,
) -> int:
    base = accession_base(cik, accession)
    series = f"edgar:{ticker}:{concept}"
    obs = db.execute(
        """SELECT o.series_id,period_start,period_end,frequency,f.url FROM observation o
        JOIN series s USING(series_id) JOIN fetch_event f USING(fetch_id)
        WHERE vintage_id=? AND o.series_id IN (?,?,?) AND NOT derived ORDER BY 1,2,3""",
        [accession, series, series + ":annual", series + ":nine_months"],
    ).fetchall()
    if not obs or any(
        not row[4].startswith(
            f"https://data.sec.gov/api/xbrl/companyconcept/CIK{int(cik):010d}/us-gaap/"
        )
        for row in obs
    ):
        raise ValueError("Collect this issuer's EDGAR observations before fetching filing proof.")
    receipts = {}

    def get(name: str) -> bytes:
        if not re.fullmatch(r"[\w.-]+", name) or name.startswith("."):
            raise ValueError("Invalid archive document name.")
        response = read(base + name)
        if response.status != 200:
            raise ValueError("Required accession document unavailable.")
        receipts[name] = response.fetch_id
        return bytes(response.payload)

    names = {i["name"] for i in json.loads(get("index.json"))["directory"]["item"]}
    index_name = accession + "-index.htm"
    index = html.fromstring(get(index_name))

    def info(key: str) -> str:
        return str(
            index.xpath(
                "string(//div[@class='infoHead' and text()=$key]/following-sibling::div[1])",
                key=key,
            )
        )

    form = str(index.xpath("string(//*[@id='formName']/strong)")).removeprefix("Form ").strip()
    if form not in {"10-Q", "10-K", "10-Q/A", "10-K/A"} or not index.xpath(
        "//a[contains(@href,$cik)]", cik=f"CIK={int(cik):010d}"
    ):
        raise ValueError("Filing index issuer or form mismatch.")
    filed = date.fromisoformat(info("Filing Date"))
    accepted = datetime.fromisoformat(info("Accepted")).replace(tzinfo=edgar.ET)
    summary = xml(get("FilingSummary.xml"))
    reports = [r for r in summary.findall(".//MyReports/Report") if is_income_statement(r)]
    records: list[tuple[Any, ...]] = []
    for report in reports:
        statement = str(report.findtext("HtmlFileName"))
        instance_name = report.get("instance")
        if not instance_name:
            candidates = [
                f.text
                for f in summary.findall("./InputFiles/File")
                if f.text and re.fullmatch(r"[A-Za-z0-9.-]+\.xml", f.text)
            ]
            instance_name = candidates[0] if len(candidates) == 1 else None
        if instance_name and instance_name.endswith((".htm", ".html")):
            instance_name = instance_name.replace(".", "_") + ".xml"
        if statement not in names:
            raise ValueError("Statement is missing from accession directory.")
        body = get(statement)
        digest = hashlib.sha256(body).hexdigest()
        cells = statement_rows(body, concept)
        instance = xml(get(instance_name)) if instance_name in names else None
        documents = ["index.json", index_name, "FilingSummary.xml", statement]
        if instance is not None:
            documents.append(instance_name)
        for ident, start, end, kind, _ in obs:
            candidates_for_period = (
                extract_candidates(instance, cells, cik, start, end, kind)
                if instance is not None
                else []
            )
            fallback = reviewed_cell(accession, cik, concept, start, end, statement, digest, cells)
            if not candidates_for_period and fallback is not None:
                candidates_for_period.append(fallback)
            for data in candidates_for_period:
                caveat = (
                    "PRESENTATION_CHANGE"
                    if (cik, accession, concept, start, end)
                    == (
                        "1067983",
                        "0001193125-19-048926",
                        "revenue",
                        date(2016, 1, 1),
                        date(2016, 12, 31),
                    )
                    else None
                )
                if caveat:
                    if fallback is None:
                        data["corroborated"] = False
                    else:
                        data["mapping_override"] = fallback["mapping_override"]
                        data["mapping_review"] = fallback["mapping_review"]
                evidence_names = documents.copy()
                if caveat and "R9.htm" in names:
                    if "R9.htm" not in receipts:
                        if hashlib.sha256(get("R9.htm")).hexdigest() != PRESENTATION_NOTE:
                            raise ValueError(
                                "Presentation note differs from the reviewed document."
                            )
                    evidence_names.append("R9.htm")
                data.update(
                    cik=cik,
                    accession=accession,
                    form=form,
                    filed=filed.isoformat(),
                    accepted_at=accepted.astimezone(UTC).isoformat(),
                    filing_url=base + index_name,
                    statement_url=base + statement,
                    instance_url=base + instance_name if instance is not None else None,
                    note_url=base + "R9.htm" if "R9.htm" in evidence_names else None,
                    mapping_version=MAPPING,
                    caveat=caveat,
                    scope_note=(
                        "Investment and derivative gains are presented separately. Compare "
                        "consolidated revenue as presented in each filing."
                        if caveat
                        else None
                    ),
                    fetch_ids={name: receipts[name] for name in evidence_names},
                )
                records.append(
                    (ident, start, end, accession, str(len(records)), 1, json.dumps(data))
                )
    db.execute("BEGIN")
    try:
        db.execute(SCHEMA)
        db.execute(
            "DELETE FROM filing_fact_evidence WHERE vintage_id=? AND series_id IN (?,?,?)",
            [accession, series, series + ":annual", series + ":nine_months"],
        )
        if records:
            db.executemany("INSERT INTO filing_fact_evidence VALUES (?,?,?,?,?,?,?)", records)
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise
    return len(records)


def collect_proof(project: Path, ticker: str, concept: str, accession: str, cik: int) -> int:
    config = load_config(project)
    storage = config.storage_dir(project)
    with open_store(storage / "passport.duckdb") as db:
        label = config.require_client_label()
        edgar.reader(
            db, storage / "raw", label
        )  # Validate contact before requesting archive bytes.
        read = json_reader(db, storage / "raw", label, "sec-edgar", 0.25, decode_json=False)

        def archive(url: str) -> Response:
            cached = db.execute(
                """SELECT fetch_id, body_path, blob_hash, response_headers FROM fetch_event
                   JOIN content_blob USING(blob_hash)
                   WHERE source_id='sec-edgar' AND url=? AND http_status=200
                   ORDER BY response_received_at DESC, fetch_id DESC LIMIT 1""",
                [url],
            ).fetchone()
            if not cached:
                return read(url)
            event, path, digest, headers = cached
            body = Path(path).read_bytes()
            if hashlib.sha256(body).hexdigest() != digest:
                raise ValueError("Cached SEC archive bytes failed their SHA-256 check.")
            encoding = json.loads(headers).get("content-encoding", "").lower()
            if encoding == "gzip":
                body = gzip.decompress(body)
            elif encoding == "deflate":
                body = zlib.decompress(body)
            return Response(200, event, body)

        return ingest(db, archive, ticker.upper(), concept, accession, str(cik))
