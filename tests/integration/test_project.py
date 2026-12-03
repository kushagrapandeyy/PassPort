from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from passport import Project
from passport.cli import app
from passport.config import ProjectConfig
from passport.store.duck import open_store
from passport.store.raw import record_fetch


def test_pull_defaults_period_and_shared_entry_points(tmp_path, monkeypatch):
    cutoff = datetime(2025, 10, 31, tzinfo=UTC)
    windows = []

    def fetch(project, symbol, *, concept):
        with open_store(project.path / ".passport/passport.duckdb") as db:
            event = record_fetch(
                db,
                project.path / ".passport/raw",
                body=b"fixture",
                source_id="sec-edgar",
                url="https://example.org/facts",
                requested_at=cutoff,
                response_received_at=cutoff,
                http_status=200,
                response_headers={},
                client_label="test",
            )
            for kind, source, ident in [
                ("quarterly", "sec-edgar", f"edgar:{symbol}:{concept}"),
                ("daily", "wikimedia-pageviews", "wiki:Etsy"),
            ]:
                db.execute(
                    "INSERT INTO passport VALUES (?, '', 'draft',NULL,NULL,NULL,NULL) "
                    "ON CONFLICT DO NOTHING",
                    [source],
                )
                db.execute(
                    "INSERT INTO series VALUES (?,'flow',?,?) ON CONFLICT DO NOTHING",
                    [ident, kind, source],
                )
            for start, end, usable, vintage in [
                ("2025-07-01", "2025-09-30", cutoff, "eligible"),
                ("2025-10-01", "2025-12-31", datetime(2026, 2, 1, tzinfo=UTC), "later"),
            ]:
                db.execute(
                    "INSERT INTO observation VALUES ('edgar:ETSY:revenue',?,?,1,'USD',?,"
                    "NULL,?,'sec_conservative_v1','rule_based',false,?) ON CONFLICT DO NOTHING",
                    [start, end, vintage, usable, event],
                )

    def wiki(project, article, *, start, end):
        windows.append((article, start, end))
        with open_store(project.path / ".passport/passport.duckdb") as db:
            event = record_fetch(
                db,
                project.path / ".passport/raw",
                body=b"views",
                source_id="wikimedia-pageviews",
                url="https://example.org/views",
                requested_at=cutoff,
                response_received_at=cutoff,
                http_status=200,
                response_headers={},
                client_label="test",
            )
            db.execute(
                "INSERT INTO observation VALUES ('wiki:Etsy',?,?,1,'views','first',NULL,?,"
                "'wikimedia_next_day_v1','assumed',false,?) ON CONFLICT DO NOTHING",
                [start, start, cutoff, event],
            )

    monkeypatch.setattr(Project, "fetch_edgar", fetch)
    monkeypatch.setattr(Project, "fetch_wikimedia", wiki)
    p = Project(tmp_path)
    with pytest.raises(ValueError, match="BLOCKED"):
        p.pull("ETSY")
    feed = p.pull("etsy", article="Etsy", inspection=True, as_of=cutoff)
    assert windows == [("Etsy", date(2025, 7, 1), date(2025, 9, 30))]
    assert feed.row_count == 2 and feed.observations.is_file() and feed.manifest.is_file()
    result = CliRunner().invoke(
        app,
        ["pull", "ETSY", "--project", str(tmp_path), "--inspection", "--as-of", cutoff.isoformat()],
    )
    assert result.exit_code == 0, result.output
    assert (Path(result.stdout.strip()) / "manifest.json").is_file()
    assert Path(result.stdout.strip()) != feed.directory
    assert (
        p.vintages("edgar:ETSY:revenue", period_end=date(2025, 9, 30))[0].vintage_id == "eligible"
    )


def test_contact_env_precedence(monkeypatch):
    monkeypatch.setenv("PASSPORT_USER_AGENT", "Desk analyst desk@example.org")
    assert (
        ProjectConfig(client_label="configured").require_client_label()
        == "Desk analyst desk@example.org"
    )
