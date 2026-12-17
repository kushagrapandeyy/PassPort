"""Pin script-visible outputs captured with the installed 06c2e0a baseline."""

import hashlib
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from passport.cli import app

BUNDLE = Path(__file__).resolve().parents[2] / "examples/etsy"
EXTRACT = str(BUNDLE / "warehouse.csv")
BEFORE, AFTER = (str(BUNDLE / period) for period in ("before", "after"))


@pytest.mark.parametrize(
    ("argv", "exit_code", "expected_digest"),
    [
        (
            ["reconcile", EXTRACT, "--bundle", BEFORE],
            0,
            "7af61aee4f88646f5077b0f99db8873656e017fd211fdf6caab99dd911c0e4db",
        ),
        (
            ["reconcile", EXTRACT, "--bundle", AFTER],
            0,
            "ba75a98ec8c55c77c5e7b78664d2647f2aed8b37fab603019c5e1b03cd09128d",
        ),
        (
            ["reconcile", EXTRACT, "--bundle", AFTER, "--fail-on-difference"],
            3,
            "ba75a98ec8c55c77c5e7b78664d2647f2aed8b37fab603019c5e1b03cd09128d",
        ),
        (
            ["compare", BEFORE, AFTER],
            0,
            "68c82aa601768a441ed4ac01902a4dcb5562b095ca891d6e723a65f15642cefa",
        ),
    ],
)
def test_public_legacy_json(argv, exit_code, expected_digest):
    result = CliRunner().invoke(app, argv)
    assert result.exit_code == exit_code
    assert result.stderr == ""
    canonical = json.dumps(json.loads(result.stdout), sort_keys=True, separators=(",", ":"))
    assert hashlib.sha256(canonical.encode()).hexdigest() == expected_digest
