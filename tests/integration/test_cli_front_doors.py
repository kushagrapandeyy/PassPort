"""Operator and noninteractive contracts for local verification entry points."""

import hashlib
import json
import socket
from pathlib import Path

import pytest
from typer.testing import CliRunner

from passport.cli import app

SAMPLES = Path(__file__).resolve().parents[2] / "examples/etsy"
RUN = CliRunner()


@pytest.fixture(autouse=True)
def local_only(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def deny(*args, **kwargs):
        pytest.fail("local command opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(socket, "getaddrinfo", deny)
    yield
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("argv,status", [([], 2), (["--help"], 0)])
def test_root_jobs_and_legacy_commands(argv, status):
    result = RUN.invoke(app, argv)
    assert result.exit_code == status
    front, advanced = result.output.split("Advanced and automation", 1)
    for command in ("demo", "verify", "start"):
        assert command in front
    for command in ("compare", "reconcile", "pull", "fetch", "watch", "freeze-inventory"):
        assert command in advanced


def test_demo_alias_is_byte_compatible():
    legacy = RUN.invoke(app, ["demo", "--json"])
    canonical = RUN.invoke(app, ["demo", "--format", "json"])
    assert legacy.exit_code == canonical.exit_code == 0
    assert canonical.stdout == legacy.stdout
    assert hashlib.sha256(canonical.stdout.encode()).hexdigest() == (
        "855f236b483110ed7993bfd80d598834450dcee9a464784954fb3575ed396e3f"
    )
    report = RUN.invoke(app, ["demo", "--format", "text"])
    assert report.stdout == RUN.invoke(app, ["demo"]).stdout
    assert "New filing, same reported amount." in report.stdout
    assert "row 5, column 5" in report.stdout
    assert "--dry-run" in report.stdout


@pytest.mark.parametrize(
    "argv",
    [
        ["demo", "--json", "--format", "text"],
        ["demo", "--incident-account", "new", "--format", "json"],
        ["verify", "missing.csv", "--project", ".", "--bundle", "."],
        ["verify", "missing.csv", "--bundle", ".", "--as-of", "2024-10-09"],
        ["verify", "missing.csv", "--dry-run"],
    ],
)
def test_invalid_combinations_on_stderr_only(argv):
    result = RUN.invoke(app, argv)
    assert result.exit_code == 2 and result.stderr and not result.stdout


@pytest.mark.parametrize("snapshot,exit_code", [("before", 0), ("after", 3)])
def test_bundle_facade_preserves_reconcile_exceptions(snapshot, exit_code):
    args = [str(SAMPLES / "warehouse.csv"), "--bundle", str(SAMPLES / snapshot)]
    legacy = RUN.invoke(app, ["reconcile", *args])
    assert legacy.exit_code == 0
    result = RUN.invoke(app, ["verify", *args])
    assert result.exit_code == exit_code, result.exception
    data = json.loads(result.stdout)
    assert data["mode"] == "bundle"
    assert data["exceptions"] == json.loads(legacy.stdout)["exceptions"]
    assert data["declaration_status"] == "BLOCKED"
    assert not result.stderr
