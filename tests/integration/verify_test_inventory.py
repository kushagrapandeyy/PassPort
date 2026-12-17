"""Create synthetic SEC submissions metadata around an explicitly scoped test fixture."""

import json
from datetime import UTC, date, datetime

from passport.store.raw import record_fetch
from passport.verify_inventory import freeze


def declare(db, project, cik, ticker, filings):
    rows = {key: [] for key in ("accessionNumber", "form", "filingDate", "acceptanceDateTime")}
    for acc, form, filed, accepted in filings:
        rows["accessionNumber"].append(acc)
        rows["form"].append(form)
        rows["filingDate"].append(str(filed))
        rows["acceptanceDateTime"].append(accepted.isoformat() if accepted else "")
    cik = f"{int(cik):010d}"
    payload = {"cik": cik, "tickers": [ticker], "filings": {"recent": rows, "files": []}}
    stamp = datetime(2026, 1, 1, tzinfo=UTC)
    record_fetch(
        db,
        project / ".passport/raw",
        body=json.dumps(payload).encode(),
        source_id="sec-edgar",
        url=f"https://data.sec.gov/submissions/CIK{cik}.json",
        requested_at=stamp,
        response_received_at=stamp,
        http_status=200,
        response_headers={},
        client_label="Synthetic inventory fixture",
    )
    return freeze(db, ticker, cik, date(2010, 1, 1), date(2025, 12, 30))
