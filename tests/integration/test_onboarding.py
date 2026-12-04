from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from passport import ntfy, onboarding, watch, watch_cli
from passport.cli import app


def test_practice_can_be_revisited_without_touching_personal_watchlist(tmp_path):
    practice = tmp_path / ".passport" / "practice"
    ident = onboarding.seed_example(practice)
    with watch.store(practice) as db:
        watch.handoff(db, ident, "take", "Analyst", "Checking the filing")
    assert onboarding.seed_example(practice) == ident
    with watch.store(practice) as db:
        assert watch.details(db, ident)["owner"] == "Analyst"
    with watch.store(tmp_path) as db:
        assert watch.bookmarks(db) == []
        assert watch.inbox(db) == []


def test_connections_are_independent_and_private(tmp_path, monkeypatch):
    for name in ("FRED_API_KEY", "OPENAI_API_KEY", "PASSPORT_OPENAI_MODEL", "PASSPORT_USER_AGENT"):
        monkeypatch.delenv(name, raising=False)
    key = "12345678" * 4
    local = tmp_path / ".env.local"
    local.write_text("# Existing settings\nOTHER=preserved\n")
    with watch.store(tmp_path) as db:
        onboarding.configure("fred", tmp_path, db, {"key": [key]})
        page = onboarding.page(tmp_path, db, "nonce")
        assert key not in page and "Key configured" in page
        assert "On</span>" not in page
        assert local.stat().st_mode & 0o777 == 0o600
        onboarding.configure("ai", tmp_path, db, {"key": ["private"], "model": ["example"]})
        onboarding.configure("forget-ai", tmp_path, db, {})
        assert key in local.read_text() and "private" not in local.read_text()
        monkeypatch.setenv("FRED_API_KEY", "shell")
        with pytest.raises(ValueError, match="launch environment"):
            onboarding.configure("forget-fred", tmp_path, db, {})
        monkeypatch.delenv("FRED_API_KEY")
        onboarding.configure("forget-fred", tmp_path, db, {})
        assert local.read_text() == "# Existing settings\nOTHER=preserved\n"


def test_phone_alerts_require_confirmation_for_that_topic(tmp_path, monkeypatch):
    for key in ("NTFY_TOPIC_URL", "NTFY_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    publish = Mock()
    monkeypatch.setattr(ntfy, "publish", publish)
    with watch.store(tmp_path) as db:
        url = "https://example.org/analysts"
        onboarding.configure("test-alerts", tmp_path, db, {"url": [url], "secret": ["token"]})
        publish.assert_called_once_with(url, "token", "Passport test notification")
        assert not db.execute("SELECT * FROM ntfy_config").fetchall()
        monkeypatch.setenv("NTFY_TOPIC_URL", "https://example.org/elsewhere")
        with pytest.raises(ValueError, match="Test this destination"):
            onboarding.configure("enable-alerts", tmp_path, db, {})
        monkeypatch.delenv("NTFY_TOPIC_URL")
        onboarding.configure("enable-alerts", tmp_path, db, {})
        assert db.execute("SELECT * FROM ntfy_config").fetchone()
        onboarding.configure("disable-alerts", tmp_path, db, {})
        assert not db.execute("SELECT * FROM ntfy_config").fetchall()


def test_start_reopens_chosen_account(tmp_path, monkeypatch):
    launch = Mock()
    monkeypatch.setattr(watch_cli, "launch_desk", launch)
    monkeypatch.setenv("PASSPORT_ACCOUNT", str(tmp_path))
    assert CliRunner().invoke(app, ["start", "--no-open"]).exit_code == 0
    launch.assert_called_once_with(tmp_path.resolve(), 0, False, False)
    monkeypatch.delenv("PASSPORT_ACCOUNT")
    assert CliRunner().invoke(app, ["start"]).exit_code == 0
    launch.assert_called_with(
        (Path.home() / ".local/share/passport/personal").resolve(), 0, True, False
    )
