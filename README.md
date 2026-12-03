# Passport

Passport is a Python library and command-line tool for building point-in-time financial data feeds. Give it a ticker and it retrieves SEC revenue facts, selects eligible filing vintages, and writes a Parquet bundle with the evidence behind each row.

## Install and explore

Download the npm archive, then run it directly from the terminal (Node 20+ and Python 3.11+):

```sh
npx --yes --package=./passport-research-0.1.0-dev.0.tgz -- passport --help
```

For repeated use, install the archive with `npm install -g ./passport-research-0.1.0-dev.0.tgz`. Then run `passport pull --help`, `passport compare --help`, or `passport-mcp --help`. Python-only installation is documented below. This development build is distributed as local archives; registry release is pending.

| What you want to do | Guide |
| --- | --- |
| Install with npm/npx or configure a stdio host | [Terminal installation](docs/npm.md) |
| Fetch a filing or use Passport in a notebook | [CLI and Python reference](docs/usage.md) |
| Pull JSON or Markdown from an MCP client | [MCP setup and tool contract](docs/install-and-mcp.md) |
| Compare filing values and interpret revision markers | [Comparison walkthrough](docs/comparisons.md) |
| Consume Parquet or contribute a connector | [Feed contract](docs/data-feeds.md) · [API guidelines](docs/api-guidelines.md) |
| Understand implemented and planned features | [Release status](docs/status.md) |

## Quick start

Install from this checkout with Python 3.11 or later:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
```

Set your SEC contact identity once in the environment (replace the example), or use an existing project's `client_label`. From the directory where you want to keep the research project, run:

```bash
export PASSPORT_USER_AGENT='Passport/0.1 (Your Name, you@example.org)'
passport pull ETSY --inspection
```

The command creates the project, resolves Etsy's SEC identifier, and prints the completed bundle directory. Add `--article Etsy` to collect Wikipedia pageviews for the latest fiscal quarter available at the cutoff. Use `--as-of 2026-01-01T00:00:00Z` to reproduce the historical selection. Inspection bundles include unsigned-source findings. Once the source declarations and required reviews are complete, use `passport pull ETSY` for a declared feed.

## Markdown, JSON and MCP

Install the optional server with `python -m pip install '.[mcp]'`. Use
`passport pull ETSY --inspection --format md > revenue.md` for a readable table,
or `--format json` for structured records. An MCP host can launch
`passport-mcp --project /absolute/path/to/research` and call the `observations` tool.
See the [installation and MCP guide](docs/install-and-mcp.md) for download options,
host configuration, and an example fiscal-period query.

## Use from Python

```python
from passport import Project

project = Project("research")
feed = project.pull("ETSY", article="Etsy", inspection=True)
print(feed.row_count, feed.observations, feed.manifest)
```

Read `feed.observations` directly with a Parquet reader. Pass the same project directory in both interfaces to share stored evidence. For an existing project, `project.export(["edgar:ETSY:revenue"])` uses local data without fetching.

See the [CLI and Python reference](docs/usage.md) for methods, defaults, errors, and format conventions. The [feed contract](docs/data-feeds.md) details CSV intake, output fields, and the manifest checks for downstream jobs. The [product brief](docs/product.md) and [fintech research](docs/fintech-research.md) describe the intended signal evaluation workflow.

## Implemented foundation

- Installable `src/` package, version command, `python -m passport` entry point.
- Typed local config, unsigned SEC/Wikimedia templates and connector protocol.
- Pydantic passport contracts and one blocking provenance gate (spec section 6.3).
- Versioned DuckDB schema for content, retrievals, passports, series, observations,
  derivation inputs and runs. UTC-aware timestamps preserve actual instants.
- Raw storage deduplicates bytes by SHA-256 while retaining a UUID and timestamps
  for each retrieval. Responses are recorded before parsing, including HTTP errors.
- Offline tests, Ruff, strict mypy, package build, and GitHub Actions.

Raw storage retains selected response headers and discards cookies/authorization.
Callers must provide public request URLs and a client label without secrets.
The raw writer verifies existing bytes before reusing a content path. Filesystem
writes precede the database transaction: interrupted writes may leave orphan blobs;
a filesystem and DuckDB transaction cannot be committed atomically.

## Develop

Use the [developer handbook](docs/development.md) for local setup, the request path, testing and the dev-to-main release workflow.

```bash
bash scripts/check.sh
```

See [CONTRIBUTING.md](CONTRIBUTING.md), the supplied [architecture spec](docs/architecture-spec.md),
and [milestones](docs/roadmap.md). The CI matrix checks Python 3.11, 3.12 and 3.13.
CI uses explicit Python patch versions; dependency ranges are bounded in `pyproject.toml`,
not a reproducible lockfile yet.

## Scope and limits

Passport records declared provenance and enforces review fields. It does not certify
legal use or absence of material non-public information. Human compliance and legal
sign-off remain necessary. See [LIMITATIONS.md](LIMITATIONS.md).

Historical API responses retrieved today do not prove past availability. The planned
SEC policy is `rule_based` and the Wikimedia policy is `assumed`. `verified` timing
will require actual stored retrieval evidence. v0.1 will report descriptive evidence,
not a statistical pass or trading recommendation.

## Related work and source documentation

The initial design reviewed the projects listed in the supplied spec:
[asfiled](https://github.com/paul-weiss/asfiled),
[pitedgar](https://github.com/arielNacamulli/pitedgar),
[valuein](https://github.com/valuein/valuein),
[nowcastkit](https://github.com/rsinon/nowcastkit),
[Consumer-Gig-Nowcast](https://github.com/david984-code/Consumer-Gig-Nowcast),
[backtestlint](https://github.com/TPOALOS/backtestlint),
[respectscraper](https://github.com/Zakhele-TechWannabe/respectscraper), and the
[FISD alternative-data council](https://github.com/siia-fisd/altdata-council).
Passport's intended contribution is a provenance and timing gate before a signal
comparison. No code from these projects is included in this scaffold.

Connector implementation must follow the
[SEC API documentation](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)
and [Wikimedia pageview documentation](https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/reference/page-views.html),
including their linked access policies. Recheck rate limits when building connectors.

## License

MIT; see [LICENSE](LICENSE).
