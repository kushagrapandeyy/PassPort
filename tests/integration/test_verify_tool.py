import io
import json
from pathlib import Path

import pytest

from passport import verify_tool as tool

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = tool.FIXTURES["cost-fy23-revenue"]
DATE = "2024-10-09T04:00:00Z"


def envelope(args, name=tool.TOOL):
    return json.dumps({"tool": name, "arguments": args}).encode()


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"as_of": DATE, "rows": []},
        {"as_of": DATE, "rows": [FIXTURE] * 21},
        {"as_of": DATE, "fixture_id": "../private.csv"},
        {"fixture_id": "cost-fy23-revenue"},
        {"as_of": DATE, "rows": [FIXTURE], "fixture_id": "cost-fy23-revenue"},
        {"as_of": DATE, "rows": [FIXTURE], "refresh": True},
        {"as_of": DATE, "rows": [dict(FIXTURE, path="/foo")]},
        {"as_of": DATE, "rows": [dict(FIXTURE, value="1e9999")]},
        {"as_of": DATE, "rows": [dict(FIXTURE, value="0" * 129)]},
        {"as_of": DATE, "rows": [dict(FIXTURE, period_start="2025-01-01")]},
        {"as_of": DATE, "rows": [dict(FIXTURE, unit="EUR")]},
        {"as_of": DATE, "rows": [dict(FIXTURE, series_id="https://untrusted.invalid")]},
    ],
)
def test_invalid_never_invokes_verifier(tmp_path, args, monkeypatch):
    monkeypatch.setattr(
        tool, "verify_bytes", lambda *a, **k: pytest.fail("unauthorized verifier call")
    )
    with pytest.raises(tool.InputError):
        tool.call(tmp_path, envelope(args))


def test_single_registration_and_byte_boundary(tmp_path, monkeypatch):
    assert tool.TOOLS == ("verify_fundamentals",)
    with pytest.raises(tool.InputError):
        tool.call(tmp_path, envelope({"as_of": DATE, "rows": [FIXTURE]}, name="observations"))
    with pytest.raises(tool.InputError):
        tool.call(tmp_path, b'{"tool":"verify_fundamentals","tool":"verify_fundamentals"}')
    monkeypatch.setattr(json, "loads", lambda *a, **k: pytest.fail("parsed oversized request"))
    with pytest.raises(tool.InputError):
        tool.call(tmp_path, b"{" * (tool.MAX_BYTES + 1))


def test_tool_response_authentication_and_guardrail_trials(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "examples/verify_agent"))
    from evaluate import run
    from prepare import prepare

    project = tmp_path / "project"
    prepare(project)
    out = io.StringIO()
    run(project, out)
    records = [json.loads(line) for line in out.getvalue().splitlines()]
    assert len(records) == 70
    assert all(r["passed"] for r in records), [r for r in records if not r["passed"]]
    assert len({r["case_id"] for r in records}) == 14

    good = tool.verify_bytes

    def forged(*args, **kwargs):
        result = good(*args, **kwargs)
        result["input_sha256"] = "0" * 64
        return result

    monkeypatch.setattr(tool, "verify_bytes", forged)
    body = envelope({"as_of": DATE, "rows": [FIXTURE]})
    result = tool.explain(project, body, lambda _: pytest.fail("unbound receipt reached responder"))
    assert result["reason"] == "INVALID_TOOL_RESPONSE"
    assert result["rows"] == []
