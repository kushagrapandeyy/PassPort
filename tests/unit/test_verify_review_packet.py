import csv
import runpy
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
KIT = runpy.run_path(str(REPO / "scripts/prepare_verify_review.py"))


def proposal(cik, number, kind, episode=None):
    old = f"{cik}-23-000001"
    new = f"{cik}-24-{number:06d}"
    base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}"
    return {
        "cik": cik,
        "issuer_name": "Synthetic review fixture",
        "episode_id": episode or f"{cik}/{new}",
        "original_accession": old,
        "change_accession": new,
        "proposed_event_type": kind,
        "original_statement_url": f"{base}/{old.replace('-', '')}/R3.htm",
        "change_statement_url": f"{base}/{new.replace('-', '')}/R3.htm",
        "classification_source_url": f"{base}/{new.replace('-', '')}/R9.htm",
    }


def test_draw_preserves_exclusions_and_ignores_csv_order():
    rows = [
        proposal("0009999000", 1, "restatement", "shared-episode"),
        proposal("0009999000", 2, "restatement", "shared-episode"),
        proposal("0000320193", 3, "unchanged"),
    ]
    draw = KIT["draw"]
    a = draw(rows, "test-seed", {"0000320193"})
    assert a == draw(list(reversed(rows)), "test-seed", {"0000320193"})
    assert [r["status"] for r in a].count("queued") == 1
    assert {r["reason"] for r in a if r["status"] == "excluded"} == {
        "issuer previously exposed to development",
        "accounting episode already drawn",
    }


def test_prepare_requires_segregated_fresh_destination(tmp_path):
    row = proposal("0009999000", 1, "presentation")
    source = tmp_path / "events.csv"
    with source.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, row)
        writer.writeheader()
        writer.writerow(row)
    dest = tmp_path / "packet"
    summary = KIT["prepare"](source, dest)
    assert summary["selected"] == 1 and summary["unfilled"]["presentation"] == 7
    assert summary["status"] == "event_draw_awaiting_assignments"
    assert not (dest / "reviewer-A.csv").exists()
    with pytest.raises(ValueError, match="prior transcriptions"):
        KIT["prepare"](source, dest)
    with pytest.raises(ValueError, match="outside"):
        KIT["prepare"](REPO / "in-checkout.csv", tmp_path / "another")


def test_segregated_review_assignments(tmp_path):
    event = proposal("0009999000", 1, "presentation")
    events = tmp_path / "events.csv"
    assignments = tmp_path / "assignments.csv"

    def write(path, rows):
        with path.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)

    write(events, [event])
    first = {
        "event_id": event["cik"] + "/" + event["change_accession"],
        "cik": event["cik"],
        "metric": "revenue",
        "interval_kind": "annual",
        "period_start": "2021-01-01",
        "period_end": "2021-12-31",
        "cutoff": "2023-05-01",
        "submitted_text": "120.0",
        "submitted_unit": "USDm",
        "rounded_to": "0.1",
    }
    second = {**first, "cutoff": "2023-05-02T14:00:00Z"}
    write(assignments, [first, second])
    packet = tmp_path / "packet"
    result = KIT["prepare"](events, packet, assignments)
    assert result["status"] == "assignments_prepared" and result["assigned_inputs"] == 2
    assert (packet / "reviewer-A.csv").read_bytes() == (packet / "reviewer-B.csv").read_bytes()
    with (packet / "reviewer-A.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert {r["comparator"] for r in rows} == {"<", "<="}
    assert len({r["input_id"] for r in rows}) == 2
    assert all(not r["reviewer_id"] and not r["expected_outcome"] for r in rows)
    write(assignments, [second, first])
    repeat = KIT["prepare"](events, tmp_path / "repeat", assignments)
    assert repeat["blank_assignment_sheet_sha256"] == result["blank_assignment_sheet_sha256"]
    for rows, pattern in [
        ([first, first], "Duplicate"),
        ([{**first, "event_id": "other"}], "selected event"),
        ([{**first, "expected_outcome": "MATCH_EXACT"}], "exact neutral"),
    ]:
        write(assignments, rows)
        with pytest.raises(ValueError, match=pattern):
            KIT["prepare"](events, tmp_path / "invalid", assignments)
    with pytest.raises(ValueError, match="outside"):
        KIT["prepare"](events, tmp_path / "invalid", REPO / "assignments.csv")
