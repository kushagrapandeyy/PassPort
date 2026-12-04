# Passport

Check whether the quarterly fundamentals in your warehouse agree with the filing vintage available at a research cutoff. Give Passport an extract and a dated reference bundle. It returns the rows that need investigation, the reported amounts, the filing accessions and the timing evidence. Use the JSON report in a pipeline or hand an exception to an analyst.

## Install and verify in one command

On macOS or Linux with Python 3.11+, venv and curl:

```sh
curl -fsSL https://raw.githubusercontent.com/kushagrapandeyy/PassPort/dev/install.sh | sh
```

The installer creates a private Python environment, installs the development build, and checks a real Etsy filing revision using packaged data. It prints the verified command path. No account, API key, SEC identity or project setup is needed for this check. To repeat it, run `passport demo` (or `~/.local/bin/passport demo` if that directory is outside your PATH). Installation needs internet access. The demo runs offline.

For source, pinned installs, Windows, Python imports, npm or MCP, see the [installation guide](docs/installation.md).

## Investigate a discrepancy in the browser

```sh
passport demo --incident-account research-demo
passport watch --account research-demo desk
```

Choose a new directory for the demo. Click **Investigate filing** to check the amount against the original filing and look for a disclosure that reconciles the difference. Download a brief or assign, escalate and resolve the incident in the same view. The example works offline. Live investigations use SEC EDGAR. The desk can also look up a ticker’s current instrument and share-class identifiers through OpenFIGI without an API key. Optional model questions use the OpenAI Responses API. [Investigation desk and setup](docs/investigation-desk.md)

## Monitor a desk and take an incident

Run `passport demo --incident-account desk-demo` for an offline replay that leaves an open Etsy discrepancy ready for review. Run `passport watch --account desk-demo review` to open a visual incident review in your browser. Use `passport watch --account desk-demo show 1` for the JSON evidence. For a live account, bookmark tickers once and run the watchlist on an interval. A new discrepancy prompts the operator and gets an incident ID for assignment, escalation and resolution. [Account monitoring walkthrough](docs/account-monitoring.md)

![Browser incident review with reported and warehouse values, owner and filing link](docs/images/incident-review.png)

## Entity verification and push notifications

Search GLEIF from an incident to inspect legal entity candidates and parent records. Configure an ntfy topic to receive new incident and escalation alerts. [Enable both integrations](docs/investigation-desk.md#enable-gleif-and-ntfy)

## Query economic data

With a FRED key in your project’s `.env.local`, run `passport fred UNRATE --limit 3` for recent observations, or add `--as-of YYYY-MM-DD` to select a historical vintage. [FRED setup and revision examples](docs/installation.md#fred-and-alfred-macroeconomic-data)

## Put it in a warehouse job

Export the periods you want checked as a CSV. Give each row a series ID, start date, end date, value and unit. For example:

```csv
series_id,period_start,period_end,value,unit
edgar:ETSY:revenue,2025-07-01,2025-09-30,678026000,USD
```

```sh
passport reconcile warehouse.csv --bundle etsy-latest --fail-on-difference > exceptions.json
```

Use an existing dated bundle or create one with the collection command below. The JSON identifies value and unit differences, missing reference periods and derived quarters needing review. Exit 3 lets a scheduler route completed reports with exceptions to an owner. An inspection bundle retains its declaration status even when every number matches. [Input contract and pipeline use](docs/usage.md#reconcile-a-warehouse-extract) · [Industry research and pilot design](docs/fintech-product-research.md)

## Read your first quarter offline

The checkout includes two small Etsy revenue bundles built from recorded SEC responses. From the repository root:

```sh
passport read examples/etsy/before --period-end 2025-09-30
passport read examples/etsy/before --period-end 2025-09-30 --format md
passport compare examples/etsy/before examples/etsy/after
```

The first command returns JSON for Etsy’s July–September 2025 quarter. The filing reported $678,026,000. Its acceptance time and the research policy’s usable time are separate fields. The unsigned source declaration appears as `BLOCKED` in this inspection copy. The screenshots use jq to select fields from the full JSON output.

![Reading the quarter in the CLI, showing its filing accession, acceptance time and usable time](docs/images/read-quarter.png)

At the later cutoff, a different filing reports $624,153,000 for the same quarter. The comparison marks the $53,873,000 decrease as `VALUE_CHANGED`. Use the filing accessions to investigate the accounting explanation. [Example data and commands](examples/etsy/README.md)

![Comparing saved Etsy bundles in the CLI, showing VALUE_CHANGED and the dollar difference](docs/images/compare-quarter.png)

## Use the same records in Python

```python
from datetime import date
from passport import read_bundle

records = read_bundle("examples/etsy/before", period_end=date(2025, 9, 30))
quarter = records["observations"][0]
print(quarter["value"], quarter["unit"], quarter["vintage_id"])
# 678026000.0 USD 0001370637-25-000100
```

## Collect your own data

Set the identity you intend to send to the SEC. A pull initializes the project, resolves the ticker, records responses and writes a bundle. This command needs network access.

```sh
export PASSPORT_USER_AGENT='Passport (Your Name, you@example.org)'
passport pull ETSY --project research --inspection --out etsy-latest
passport read etsy-latest --limit 3 --format md
```

In Python, use `Project("research").pull("ETSY", inspection=True)` after importing `Project` from `passport`. The returned `Feed` exposes the Parquet and manifest paths and supports `to_dict()` and `to_markdown()`. Choose a fresh output directory for each explicit export.

Coverage includes recognized USD US-GAAP revenue and operating income in 10-Q/10-K filings and amendments. An SEC registration alone does not establish coverage. Use `--article Etsy` to include English Wikipedia daily views. Historical pageview availability is assumed. Local CSV inputs use receipt-time evidence. Declared feeds require human review. [Scope and limitations](LIMITATIONS.md)

## Documentation

| Task | Guide |
| --- | --- |
| Discover command options | `passport --help` or `passport COMMAND --help` |
| Query from the terminal or a notebook | [CLI and Python reference](docs/usage.md) |
| Run a local agent connector | [MCP setup and tool contract](docs/install-and-mcp.md) |
| Ingest CSV or consume Parquet and lineage | [Feed contract](docs/data-feeds.md) |
| Interpret comparison markers | [Revision walkthrough](docs/comparisons.md) |
| Evaluate fit for a team | [Usage audit](docs/usage-audit.md) · [Release status](docs/status.md) |
| Understand the product and design | [Product brief](docs/product.md) · [Architecture](docs/architecture-spec.md) · [Fintech research](docs/fintech-research.md) |
| Contribute and track changes | [Contributing](CONTRIBUTING.md) · [Developer handbook](docs/development.md) · [API guidelines](docs/api-guidelines.md) · [Changelog](CHANGELOG.md) |

Passport is MIT licensed. [License](LICENSE)
