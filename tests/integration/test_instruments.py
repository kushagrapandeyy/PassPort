import json
from io import BytesIO

import pytest
from typer.testing import CliRunner

from passport import watch
from passport.cli import app
from passport.connectors.openfigi import candidates
from passport.review import review_page


def test_identifiers_are_on_demand_and_retained(tmp_path, monkeypatch):
    runner = CliRunner()
    account = tmp_path / "desk"
    assert runner.invoke(app, ["demo", "--incident-account", str(account)]).exit_code == 0
    rows = [{"name": "<Issuer>", "figi": f"FIGI{i}"} for i in range(2)]

    class Response(BytesIO):
        status = 200
        headers = {}

    def respond(request, **kwargs):
        assert json.loads(request.data) == [
            {"idType": "TICKER", "idValue": "ETSY", "exchCode": "US", "marketSecDes": "Equity"}
        ]
        return Response(json.dumps([{"data": rows}]).encode())

    monkeypatch.setattr("passport.connectors.http.urlopen", respond)
    result = runner.invoke(app, ["watch", "--account", str(account), "instruments", "1"])
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert len(report["candidates"]) == 2 and report["fetch_id"]
    assert (account / ".passport/raw" / report["sha256"][:2] / report["sha256"]).is_file()
    with watch.store(account) as db:
        case = watch.details(db, 1)
        assert case["status"] == "open" and case["instrument_lookup"] == report
        assert "&lt;Issuer&gt;" in review_page(account, db)


def test_provider_failure_is_distinct_from_no_match():
    assert candidates([{"warning": "No identifier found."}]) == []
    with pytest.raises(ValueError):
        candidates([{"error": "Request failed."}])
