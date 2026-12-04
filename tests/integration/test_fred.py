import json
from unittest.mock import MagicMock
from urllib.parse import parse_qs, urlsplit

import duckdb
from typer.testing import CliRunner

from passport.cli import app


def test_vintage_query_with_private_key(tmp_path, monkeypatch):
    key = "a" * 32
    (tmp_path / ".env.local").write_text("FRED_API_KEY=" + key)
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    conn = MagicMock()
    monkeypatch.setattr("passport.connectors.fred.HTTPSConnection", lambda *a, **k: conn)
    response = conn.getresponse.return_value
    response.status = 200
    response.read.return_value = json.dumps(
        {
            "count": 1,
            "observations": [
                {
                    "date": "2020-01-01",
                    "realtime_start": "2020-06-01",
                    "realtime_end": "2020-06-01",
                    "value": ".",
                }
            ],
        }
    ).encode()
    args = [
        "fred",
        "GDP",
        "--project",
        str(tmp_path),
        "--as-of",
        "2020-06-01",
        "--end",
        "2020-01-01",
    ]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    query = parse_qs(urlsplit(conn.request.call_args.args[1]).query)
    assert query["api_key"] == [key]
    assert query["realtime_start"] == query["realtime_end"] == ["2020-06-01"]
    output = json.loads(result.stdout)
    assert output["observations"][0]["value"] is None and key not in result.output
    with duckdb.connect(str(tmp_path / ".passport/passport.duckdb"), read_only=True) as db:
        (url,) = db.execute(
            "SELECT url FROM fetch_event WHERE fetch_id=?", [output["fetch_id"]]
        ).fetchone()
        assert "api_key" not in url and key not in url

    response.status = 400
    response.read.return_value = ("invalid " + key).encode()
    failed = CliRunner().invoke(app, args)
    assert failed.exit_code == 1 and key not in failed.output
    assert all(
        key.encode() not in p.read_bytes()
        for p in (tmp_path / ".passport/raw").rglob("*")
        if p.is_file()
    )


def test_missing_key_explains_setup(tmp_path, monkeypatch):
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    result = CliRunner().invoke(app, ["fred", "UNRATE", "--project", str(tmp_path)])
    assert result.exit_code == 1 and ".env.local" in result.output
    assert not (tmp_path / ".passport").exists()
