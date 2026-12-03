import json
from pathlib import Path

from typer.testing import CliRunner

from passport.cli import app

SAMPLES = Path(__file__).resolve().parents[2] / "examples/etsy"


def test_batch_errors_do_not_hide_revision_and_handoff(tmp_path):
    runner = CliRunner()

    def cmd(*args, code=0):
        result = runner.invoke(app, ["watch", "--account", str(tmp_path), *map(str, args)])
        assert result.exit_code == code, result.output
        return result.stdout

    cmd("bookmark", "ETSY", "--bundle", SAMPLES / "before")
    assert not json.loads(cmd("run"))["new_incidents"]
    cmd("bookmark", "ETSY", "--bundle", SAMPLES / "after")
    cmd("bookmark", "BAD", "--bundle", SAMPLES / "before")
    batch = json.loads(cmd("run", code=1))
    assert batch["errors"][0]["ticker"] == "BAD"
    q3 = next(r for r in batch["new_incidents"] if r["period_end"] == "2025-09-30")
    ident = q3["id"]
    cmd("remove", "BAD")
    assert not json.loads(cmd("run"))["new_incidents"]
    cmd("update", ident, "take", "--owner", "engineer")
    cmd("update", ident, "escalate", "--owner", "research", "--note", "Investigate scope")
    cmd("update", ident, "resolve", "--owner", "research", "--note", "Keep both vintages")
    incident = json.loads(cmd("show", ident))
    assert incident["status"] == "resolved"
    assert [e["owner"] for e in incident["history"]] == ["engineer", "research", "research"]
    assert incident["evidence"]["exception"]["reference"]["value"] == 624153000
    cmd("update", ident, "take", "--owner", "engineer", code=1)


def test_extract_alert_recurrence_and_account_isolation(tmp_path):
    runner = CliRunner()

    def cmd(account, *args):
        return runner.invoke(app, ["watch", "--account", str(tmp_path / account), *map(str, args)])

    def point(name):
        assert (
            cmd(
                "a",
                "bookmark",
                "ETSY",
                "--bundle",
                SAMPLES / name,
                "--extract",
                SAMPLES / "warehouse.csv",
            ).exit_code
            == 0
        )

    point("after")
    assert cmd("a", "run").exit_code == 3
    assert cmd("a", "run").exit_code == 0
    point("before")
    assert cmd("a", "run").exit_code == 0
    point("after")
    assert cmd("a", "run").exit_code == 3
    assert len(json.loads(cmd("a", "inbox").stdout)) == 2
    assert json.loads(cmd("b", "inbox").stdout) == []


def test_installed_demo_account_and_continuous_mode(tmp_path, monkeypatch):
    from passport import watch_cli

    runner = CliRunner()
    account = str(tmp_path / "demo")
    assert runner.invoke(app, ["demo", "--incident-account", account]).exit_code == 0
    assert runner.invoke(app, ["demo", "--incident-account", account]).exit_code == 2
    sleeps = []

    def stop(seconds):
        sleeps.append(seconds)
        raise KeyboardInterrupt

    monkeypatch.setattr(watch_cli.time, "sleep", stop)
    result = runner.invoke(app, ["watch", "--account", account, "run", "--every", "5"])
    assert '"new_incidents": []' in result.stdout
    assert sleeps == [300]


def test_browser_review_escapes_handoff_and_links_filing(tmp_path):
    runner = CliRunner()
    account = str(tmp_path / "desk")
    runner.invoke(app, ["demo", "--incident-account", account])
    watch = ["watch", "--account", account]
    runner.invoke(app, [*watch, "update", "1", "take", "--owner", "<script>owner</script>"])
    result = runner.invoke(app, [*watch, "review", "--no-open"])
    assert result.exit_code == 0
    page = Path(result.stdout.strip()).read_text()
    assert "678,026,000 USD" in page and "624,153,000 USD" in page
    assert "&lt;script&gt;owner" in page and "<script>" not in page
    assert "0001370637-26-000092-index.htm" in page and "BLOCKED" in page
