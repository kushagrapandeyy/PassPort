import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from passport import reconcile
from passport.cli import app

SAMPLES = Path(__file__).resolve().parents[2] / "examples" / "etsy"


def test_sample_and_batch_exit_status():
    extract = SAMPLES / "warehouse.csv"
    assert reconcile(extract, SAMPLES / "before")["matched"] == 1
    result = CliRunner().invoke(
        app, ["reconcile", str(extract), "--bundle", str(SAMPLES / "after"), "--fail-on-difference"]
    )
    assert result.exit_code == 3
    data = json.loads(result.stdout)
    assert data["declaration_status"] == "BLOCKED"
    assert data["exceptions"][0]["reference"]["vintage_id"] == "0001370637-26-000092"
    assert CliRunner().invoke(app, ["demo"]).exit_code == 0


def test_scope_units_and_derived_rows(tmp_path):
    sample = (SAMPLES / "warehouse.csv").read_text()
    path = tmp_path / "extract.csv"
    path.write_text(
        sample.replace(",USD", ",EUR")
        + "edgar:OTHER:revenue,2025-07-01,2025-09-30,1,USD\n"
        + "edgar:ETSY:revenue,2025-10-01,2025-12-31,1,USD\n"
    )
    result = reconcile(path, SAMPLES / "after")
    assert [issue["reason"] for issue in result["exceptions"]] == [
        "UNIT_MISMATCH",
        "MISSING_REFERENCE",
        "REVIEW_DERIVED",
    ]
    path.write_text(sample + sample.splitlines(keepends=True)[1])
    with pytest.raises(ValueError, match="duplicate"):
        reconcile(path, SAMPLES / "before")
