from datetime import UTC, datetime
from decimal import Decimal

import pytest

from passport.verify_input import InputError, parse_csv, parse_cutoff, score

HEADER = "series_id,period_start,period_end,value,unit"
BASE = "edgar:BRK-B:revenue:annual,2016-01-01,2016-12-31"


def test_csv_keeps_source_spelling_and_ending_line():
    (row,) = parse_csv(
        ("\ufeff" + HEADER + ",rounded_to\r\n" + BASE + ', "1",USDm,\r\n')
        .replace(' "1"', '"\n +001.00 "')
        .encode()
    )
    assert (row.line, row.value_text, row.value, row.quantum) == (3, "\n +001.00 ", 1, None)


@pytest.mark.parametrize(
    "suffix",
    [
        ",1e3,USD,",
        ",NaN,USD,",
        ',"1,000",USD,',
        ",+inf,USD,",
        ",(3),USD,",
        ",1,USD,0",
        ",1,USD,0.02",
        ",1.2,USD,1",
        ",1,,",
        ",1,USD,,extra",
        ',"1,USD,',
    ],
)
def test_malformed_extract(suffix):
    with pytest.raises(InputError):
        parse_csv((HEADER + ",rounded_to\n" + BASE + suffix).encode())


def test_duplicate_key_and_noncanonical_periods():
    row = BASE + ",1,USD"
    for bad in (
        row + "\n" + row,
        row.replace("2016-01-01", "20160101"),
        row.replace("2016-01-01", "2017-01-01"),
        row.replace("revenue", "earnings"),
    ):
        with pytest.raises(InputError):
            parse_csv((HEADER + "\n" + bad).encode())


def test_end_of_day_across_daylight_saving_and_explicit_cutoff():
    assert parse_cutoff("2024-03-10") == (
        datetime(2024, 3, 11, 4, tzinfo=UTC),
        "<",
        "America/New_York",
    )
    assert parse_cutoff("2019-02-26T00:00:00-05:00") == (
        datetime(2019, 2, 26, 5, tzinfo=UTC),
        "<=",
        None,
    )
    for bad in ("2019-02-26T00:00:00", "20190226", "2019-02-29", "2019-02-26T01:00+01:99"):
        with pytest.raises(InputError):
            parse_cutoff(bad)


@pytest.mark.parametrize(
    ("value", "unit", "quantum", "reference", "status", "delta"),
    [
        ("1000", "USDk", "1", "1000500", "MATCH_ROUNDED", "-500"),
        ("1001", "USDk", "1", "1000500", "VALUE_MISMATCH", "500"),
        ("1002", "USDk", "1", "1001500", "MATCH_ROUNDED", "500"),
        ("-.02", "USDm", ".01", "-15000", "MATCH_ROUNDED", "-5000"),
        ("-0.00", "USD", None, "0", "MATCH_EXACT", "0"),
        ("9007199254740993", "USD", None, "9007199254740992", "VALUE_MISMATCH", "1"),
        (
            "100000000000000000000000000001",
            "USD",
            None,
            "100000000000000000000000000000",
            "VALUE_MISMATCH",
            "1",
        ),
    ],
)
def test_exact_decimal_scoring(value, unit, quantum, reference, status, delta):
    result = score(Decimal(value), unit, Decimal(quantum) if quantum else None, Decimal(reference))
    assert (result["status"], result["delta_usd"]) == (status, delta)
    if status == "MATCH_EXACT":
        assert result["input_usd"] == "0" and result["tolerance_usd"] == "0"
