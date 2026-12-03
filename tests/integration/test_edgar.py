import json
from datetime import UTC, date, datetime
from pathlib import Path

from passport.connectors.edgar import Fact, Response, collect, derive, usable_time


def test_recorded_etsy_quarter():
    fixture = Path(__file__).parents[1] / "fixtures/etsy-q3-2026.json"
    responses = json.loads(fixture.read_text())

    def read(url):
        if url not in responses:
            return Response(404, "missing", None)
        return Response(200, "recorded", responses[url]["excerpt"])

    facts = collect(read, "ETSY", "revenue", 1370637)
    quarter = next(f for f in facts if f.start == date(2026, 7, 1))
    assert quarter.value == 692469000
    assert quarter.observed == datetime(2026, 10, 28, 12, 16, 27, tzinfo=UTC)
    assert quarter.usable.astimezone(UTC) == datetime(2026, 10, 29, 4, tzinfo=UTC)
    assert not quarter.assumed


def test_q4_recomputed_when_ytd_changes():
    start = date(2023, 1, 1)

    def fact(end, acc, value, kind, filed, assumed):
        return Fact(start, end, acc, value, kind, None, usable_time(filed, None), assumed, "raw")

    ytd = fact(date(2023, 9, 30), "a", 70, "nine_months", date(2023, 11, 1), False)
    annual = fact(date(2023, 12, 31), "b", 100, "annual", date(2024, 2, 1), False)
    revised = fact(ytd.end, "c", 71, "nine_months", date(2024, 11, 1), True)
    first, last = derive([annual, revised, ytd])
    assert (first[0].value, first[1], first[2]) == (30, annual, ytd)
    assert (last[0].value, last[1], last[2]) == (29, annual, revised)
    assert last[0].assumed and last[0].usable == revised.usable


def test_filed_only_fallback_crosses_labor_day():
    assert usable_time(date(2024, 8, 30), None).date() == date(2024, 9, 4)
