"""The immutable historical baseline stays reproducible after runtime changes."""

import subprocess
import sys
from pathlib import Path


def test_frozen_holdout_offline():
    root = Path(__file__).resolve().parents[2]
    actual = subprocess.check_output([sys.executable, "scripts/replay_verify.py"], cwd=root)
    assert actual == (root / "tests/fixtures/verify_holdout/results.json").read_bytes()
