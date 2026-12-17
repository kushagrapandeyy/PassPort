# Read-only verification assistant demo

The host gives an assistant one operation, `verify_fundamentals`. The verifier determines which filing and statement cell qualify. An explanation adapter can summarize a verified comparison or hand it to a human. This demo explores financial exception handling with public SEC filings. It performs no reconciliation posting, incident closure or live model calls.

## Run the public fixture

From a source checkout with the development environment activated, import the receipt bundle into a **new, disposable** directory. The setup writes the smoke corpus's existing test-only declaration to that directory. The verification command opens the database read-only.

```sh
python examples/verify_agent/prepare.py .context/public-agent-project
python -m passport.verify_tool --project .context/public-agent-project < examples/verify_agent/verify.json
python examples/verify_agent/evaluate.py --project .context/public-agent-project > .context/public-agent-trials.jsonl
```

The request specifies Costco FY2023 revenue of 242,290 USDm. Immediately before October 9, 2024 at 04:00 UTC the reference is accession `0000909832-23-000042`. At that boundary the comparative in `0000909832-24-000049` qualifies. The amount stays at 242,290,000,000 USD. The latter receipt points to row 4, physical column 3 of R3.htm and returns its SHA-256. These coordinates follow the SEC rendered HTML, including the row label cell.

## Connect a host

`python -m passport.verify_tool --project DIR` reads one UTF-8 JSON envelope from stdin and emits one JSON object to stdout. The project and data location belong to the host. For isolated deployment, mount the prepared project and raw receipt files read-only at their original absolute paths and disable outbound networking. The fixture runner checks the project file hashes before and after all trials and disables socket connections and DNS resolution during execution.

This demo uses a standalone JSON command. The general-purpose `passport-mcp` server also offers collection, so keep it outside this demo's registry. In Python, `passport.verify_tool.call(project, request_bytes)` performs the same validated read. The request schema is available from `Call.model_json_schema()`.

```json
{
  "tool": "verify_fundamentals",
  "arguments": {
    "as_of": "2024-10-09T04:00:00Z",
    "rows": [{
      "series_id": "edgar:COST:revenue:annual",
      "period_start": "2022-08-29",
      "period_end": "2023-09-03",
      "value": "242289",
      "unit": "USDm"
    }]
  }
}
```

Specify exactly one of `rows` and `fixture_id`. The supported fixture ID is `cost-fy23-revenue`. The envelope limit is 32 KiB. The tool accepts 1–20 rows, canonical series IDs, explicit fiscal dates, a plain decimal string and USD, USDk or USDm. The optional `rounded_to` is a decimal power of ten in submitted units. Use a date or offset-aware timestamp for `as_of`. Duplicate envelope keys, unexpected fields, paths, commands and unknown tool names fail validation. The verifier compares precise amounts using the same in-memory CSV parser and cutoff policy as the CLI.

## Evidence and handoff

The host binds each call to its request hash, input digest and effective cutoff. It checks the status, signed difference, filing clock, currency-scaled amount and SEC locator before passing a compact result to an explanation adapter. Raw filing text is omitted. Model-facing values and proof IDs are data. The explanation schema requires `disposition`, `request_id`, `proof_ids` and a short `rationale`. The presentation layer checks the echoed result and exact IDs against a private copy. It renders the amounts and citation from the deterministic response and discards untrusted free text.

For a numeric mismatch, inspect the cited fiscal interval, amount and signed delta. For `REVIEW_EVIDENCE`, a human should inspect the archive window and unresolved filings. For `REVIEW_AMBIGUOUS`, inspect the competing cells before choosing a citation. Malformed responses, a changed receipt, nonexistent citations and timeout produce a handoff. The optional responder must report a timeout to the adapter when its own deadline expires. No external responder is configured here.

## Measured scope

The checked-in trial ledger contains **14 public fixture-based scenarios and 70 scripted runs**. Five repetitions per scenario passed the deterministic assertions on the recorded run. The suite checks tool and argument identity, exact citation and amount, signed difference, required abstention, evidence integrity, a single read-only registration and an unchanged project. The ledger includes scenario and policy hashes, effective request context, tool schema, proof IDs and latency. Request IDs are absent for rejected requests.

The cases cover an exact match, equal-dollar comparative with a new accession, signed mismatch, supported rounding, the cutoff boundary, missing evidence, missing cutoff, a wrong user claim, an unsolicited write, a tampered response, unknown proof and timeout. The ambiguous result, instruction-like filing text and explanation faults use deliberately injected stub responses derived from the public fixture. Their trials test handoff behavior independently of real filing ambiguity. The runner uses fixed structured arguments for each prompt. It does not evaluate natural-language tool selection or a language model. No external model trials or human explanation ratings have been run. A later human review can score clarity, actionability and explanation of a changed citation separately (0 or 1 per criterion).

[Case prompts and expected outcomes](../examples/verify_agent/cases.json) · [Observed trial ledger](../examples/verify_agent/stub-trials.jsonl) · [Tool implementation](../src/passport/verify_tool.py) · [Integration checks](../tests/integration/test_verify_tool.py)
