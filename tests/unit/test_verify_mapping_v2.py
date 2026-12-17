"""Development regression from published SEC cases. No release labels are consumed."""

import gzip
import hashlib
import json
from datetime import date
from pathlib import Path

import pytest

from passport.filing_proof import extract_candidates, is_income_statement, statement_rows, xml

ROOT = Path(__file__).resolve().parents[2]
CAPTURES = json.loads((ROOT / "tests/fixtures/verify_holdout/receipts.json").read_text())
ADDED = ROOT / "benchmarks/verify/v1/dev-sources"
MICROSOFT = {r["url"]: r for r in json.loads((ADDED / "microsoft.json").read_text())}


def body(url):
    if url in MICROSOFT:
        receipt = MICROSOFT[url]
        path = ADDED / receipt["raw_path"]
    else:
        receipt = CAPTURES[url]
        path = ROOT / "tests/fixtures" / receipt["file"]
    decoded = gzip.decompress(path.read_bytes())
    assert hashlib.sha256(decoded).hexdigest() == receipt["sha256"]
    return decoded


@pytest.mark.parametrize(
    "cik,acc,concept,start,end,amount",
    [
        ("789019", "000095017023035122", "revenue", "2022-07-01", "2023-06-30", "211915000000"),
        (
            "889348",
            "000138713121011529",
            "operating_income",
            "2020-01-01",
            "2020-12-31",
            "-2286212",
        ),
        ("889348", "000138713121004535", "operating_income", "2020-01-01", "2020-12-31", "48017"),
        ("320193", "000032019324000123", "revenue", "2023-10-01", "2024-09-28", "391035000000"),
        ("909832", "000090983224000049", "revenue", "2022-08-29", "2023-09-03", "242290000000"),
    ],
)
def test_primary_cell(cik, acc, concept, start, end, amount):
    prefix = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/"
    summary = xml(body(prefix + "FilingSummary.xml"))
    (report,) = [r for r in summary.findall(".//MyReports/Report") if is_income_statement(r)]
    cells = statement_rows(body(prefix + report.findtext("HtmlFileName")), concept)
    instance = xml(body(prefix + report.get("instance").replace(".", "_") + ".xml"))
    candidates = extract_candidates(
        instance, cells, cik, date.fromisoformat(start), date.fromisoformat(end), "annual"
    )
    assert candidates and all(c["corroborated"] and c["value_usd"] == amount for c in candidates)
    assert len({(c["statement_row"], c["numeric_column"]) for c in candidates}) == 1


@pytest.mark.parametrize("span", ["0", "-1", "100000000", "two", "2"])
def test_invalid_column_span_never_qualifies_or_proves_exclusion(span):
    from passport.verify_archive import primary_columns

    body = f"""
    <table class="report"><tr><th>Consolidated income in USD</th>
    <th colspan="{span}">12 Months Ended</th></tr>
    <tr><th>Dec. 31, 2024</th></tr>
    <tr><td><a onclick="defref_us-gaap_Revenues">Revenue</a></td><td>10</td></tr></table>
    """.encode()
    assert primary_columns(body, date(2023, 12, 31), annual=True) is None
    assert statement_rows(body, "revenue") == []
