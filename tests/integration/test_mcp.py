import asyncio
import json
import os
import sys
from datetime import UTC, datetime

import duckdb
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from typer.testing import CliRunner

from passport import Project
from passport.cli import app
from passport.connectors.edgar import Fact, persist
from passport.store.raw import record_fetch


def test_stdio_and_cli_deliver_the_same_evidence(tmp_path, monkeypatch):
    project = Project.init(tmp_path)
    storage = tmp_path / ".passport"
    now = datetime(2026, 1, 5, tzinfo=UTC)
    with duckdb.connect(str(storage / "passport.duckdb")) as db:
        event = record_fetch(
            db,
            storage / "raw",
            body=b"fixture",
            source_id="sec-edgar",
            url="https://example.org/facts",
            requested_at=now,
            response_received_at=now,
            http_status=200,
            response_headers={},
            client_label="test",
        )
        from datetime import date

        fact = Fact(
            date(2025, 7, 1),
            date(2025, 9, 30),
            "fixture",
            123.0,
            "quarterly",
            now,
            now,
            False,
            event,
        )
        persist(db, "edgar:ETSY:revenue", (tmp_path / "passports/edgar.yaml").read_text(), [fact])
    monkeypatch.setattr(Project, "fetch_edgar", lambda *a, **kw: None)
    base = ["pull", "ETSY", "--inspection", "--project", str(tmp_path), "--as-of", now.isoformat()]
    cli = CliRunner()
    result = cli.invoke(app, [*base, "--format", "json"])
    assert result.exit_code == 0, result.output
    expected = json.loads(result.stdout)
    assert expected["observations"][0]["value"] == 123
    assert expected["declaration_status"] == "BLOCKED"
    assert "| fixture |" in cli.invoke(app, [*base, "--format", "md"]).stdout
    assert project.export(["edgar:ETSY:revenue"], as_of=now, inspection=True).to_dict() == expected

    async def check():
        args = StdioServerParameters(
            command=sys.executable,
            args=["-m", "passport.mcp_server", "--project", str(tmp_path), "--inspection"],
            env=dict(os.environ),
        )
        async with stdio_client(args) as (read, write), ClientSession(read, write) as client:
            await client.initialize()
            assert "observations" in [t.name for t in (await client.list_tools()).tools]
            query = {"ticker": "etsy", "as_of": now.isoformat()}
            reply = await client.call_tool("observations", query)
            assert not reply.isError
            assert reply.structuredContent == expected
            md = await client.call_tool("observations", {**query, "format": "md"})
            assert "fixture" in md.content[0].text
            assert (await client.call_tool("observations", {**query, "limit": 101})).isError

    asyncio.run(check())
