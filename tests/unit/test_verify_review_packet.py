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
    assert (dest / "reviewer-A.csv").read_bytes() == (dest / "reviewer-B.csv").read_bytes()
    with pytest.raises(ValueError, match="prior transcriptions"):
        KIT["prepare"](source, dest)
    with pytest.raises(ValueError, match="outside"):
        KIT["prepare"](REPO / "in-checkout.csv", tmp_path / "another")
