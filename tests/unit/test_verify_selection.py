from datetime import UTC, datetime, timedelta
from itertools import permutations

from passport.verify_selection import Candidate, ProofState, select


def test_unknown_eligibility_never_decides_by_accession_input_or_order():
    time = datetime(2024, 1, 1, tzinfo=UTC)
    exact = Candidate(
        "A",
        time,
        time - timedelta(days=1),
        ProofState.QUALIFIED,
        "PROVEN_PRIMARY_CELL",
        {"value_usd": "10"},
    )
    later = time + timedelta(days=1)
    for other, want in (
        (
            Candidate("Z", later, time, ProofState.EXCLUDED, "PRIMARY_COLUMNS_OUTSIDE_INTERVAL"),
            "exact",
        ),
        (
            Candidate("Z", later, time, ProofState.UNRESOLVED, "MISSING_ARCHIVE_DOCUMENT"),
            "unresolved",
        ),
        (Candidate("Z", None, None, ProofState.UNRESOLVED, "UNKNOWN_ACCEPTANCE"), "unresolved"),
        (
            Candidate(
                "Z",
                time,
                exact.accepted,
                ProofState.QUALIFIED,
                "PROVEN_PRIMARY_CELL",
                {"value_usd": "10"},
            ),
            "unresolved",
        ),
    ):
        for ordering in permutations([exact, other]):
            result = select(list(ordering), complete=True)
            assert result.state == want
            assert (result.reference is not None) == (want == "exact")
    assert select([exact], complete=False).reference is None
    assert select([], complete=True).state == "no_winner"


def test_later_acceptance_breaks_equal_usable_time():
    time = datetime(2024, 1, 2, tzinfo=UTC)
    before = Candidate(
        "Z",
        time,
        time - timedelta(hours=6),
        ProofState.QUALIFIED,
        "PROVEN_PRIMARY_CELL",
        {"accession": "Z", "value_usd": "10"},
    )
    after = Candidate(
        "A",
        time,
        time - timedelta(hours=5),
        ProofState.QUALIFIED,
        "PROVEN_PRIMARY_CELL",
        {"accession": "A", "value_usd": "10"},
    )
    assert select([before, after], complete=True).reference == after.reference
