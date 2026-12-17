"""Check qualifying primary statement cells directly against a frozen accession."""

import json
import re
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from lxml import html

from passport.connectors.edgar import ET
from passport.filing_proof import (
    MAPPING,
    PRESENTATION_NOTE,
    accession_base,
    extract_candidates,
    is_income_statement,
    rendered_income_title,
    reviewed_cell,
    statement_rows,
    xml,
)
from passport.verify_input import decimal_text
from passport.verify_inventory import Filing, IntegrityError, Inventory
from passport.verify_selection import Candidate, ProofState


def primary_columns(body: bytes, end: date, annual: bool) -> bool | None:
    """True if a column could qualify, False if every column is explicitly out of scope."""
    doc: Any = html.fromstring(body)
    rows = doc.xpath("//table[@class='report']/tr|//table[@class='report']/tbody/tr")
    if len(rows) < 2 or not len(rows[0]) or not rendered_income_title(rows[0][0].text_content()):
        return None
    spans = [
        cell.text_content().strip().lower()
        for cell in rows[0].xpath("./th[position()>1]")
        for _ in range(int(cell.get("colspan", "1")))
    ]
    columns = rows[1].xpath("./th")
    if not columns or len(columns) != len(spans):
        return None
    unknown = False
    for span, header in zip(spans, columns, strict=True):
        text = " ".join(header.text_content().split()).replace(".", "")
        try:
            column_end = datetime.strptime(text, "%b %d, %Y").date()
        except ValueError:
            unknown = True
            continue
        if column_end != end:
            continue
        length = re.fullmatch(r"(\d+) (months?|weeks?) ended", span)
        if not length:
            unknown = True
            continue
        n = int(length[1])
        if length[2].startswith("month") and n == (12 if annual else 3):
            return True
        if length[2].startswith("week") and (n in (52, 53) if annual else 11 <= n <= 15):
            return True
    return None if unknown else False


class MissingArchive(Exception):
    pass


