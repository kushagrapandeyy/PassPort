# Passport

Retrieve quarterly SEC financial facts and trace each value to its filing, retrieval receipt and earliest modeled use date. Passport runs locally as a Python library, terminal command or MCP stdio server.

## Install

Download or clone the [source repository](https://github.com/kushagrapandeyy/PassPort), then run these commands from the checkout with Python 3.11+ on macOS or Linux.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
passport --version
```

On Windows, create the environment with `py -3 -m venv .venv` and activate it in PowerShell with `.\.venv\Scripts\Activate.ps1`. For an isolated CLI with uv already installed, use `uv tool install .` from the checkout. For MCP, install `python -m pip install '.[mcp]'` in your environment. Development builds are available from source. Registry publication is pending. [npm and npx installation](docs/npm.md)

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
