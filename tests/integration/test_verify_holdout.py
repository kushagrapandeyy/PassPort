"""Reproduce the frozen public holdout using the packaged production verification path."""

import json
import runpy
import socket
from pathlib import Path


def test_frozen_holdout_offline(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[2]

    def reject_network(*args, **kwargs):
        raise AssertionError("Benchmark attempted to open a network connection")

    monkeypatch.setattr(socket, "getaddrinfo", reject_network)
    monkeypatch.setattr(socket.socket, "connect", reject_network)
    runner = runpy.run_path(str(root / "scripts/replay_verify.py"))
    issuers, inputs = runner["load_labels"]()
    runner["populate"](tmp_path, issuers, inputs)
    actual = runner["evaluate"](tmp_path, inputs)
    golden = root / "tests/fixtures/verify_holdout/results.json"
    assert actual == json.loads(golden.read_bytes())
    assert actual["diagnostics"]["mismatches_with_locator"] == actual["confusion"]["true_positive"]
