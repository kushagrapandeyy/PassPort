"""Local stdio MCP adapter. Install passport-research[mcp] to run it."""

import argparse
import json
from datetime import date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from passport.project import Project
from passport.render import markdown

if TYPE_CHECKING:
    from mcp.server.fastmcp import FastMCP


def server(project: Project, inspection: bool) -> "FastMCP":
    from mcp.server.fastmcp import FastMCP
    from mcp.types import CallToolResult, TextContent

    app = FastMCP("Passport")

    @app.tool()
    def observations(
        ticker: str,
        concept: Literal["revenue", "operating_income"] = "revenue",
        as_of: datetime | None = None,
        period_end: date | None = None,
        format: Literal["json", "md"] = "json",
        limit: int = 20,
        refresh: bool = False,
    ) -> CallToolResult:
        """Read point-in-time SEC observations. Set refresh=true to collect current SEC responses.
        period_end filters fiscal periods; as_of is an offset-aware availability cutoff.
        Returns newest periods first, with matched and returned counts. Uses the host's project.
        """
        import re

        symbol = ticker.strip().upper()
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9.-]{0,19}", symbol):
            raise ValueError("Invalid ticker symbol")
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        feed = (
            project.pull(symbol, concept=concept, as_of=as_of, inspection=inspection)
            if refresh
            else project.export([f"edgar:{symbol}:{concept}"], as_of=as_of, inspection=inspection)
        )
        data = feed.to_dict(period_end=period_end, limit=limit)
        result = json.dumps(data, allow_nan=False) if format == "json" else markdown(data)
        return CallToolResult(
            content=[TextContent(type="text", text=result)],
            structuredContent=data if format == "json" else None,
        )

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve Passport tools over MCP stdio.")
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument(
        "--inspection",
        action="store_true",
        help="Allow labeled inspection copies with incomplete declarations.",
    )
    args = parser.parse_args()
    try:
        app = server(Project(args.project), args.inspection)
    except ModuleNotFoundError as exc:
        if exc.name == "mcp":
            parser.exit(2, "Install the MCP extra: python -m pip install '.[mcp]'\n")
        raise
    app.run(transport="stdio")


if __name__ == "__main__":
    main()
