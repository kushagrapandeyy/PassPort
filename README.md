# Passport

A Python library and CLI for evaluating alternative-data signals with declared
provenance, point-in-time data and out-of-sample comparisons.

Read the [product brief](docs/product.md) for the intended user experience and release criteria, and the [fintech research](docs/fintech-research.md) for comparable tools and pilot use cases.

**Current stage.** Initialize a project, fetch SEC financial facts, inspect their filing
vintages offline, and check provenance declarations. The research engine and Wikimedia
connector are planned in the [roadmap](docs/roadmap.md).

After initializing a project and setting its contact User-Agent, run:

```bash
passport fetch edgar --project ./research --ticker ETSY --concept revenue
passport vintages edgar:ETSY:revenue --project ./research --period-end 2025-09-30
```

The December 2026 Etsy retrieval matched acceptance times for all 129 retained source
facts. The September 2025 quarter has two revenue values in successive filings.
The CLI prints the accession, clocks and raw fetch ID for each. The Q3 2026 value
of $692.469 million matches the [filed income statement](https://www.sec.gov/Archives/edgar/data/1370637/000137063726000092/etsy-20260930.htm).
Timing uses observed US federal holidays and weekends. Derived Q4 values subtract
nine-month year-to-date revenue from the annual total. Filings can change accounting
scope, so inspect both inputs before comparing derived values across vintages.

## Start locally

Requires Python 3.11 or later. The distribution is named `passport-research`; the
Python import and CLI are `passport`. Nothing has been published to PyPI.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
passport --help
passport init ./research
passport check --project ./research
```

The last command intentionally exits with status 1: generated passports are unsigned,
with `mnpi_risk: unknown`. Edit `research/passport.yaml` to set `client_label` to your
name and contact email before future network use. Complete source declarations in
`research/passports/`; sources with review triggers also require a separate reviewer.
SEC's license field is deliberately unset for human review, not invented by the template.
No API calls occur during initialization or validation. No keys or paid datasets are needed
for the planned SEC and Wikimedia connectors.

`init` preserves existing config and templates on repeated runs. Paths in `data_dir`
are resolved relative to the project. Generated state lives in `.passport/`: a DuckDB
database, content-addressed raw bytes, and a directory reserved for Parquet exports.
Parquet writing is not implemented in this milestone. Exclude this directory from
version control in your research project. Keep completed passport declarations in version control.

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
