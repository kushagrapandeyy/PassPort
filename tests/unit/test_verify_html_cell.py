import hashlib
from datetime import date
from pathlib import Path

import pytest

from passport.filing_proof import reviewed_cell, statement_rows

SEC = Path(__file__).parents[1] / "fixtures/verify_corpus/sec"


@pytest.mark.parametrize(
    ("accession", "value", "row", "column"),
    [
        ("0001193125-17-056969", "223604", 6, 3),
        ("0001193125-18-057033", "223604", 6, 4),
        ("0001193125-19-048926", "215114", 5, 5),
    ],
)
def test_reviewed_html_cell_is_bound_to_accession_period_and_document(
    accession, value, row, column
):
    body = (SEC / accession / "R4.htm").read_bytes()
    digest = hashlib.sha256(body).hexdigest()
    cells = statement_rows(body, "revenue")
    args = [accession, "1067983", "revenue", date(2016, 1, 1), date(2016, 12, 31), "R4.htm"]
    proof = reviewed_cell(*args, digest, cells)
    assert proof["locator_kind"] == "html_cell"
    assert proof["context_id"] is None and proof["fact_id"] is None
    assert proof["raw_lexeme"] == value and proof["decimals"] == "-6"
    assert proof["value_usd"] == str(int(value) * 10 ** proof["scale"])
    assert (proof["statement_row"], proof["statement_column"]) == (row, column)
    assert reviewed_cell(*args, hashlib.sha256(body + b" ").hexdigest(), cells) is None
    args[3] = date(2016, 1, 2)
    assert reviewed_cell(*args, digest, cells) is None
