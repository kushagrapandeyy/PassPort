"""Walk six archived public statement cells and their filing acceptance records."""

import gzip
import hashlib
import json
from datetime import UTC, date, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Any

from lxml import html

from passport.connectors.edgar import ET, usable_time
from passport.filing_proof import statement_rows
from passport.verify_input import score
from passport.verify_selection import select


def replay(directory: Path | None = None) -> dict[str, Any]:
    if directory is None:
        directory = Path(str(files("passport").joinpath("filing_demo")))
        if not directory.is_dir():
            directory = Path(__file__).resolve().parents[2] / "examples" / "filing-demo"
    receipts = []
    for entry in json.loads((directory / "receipts.json").read_text()):
        bodies = {}
        for role, receipt in entry["sources"].items():
            body = gzip.decompress((directory / receipt["path"]).read_bytes())
            if hashlib.sha256(body).hexdigest() != receipt["sha256"]:
                raise ValueError(f"Invalid {role} bytes for {entry['accession']}")
            bodies[role] = body
        index: Any = html.fromstring(bodies["index"])
        times = index.xpath("//div[text()='Accepted']/following-sibling::div[1]/text()")
        if len(times) != 1:
            raise ValueError("Missing unique SEC acceptance timestamp")
        accepted = datetime.fromisoformat(times[0]).replace(tzinfo=ET).astimezone(UTC)
        end = date.fromisoformat(entry["period_end"])
        cells = [
            cell
            for cell in statement_rows(bodies["statement"], "revenue")
            if cell["end"] == end and cell["span"].lower() == "12 months ended"
        ]
        if len(cells) != 1:
            raise ValueError(f"Missing unique annual revenue cell for {entry['accession']}")
        cell = cells[0]
        receipts.append(
            {
                **entry,
                **score(Decimal(entry["input_usd"]), "USD", None, cell["display_usd"]),
                "reported_usd": format(cell["display_usd"], "f"),
                "statement_title": cell["title"],
                "statement_row": cell["row"],
                "statement_column": cell["column"],
                "line_label": cell["label"],
                "display": cell["display"],
                "display_scale": cell["display_scale"],
                "fiscal_column": cell["fiscal_column"],
                "accepted_at": accepted.isoformat(),
                "usable_from": usable_time(end, accepted).astimezone(UTC).isoformat(),
            }
        )
    review = select([], complete=False)
    return {
        "scope": "Selected historical statement cells; development examples",
        "receipts": receipts,
        "inventory_check": {
            "status": review.reason,
            "reference": review.reference,
            "reason": "The six selected filings do not declare complete coverage.",
        },
    }


def render(report: dict[str, Any]) -> str:
    lines = [report["scope"]]
    previous = None
    for item in report["receipts"]:
        if previous is None or previous["issuer"] != item["issuer"]:
            lines.append(
                f"\n{item['issuer']} · {item['period_start']} through {item['period_end']}"
            )
        delta = Decimal(item["delta_usd"])
        lines.append(
            f"  {item['usable_from']}  {item['accession']}  {item['display']} USDm"
            f"  {item['status']}  submitted − filed {delta:+,f} USD"
        )
        if (
            previous
            and previous["issuer"] == item["issuer"]
            and previous["reported_usd"] == item["reported_usd"]
            and previous["accession"] != item["accession"]
        ):
            lines.append("  New filing, same reported amount.")
        if item["status"] == "VALUE_MISMATCH":
            lines.append(
                f"  {item['statement_title']} · {item['line_label']}"
                f" · row {item['statement_row']}, column {item['statement_column']}."
            )
        previous = item
    gate = report["inventory_check"]
    lines.extend(
        [
            "",
            f"Archive verdict: {gate['status']}. {gate['reason']}",
            "Inspect these source receipts with passport demo --format json.",
            "Check your file: passport verify INPUT.csv --project DIR --as-of YYYY-MM-DD --dry-run",
        ]
    )
    return "\n".join(lines)
