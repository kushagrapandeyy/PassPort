import hashlib
import re
import runpy
import sqlite3
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from unittest.mock import Mock
from urllib.parse import urlencode

import pytest
import typer

from passport import desk_guidance, watch, watch_cli
from passport.desk import make_desk

ROOT = Path(__file__).resolve().parents[2]


def snapshot(path):
    return {
        p.relative_to(path): hashlib.sha256(p.read_bytes()).digest()
        for p in path.rglob("*")
        if p.is_file()
    }


@contextmanager
def operator(account):
    """Follow the actual same-origin form/redirect flow without invoking a browser."""
    with make_desk(account) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        with_connection = HTTPConnection("127.0.0.1", server.server_port)

        def get(path):
            with_connection.request("GET", path)
            response = with_connection.getresponse()
            assert response.status == 200
            return response.read().decode()

        def post(action, **fields):
            token = re.search(r'name="token" value="([^"]+)"', get("/setup"))[1]
            body = urlencode(dict(token=token, **fields))
            with_connection.request(
                "POST",
                "/setup/" + action,
                body,
                headers={
                    "Origin": f"http://127.0.0.1:{server.server_port}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
            )
            response = with_connection.getresponse()
            response.read()
            assert response.status == 303
            return get(response.getheader("Location"))

        try:
            yield get, post
        finally:
            with_connection.close()
            server.shutdown()
            thread.join()


def test_guided_paths_do_not_create_an_account_or_change_archives(tmp_path, monkeypatch):
    monkeypatch.delenv("PASSPORT_USER_AGENT", raising=False)
    project = tmp_path / "evidence"
    runpy.run_path(str(ROOT / "examples/verify_agent/prepare.py"))["prepare"](project)
    (project / "input.csv").write_text(desk_guidance.CSV_TEMPLATE)
    before = snapshot(project)
    account = tmp_path / "separate-desk"
    bundles = ROOT / "examples/etsy"
    with operator(account) as (get, post):
        assert "Check at a historical date" in get("/")
        setup = get("/setup")
        for job in desk_guidance.JOBS:
            assert job.title in setup
        demo = post("public-example")
        assert "Berkshire" in demo and "Hertz" in demo and "8490000000" in demo
        proof = dict(project=str(project), csv="input.csv", cutoff="2024-10-09T04:00:00Z")
        plan = post("proof-plan", **proof)
        assert "Historical check preview · ready" in plan and "MATCH_EXACT" not in plan
        assert 'action="/setup/proof-check"' in plan
        checked = post("proof-check", **proof)
        assert "MATCH_EXACT" in checked and "0000909832-24-000049" in checked
        result = post("bundle", bundle=str(bundles / "before"), csv=str(bundles / "warehouse.csv"))
        assert "1 of 1 rows matched" in result and "inspection" in result
        assert "Declaration: BLOCKED" in result and "2026-01-01" in result
        compared = post(
            "snapshot-compare", before=str(bundles / "before"), after=str(bundles / "after")
        )
        assert "VALUE_CHANGED" in compared and "later minus earlier" in compared
    assert not account.exists()
    assert snapshot(project) == before


def test_manual_preparation_never_collects_or_creates_projects(tmp_path, monkeypatch):
    from passport import Project

    project = tmp_path / "new project"
    args = (str(project), "COST", "909832", "revenue", "2023-09-03", "2024-10-09")
    assert "passport init" in desk_guidance.collection_step(*args)
    assert not project.exists()
    Project.init(project)
    monkeypatch.delenv("PASSPORT_USER_AGENT", raising=False)
    monkeypatch.setattr("passport.connectors.http.urlopen", Mock(side_effect=AssertionError))
    assert "set an identifying PASSPORT_USER_AGENT" in desk_guidance.collection_step(*args)
    monkeypatch.setenv("PASSPORT_USER_AGENT", "Science <reviewer@example.org>")
    before = snapshot(project)
    ready = desk_guidance.collection_step(*args)
    assert "passport fetch edgar --ticker COST" in ready and "reviewer@example.org" not in ready
    assert snapshot(project) == before


def test_direct_preview_is_read_only_and_legacy_fallback_leaves_schema(tmp_path):
    with watch.store(tmp_path):
        pass
    with watch.store(tmp_path, preview=True) as db:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            db.execute("DELETE FROM desk_setting")
    path = tmp_path / ".passport/watch.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("DROP TABLE instrument_lookup")
    before = snapshot(tmp_path)
    with watch.store(tmp_path, preview=True) as db:
        assert db.execute("SELECT * FROM instrument_lookup").fetchall() == []
    assert snapshot(tmp_path) == before


def test_headless_start_exits_with_recovery_and_no_local_write(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("webbrowser.open", lambda url: False)
    account = tmp_path / "account"
    with pytest.raises(typer.Exit) as error:
        watch_cli.launch_desk(account, 0, True, False)
    assert error.value.exit_code == 1
    assert "--no-open" in capsys.readouterr().err
    assert not account.exists()


def test_archived_submissions_guide_freeze_and_refreeze(tmp_path, monkeypatch):
    from datetime import date

    import duckdb

    from passport.verify_inventory import freeze

    project = tmp_path / "prepared"
    runpy.run_path(str(ROOT / "examples/verify_agent/prepare.py"))["prepare"](project)
    args = (str(project), "COST", "909832", "revenue", "2023-09-03", "2024-10-09")
    assert "Run the historical check" in desk_guidance.collection_step(*args)
    db_path = str(project / ".passport/passport.duckdb")
    index = "https://www.sec.gov/Archives/edgar/data/909832/000090983223000042/index.json"
    with duckdb.connect(db_path) as db:
        db.execute("SET TimeZone='UTC'")
        db.execute("DELETE FROM verify_inventory")
    assert "passport freeze-inventory COST" in desk_guidance.collection_step(*args)
    with duckdb.connect(db_path) as db:
        db.execute("SET TimeZone='UTC'")
        db.execute("UPDATE fetch_event SET http_status=404 WHERE url=?", [index])
        freeze(db, "COST", "909832", date(2023, 9, 3), date(2024, 10, 9))
    assert "inspect 0000909832-23-000042" in desk_guidance.collection_step(*args)
    with duckdb.connect(db_path) as db:
        db.execute("SET TimeZone='UTC'")
        db.execute("UPDATE fetch_event SET http_status=200 WHERE url=?", [index])
    after = desk_guidance.collection_step(*args)
    assert "passport freeze-inventory COST" in after and "New filing receipts" in after
