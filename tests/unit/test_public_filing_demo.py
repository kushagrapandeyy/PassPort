import gzip
import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from passport.cli import app
from passport.filing_demo_replay import replay


def test_public_demo_receipts_and_boundaries():
    result = CliRunner().invoke(app, ["demo", "--json"])
    assert result.exit_code == 0
    report = json.loads(result.stdout)
    records = report["receipts"]
    assert [r["delta_usd"] for r in records] == ["0", "0", "8490000000", "0", "0", "-3100000"]
    assert records[2]["statement_row"] == 5 and records[2]["statement_column"] == 5
    assert records[-1]["usable_from"] == "2015-07-17T04:00:00+00:00"
    assert records[3]["usable_from"] == records[4]["usable_from"]
    assert records[3]["accepted_at"] < records[4]["accepted_at"]
    assert report["inventory_check"]["status"] == "REVIEW_EVIDENCE"
    assert report["inventory_check"]["reference"] is None


def test_demo_rejects_changed_statement(tmp_path):
    directory = tmp_path / "fixture"
    shutil.copytree(Path(__file__).resolve().parents[2] / "examples/filing-demo", directory)
    statement = next(directory.glob("*/R4.htm.gz"))
    statement.write_bytes(gzip.compress(b"tampered"))
    with pytest.raises(ValueError, match="Invalid statement bytes"):
        replay(directory)