def inspect(
    inventory: Inventory, filing: Filing, concept: str, start: date, end: date, annual: bool
) -> Candidate:
    acc = filing.accession
    base = accession_base(inventory.cik, acc)
    receipts = {}

    def get(name: str) -> bytes:
        if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", name):
            raise IntegrityError("Invalid accession-local document name.")
        result = inventory.read(base + name)
        if result is None:
            raise MissingArchive
        body, receipt = result
        receipts[name] = receipt
        return body

    def candidate(
        state: ProofState, reason: str, reference: dict[str, Any] | None = None
    ) -> Candidate:
        return Candidate(acc, filing.usable, filing.accepted, state, reason, reference)

    if filing.accepted is None:
        return candidate(ProofState.UNRESOLVED, "MISSING_ACCEPTANCE")
    try:
        names = {entry["name"] for entry in json.loads(get("index.json"))["directory"]["item"]}
        index_name = acc + "-index.htm"
        index = html.fromstring(get(index_name))

        def info(key: str) -> str:
            return str(
                index.xpath(
                    "string(//div[@class='infoHead' and text()=$key]/following-sibling::div[1])",
                    key=key,
                )
            )

        if not info("Accepted"):
            return candidate(ProofState.UNRESOLVED, "MISSING_ACCEPTANCE")
        accepted = datetime.fromisoformat(info("Accepted")).replace(tzinfo=ET).astimezone(UTC)
        form = str(index.xpath("string(//*[@id='formName']/strong)")).removeprefix("Form ").strip()
        if (
            acc not in str(index.xpath("string(//title)"))
            or accepted != filing.accepted
            or form != filing.form
            or date.fromisoformat(info("Filing Date")) != filing.filed
            or not index.xpath("//a[contains(@href,$cik)]", cik=f"CIK={int(inventory.cik):010d}")
        ):
            raise IntegrityError("Filing index disagrees with the declared issuer, form or clock.")
        summary = xml(get("FilingSummary.xml"))
        reports = [r for r in summary.findall(".//MyReports/Report") if is_income_statement(r)]
        if not reports:
            return candidate(ProofState.UNRESOLVED, "UNMAPPED_PRIMARY_STATEMENT")
        cells_found = []
        uncertain = False
        for report in reports:
            statement = report.findtext("HtmlFileName")
            if not statement or statement not in names:
                raise MissingArchive
            body = get(statement)
            eligible = primary_columns(body, end, annual)
            if eligible is False:
                continue
            if eligible is None:
                uncertain = True
                continue
            instance_name = report.get("instance")
            if not instance_name:
                ns = [
                    f.text
                    for f in summary.findall("./InputFiles/File")
                    if f.text and re.fullmatch(r"[A-Za-z0-9.-]+\.xml", f.text)
                ]
                instance_name = ns[0] if len(ns) == 1 else None
            if instance_name and instance_name.endswith((".htm", ".html")):
                instance_name = instance_name.replace(".", "_") + ".xml"
            cells = statement_rows(body, concept)
            data = []
            if instance_name and instance_name in names:
                data = extract_candidates(
                    xml(get(instance_name)),
                    cells,
                    inventory.cik,
                    start,
                    end,
                    "annual" if annual else "quarterly",
                )
            fallback = reviewed_cell(
                acc,
                inventory.cik,
                concept,
                start,
                end,
                statement,
                receipts[statement]["sha256"],
                cells,
            )
            if fallback and not data:
                data = [fallback]
            if not data:
                uncertain = True
            for fact in data:
                if (
                    not fact["corroborated"]
                    or fact["decimals"] is None
                    or not re.fullmatch(r"INF|-?\d+", str(fact["decimals"]))
                ):
                    uncertain = True
                    continue
                caveat = None
                if (inventory.cik, acc, concept, start, end) == (
                    "1067983",
                    "0001193125-19-048926",
                    "revenue",
                    date(2016, 1, 1),
                    date(2016, 12, 31),
                ):
                    if not fallback:
                        uncertain = True
                        continue
                    get("R9.htm")
                    if receipts["R9.htm"]["sha256"] != PRESENTATION_NOTE:
                        raise IntegrityError(
                            "Berkshire presentation note digest disagrees with mapping."
                        )
                    caveat = "PRESENTATION_CHANGE"
                fact.update(
                    value_usd=decimal_text(Decimal(fact["value_usd"])),
                    cik=inventory.cik,
                    accession=acc,
                    form=form,
                    filed=filing.filed.isoformat(),
                    period_start=start.isoformat(),
                    period_end=end.isoformat(),
                    accepted_at=accepted.isoformat(),
                    usable_from=filing.usable.isoformat(),
                    basis="rule_based",
                    timing_policy="sec_conservative_v1",
                    filing_url=base + index_name,
                    statement_url=base + statement,
                    statement_title=fact["statement_title"],
                    table="table.report",
                    instance_url=base + instance_name if instance_name in receipts else None,
                    note_url=base + "R9.htm" if caveat else None,
                    caveat=caveat,
                    scope_note="Investment and derivative gains are presented separately."
                    if caveat
                    else None,
                    mapping_version=MAPPING,
                    receipts=dict(receipts),
                    fetch_ids={name: r["fetch_id"] for name, r in receipts.items()},
                )
                cells_found.append(fact)
    except MissingArchive:
        return candidate(ProofState.UNRESOLVED, "MISSING_ARCHIVE_DOCUMENT")
    identities = {
        (
            f["statement_url"],
            f["statement_row"],
            f["statement_column"],
            f["context_id"],
            f["tag"],
            Decimal(f["value_usd"]),
            f["decimals"],
        )
        for f in cells_found
    }
    if len(identities) > 1:
        return candidate(ProofState.UNRESOLVED, "REVIEW_AMBIGUOUS")
    if uncertain:
        return candidate(ProofState.UNRESOLVED, "UNPROVEN_CELL")
    if not cells_found:
        return candidate(ProofState.EXCLUDED, "PRIMARY_COLUMNS_OUTSIDE_INTERVAL")
    ref = min(cells_found, key=lambda f: str(f["fact_id"]))
    return candidate(ProofState.QUALIFIED, "PROVEN_PRIMARY_CELL", ref)
