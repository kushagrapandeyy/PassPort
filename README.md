# Passport

Passport checks a warehouse value against SEC filing evidence at a research cutoff. It returns the exact fiscal interval, statement cell, accession, usable time and signed difference in USD. An incomplete filing inventory or unresolved candidate sends the row to review.

## Install and replay the public examples

From a **committed checkout** on macOS or Linux with Python 3.11+, install the exact revision you inspected. The installer prints the absolute executable path. Installing fetches Python dependencies. Replaying filings works offline with no account, API key or SEC contact.

```sh
sh install.sh "git+file://$(pwd)@$(git rev-parse HEAD)"
passport demo
```

Berkshire’s FY2016 revenue appears unchanged in the next annual filing, then decreases by $8,490 million in the following comparative. Hertz’s amendment repeats its original FY2013 revenue, then a later restatement increases it by $3.1 million. The replay checks the packaged SEC bytes and reads each amount directly from its statement row. Run `passport demo --json` to inspect all six source receipts. [Case studies and source links](docs/public-filing-replay.md) · [Archived example bytes](examples/filing-demo)

This abbreviated Berkshire receipt shows the fields to retain with a discrepancy. The SHA-256 identifies the uncompressed SEC statement.

```json
{
  "accession": "0001193125-19-048926",
  "period_start": "2016-01-01",
  "period_end": "2016-12-31",
  "line_label": "Total revenues",
  "statement_row": 5,
  "statement_column": 5,
  "input_usd": "223604000000",
  "reported_usd": "215114000000",
  "delta_usd": "8490000000",
  "status": "VALUE_MISMATCH",
  "usable_from": "2019-02-26T05:00:00+00:00",
  "sources": {"statement": {"sha256": "12d2791f2216ea49cd15bd264b9c91e25e2d1d6e47c05ef95d530b984bb6dd5b"}}
}
```

## Check your own extract

Prepare a local project with archived filings, an inventory covering the cutoff and a reviewed source declaration. Pass a CSV containing an exact fiscal interval and an amount. The verifier supports annual and quarterly consolidated US-GAAP revenue and operating income in USD, USD thousands or USD millions. Date cutoffs include the entire New York day. Explicit timestamps include the stated instant. [Project setup, input format and Python API](docs/verify.md)

```sh
passport verify fundamentals.csv --project research --as-of 2019-02-26 --format md
```

| Verify exit | Meaning |
| --- | --- |
| 0 | All rows match exactly or at their declared rounding precision. |
| 1 | The project, declaration or source evidence failed a run-level check. |
| 2 | An argument, CSV row or cutoff is invalid. |
| 3 | At least one row differs, has no reference or requires review. Inspect its reason. |

In the original 184-row benchmark, 126 rows produced numeric decisions, 58 went to review and four expanded rows had accession disagreements. The earlier verifier could select an interim observation for Costco’s full-year period without a matching annual column on its face statement. The new selection policy checks the primary statement cell and inventory coverage. The Costco development replay and the public Berkshire/Hertz examples have been seen during development. Human adjudication and a frozen unseen evaluation remain outstanding. There is no tagged release or release CI artifact for this candidate. [Original benchmark](docs/verify-benchmark.md) · [Current benchmark card](docs/verify-benchmark-v1.md) · [Replay the installed distributions](docs/verify-distribution.md) · [Costco decision ledger](benchmarks/verify/v1/decisions/costco.json) · [CI workflow](.github/workflows/verify-benchmark.yml)

## Other local workflows

Use `passport start` to open your local desk. Set up only the capabilities your workspace uses. The SEC watchlist needs an identifying contact. FRED needs its own key. Local file verification needs neither. [Installation and settings](docs/installation.md) · [Monitoring, incidents and handoffs](docs/account-monitoring.md)

| Task | Guide |
| --- | --- |
| Find commands and formats | `passport --help`, `passport COMMAND --help`, [CLI and Python reference](docs/usage.md) |
| Run the read-only verification assistant | [Tool contract and deterministic evaluation](docs/verify-agent-eval.md) |
| Set up MCP | [Installation and tool contract](docs/install-and-mcp.md) |
| Ingest CSV or consume Parquet | [Feed contract](docs/data-feeds.md) |
| Compare saved bundles | [Comparison markers](docs/comparisons.md) |
| Evaluate coverage | [Scope and limitations](LIMITATIONS.md) · [Release status](docs/status.md) |
| Understand the design | [Architecture](docs/architecture-spec.md) · [Product brief](docs/product.md) |
| Contribute | [Contributor guide](CONTRIBUTING.md) · [Development](docs/development.md) · [API guidelines](docs/api-guidelines.md) |

Passport is MIT licensed. [License](LICENSE)
