import gzip
import io
import json
import re
import threading
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlencode

import pytest
from typer.testing import CliRunner

from passport import questions, watch
from passport.cli import app
from passport.desk import make_desk
from passport.investigate import inspect_facts, investigate


@pytest.fixture
def account(tmp_path):
    account = tmp_path / "desk"
    result = CliRunner().invoke(app, ["demo", "--incident-account", str(account)])
    assert result.exit_code == 0, result.output
    return account


def test_period_currency_amount_and_cik_are_required(account):
    with watch.store(account) as db:
        case = watch.details(db, 1)
        report = investigate(account, db, 1)
        assert report["status"] == "candidate"
        assert report["fact"]["value"] == "53873000"
        assert "etsy:DepopMember" in report["fact"]["members"]
        assert watch.details(db, 1)["investigation"] == report
        assert case["status"] == "open"
    issue = case["evidence"]["exception"]
    original, new = issue["input"], issue["reference"]
    path = Path(__file__).resolve().parents[2] / "examples/etsy/filing.xml.gz"
    body = gzip.decompress(path.read_bytes())
    reference, candidate = inspect_facts(body, "1370637", {**original, "value": 624153001}, new)
    assert reference and candidate is None
    assert inspect_facts(body, "12", original, new) == (None, None)
    assert inspect_facts(
        body.replace(b"iso4217:USD", b"iso4217:EUR"), "1370637", original, new
    ) == (None, None)
    assert inspect_facts(body, "1370637", {**original, "period_start": "2025-07-02"}, new) == (
        None,
        None,
    )


def test_browser_investigation_handoff_and_download(account):
    with make_desk(account) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            conn = HTTPConnection("127.0.0.1", server.server_port)
            conn.request("GET", "/")
            response = conn.getresponse()
            assert response.getheader("Referrer-Policy") == "same-origin"
            page = response.read().decode()
            token = re.search(r'name="token" value="([^"]+)"', page).group(1)
            origin = f"http://127.0.0.1:{server.server_port}"

            def post(endpoint, **fields):
                conn.request(
                    "POST",
                    "/incident/1/" + endpoint,
                    urlencode(dict(token=token, **fields)),
                    {"Origin": origin},
                )
                response = conn.getresponse()
                response.read()
                return response.status

            assert post("investigate") == 303
            assert post("ask", question="Why?") == 403
            assert post("update", action="take", owner="analyst", note="", revision="0") == 303
            assert post("update", action="resolve", owner="lead", note="stale", revision="0") == 409
            conn.request("GET", "/brief/1")
            brief = conn.getresponse().read().decode()
            assert all(
                x in brief for x in ("Candidate explanation", "Depop", "analyst", "53,873,000")
            )
            assert token not in brief and "<form" not in brief
            conn.close()
        finally:
            server.shutdown()
            thread.join()


def test_model_question_only_sends_scoped_evidence(account, monkeypatch):
    payloads = []

    def respond(request, **kwargs):
        packet = json.loads(request.data)
        payloads.append(packet)
        result = {
            "status": "completed",
            "output": [
                {
                    "type": "message",
                    "content": [
                        {
                            "type": "output_text",
                            "text": json.dumps(
                                {"answer": "Review the source.", "citations": ["reference"]}
                            ),
                        }
                    ],
                }
            ],
        }
        return io.BytesIO(json.dumps(result).encode())

    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("PASSPORT_OPENAI_MODEL", "mock")
    monkeypatch.setattr(questions, "urlopen", respond)
    with watch.store(account) as db:
        watch.handoff(db, 1, "take", "private-owner", "private-note")
        questions.answer(db, 1, "Which vintage?")
        assert "reference" in watch.details(db, 1)["answers"][0]["sources"]
    assert not payloads[0]["store"]
    assert "private-owner" not in payloads[0]["input"] and str(account) not in payloads[0]["input"]
