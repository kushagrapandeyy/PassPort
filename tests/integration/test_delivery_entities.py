import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO

from typer.testing import CliRunner

from passport import watch
from passport.cli import app
from passport.review import review_page


def test_account_alerts_skip_old_events_and_retry(tmp_path, monkeypatch):
    runner = CliRunner()
    account = tmp_path / "desk"
    assert runner.invoke(app, ["demo", "--incident-account", str(account)]).exit_code == 0
    prefix = ["watch", "--account", str(account)]
    sent = []
    codes = [200, 503, 200, 200]

    class Sink(BaseHTTPRequestHandler):
        def do_POST(self):
            sent.append(
                (
                    self.path,
                    self.headers["Authorization"],
                    self.rfile.read(int(self.headers["Content-Length"])).decode(),
                )
            )
            self.send_response(codes.pop(0))
            self.end_headers()

    with HTTPServer(("127.0.0.1", 0), Sink) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            monkeypatch.delenv("NTFY_TOPIC_URL", raising=False)
            monkeypatch.delenv("NTFY_TOKEN", raising=False)
            (account / ".env.local").write_text(
                f"NTFY_TOPIC_URL=http://127.0.0.1:{server.server_port}/desk\nNTFY_TOKEN=test-token\n"
            )

            def call(*args):
                result = runner.invoke(app, [*prefix, *args])
                assert result.exit_code == 0, result.output
                return result.output

            assert "enabled" in call("alerts", "enable")
            assert not sent
            call("alerts", "test")
            assert "pending" in call(
                "update", "1", "escalate", "--owner", "alice", "--note", "private"
            )
            assert "1 pending" in call("alerts", "status")
            assert "0 pending" in call("alerts", "flush")
            with watch.store(account) as db, db:
                db.execute("INSERT INTO incident(ticker,status) VALUES ('AAPL','open')")
            call("alerts", "flush")
            call("alerts", "disable")
            assert not codes
            assert sent[1] == sent[2]
            assert sent[-1] == ("/desk", "Bearer test-token", "Incident #2 · AAPL · opened")
            assert all("private" not in message for _, _, message in sent)
        finally:
            server.shutdown()
            thread.join()


def test_gleif_saved_and_safe_rendering(tmp_path, monkeypatch):
    runner = CliRunner()
    account = tmp_path / "desk"
    runner.invoke(app, ["demo", "--incident-account", str(account)])
    lei = "54930089Q7XT501AEA40"
    url = f"https://api.gleif.org/api/v1/lei-records/{lei}/direct-parent-reporting-exception"
    payload = {
        "data": [
            {
                "id": lei,
                "attributes": {
                    "entity": {
                        "legalName": {"name": "<ETSY>"},
                        "jurisdiction": "US-DE",
                        "status": "ACTIVE",
                    },
                    "registration": {"status": "ISSUED"},
                },
                "relationships": {"direct-parent": {"links": {"reporting-exception": url}}},
            }
        ],
        "meta": {"pagination": {"total": 1}},
    }

    class Response(BytesIO):
        status = 200
        headers = {}

    monkeypatch.setattr(
        "passport.connectors.http.urlopen", lambda *a, **k: Response(json.dumps(payload).encode())
    )
    result = runner.invoke(
        app, ["watch", "--account", str(account), "entities", "1", "--name", "Etsy"]
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["candidates"][0]["lei"] == lei
    with watch.store(account) as db:
        page = review_page(account, db)
        assert url in page and "&lt;ETSY&gt;" in page
