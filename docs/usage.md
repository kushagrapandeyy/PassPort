# Passport CLI and Python reference

Install the distribution `passport-research` from the checkout. Import `Project` from
`passport`, or run the installed `passport` command. Both interfaces use the same local
DuckDB store and ingestion and export logic. Use one writer per project.

For the three everyday commands, see the [quickstart](../README.md#start-here). For proof, snapshot agreement or a readiness plan, see the [verification contract](ux-contract.md).

## Advanced and automation

| Task | CLI | Python (with `p = Project("research")`) |
| --- | --- | --- |
| Read an existing export offline | `passport read bundle --limit 5` | `read_bundle("bundle", limit=5)` (import from `passport`) |
| Initialize or upgrade storage | `passport init research` | `Project.init("research")` |
| Refresh and export SEC revenue | `passport pull ETSY --project research` | `p.pull("ETSY")` |
| Include article views | Add `--article Etsy` to pull | `p.pull("ETSY", article="Etsy")` |
| Pin historical cutoff | Add `--as-of 2026-01-01T00:00:00Z` | Pass `as_of=datetime(2026, 1, 1, tzinfo=UTC)` |
| Collect SEC only | `passport fetch edgar --project research --ticker ETSY` | `p.fetch_edgar("ETSY")` returns named counts for quarterly rows, derived Q4, joined facts and total facts |
| Collect an explicit pageview range | `passport fetch wikimedia --project research --article Etsy --start 2025-07-01 --end 2025-09-30` | `p.fetch_wikimedia("Etsy", start=date(2025, 7, 1), end=date(2025, 9, 30))` returns a day count |
| Import a CSV snapshot | `passport import-csv sample.csv --source sample-file --project research` | `p.import_csv("sample.csv", source="sample-file")` returns a row count |
| Inspect revisions offline | `passport vintages edgar:ETSY:revenue --period-end 2025-09-30 --project research` | `p.vintages("edgar:ETSY:revenue", period_end=date(2025, 9, 30))` returns chronological named records |
| Export previously collected series | `passport export --project research --series edgar:ETSY:revenue --as-of 2026-01-01T00:00:00Z --out snapshot` | `p.export(["edgar:ETSY:revenue"], as_of=cutoff, out="snapshot")` |
| Check all project declarations | `passport check --project research` | Pull and export evaluate the selected sources automatically. |

Import `UTC`, `date` and `datetime` from Python's `datetime` module for the examples.
Run `passport --help` for discovery and `passport pull --help` for command-specific options.

## Pull defaults and return value

- **Project.** Defaults to the working directory. Pull initializes missing files and preserves existing declarations. Source-specific fetch and import calls expect an initialized project.
- **Identity.** The SEC reader uses `PASSPORT_USER_AGENT` when set, otherwise the project's `client_label`. Include your name or organization and a contact email. Wikimedia uses the project client identity.
- **Selection.** Revenue is the default SEC concept. Use `operating_income` for operating income. The cutoff defaults to the current UTC instant at the start of the pull. Passing an offset-aware cutoff selects rows with `usable_from <= cutoff`. Each pull retrieves current source responses and preserves the receipts. Offline export reuses those receipts.
- **Article.** Supply the exact English Wikipedia article title. Pull refreshes its daily views over the latest eligible SEC fiscal quarter, including Q4 when derived. Export includes all eligible stored periods for both selected series. Use an explicit pageview range when building longer signal histories.
- **Destination.** Pull and Python export allocate a fresh directory under the project's configured storage directory, in `parquet/`. An explicit destination must be new. Success prints one absolute path on CLI pull. In Python, both pull and export return a `Feed` with `directory`, `observations`, `manifest` (all `Path` objects), and integer `row_count`.
- **Review.** Defaults to a declared feed. Missing declarations or reviews block publication. Use `--inspection` or `inspection=True` to produce a clearly labeled inspection copy. A failed collection or export can retain raw receipts or previously completed source ingestions for investigation.

## Format conventions

Use an offset-aware RFC 3339 timestamp such as `2026-01-01T00:00:00Z` on the CLI.
Fiscal periods use calendar dates in `YYYY-MM-DD` format. Receipts and usability
timestamps represent instants. The manifest records the cutoff in UTC. [Timestamp convention](https://www.rfc-editor.org/rfc/rfc3339)

CSV intake uses a UTF-8 header row, commas, and standard double-quote escaping.
The exact header is `series,period_start,period_end,value,unit`. These column names
are Passport's contract. Use a finite numeric value and a consistent unit for each
series. [CSV conventions](https://www.rfc-editor.org/rfc/rfc4180) · [Sample input](../examples/csv_snapshot/sample.csv)

The feed contains typed Apache Parquet tables and a versioned JSON manifest. Read
`observations.parquet` for values and `lineage.parquet` for derived inputs. The manifest
contains row counts, declaration status and SHA-256 hashes. [Parquet format](https://parquet.apache.org/docs/overview/) · [Full bundle contract](data-feeds.md)

## Automation and errors

Use CLI exit status to determine success. Pull sends failure details to stderr and
exits nonzero, including invalid options, unavailable data or a blocked declaration.
In Python, invalid selections and blocked declarations raise `ValueError`. Filesystem
and transport failures can raise `OSError`, and database operations can raise
`duckdb.Error`. A missing period returns an empty list from `Project.vintages`.
A historical pull can include modeled source history. Consumers should inspect
`availability_basis` when assessing whether each observation was knowable at the cutoff.

## Reconcile a warehouse extract

`passport reconcile EXTRACT.csv --bundle BUNDLE` checks each submitted CSV row against a dated snapshot. In Python, call `from passport import reconcile`, then `reconcile("warehouse.csv", "snapshot")`. The check runs locally and reads both inputs without modifying them.

Use the exact header `series_id,period_start,period_end,value,unit`. The first three fields identify a row. Supply fiscal dates, finite unscaled numeric amounts and the same unit convention on both sides. Extracts containing duplicate keys or no rows fail. Use a reference cutoff and accounting scope appropriate to the extract. Unsubmitted periods are outside the check. This version compares the exact decimal representation of the supplied amount with the stored reference number. It has no rounding tolerance, FX conversion, or account mapping.

The JSON includes the extract hash, reference cutoff and declaration status, counts and exceptions. Each exception retains the submitted row and any selected reference row, including its vintage and timing. Reasons are MISSING_REFERENCE, UNIT_MISMATCH, REVIEW_DERIVED or VALUE_MISMATCH. With --fail-on-difference a completed report with exceptions exits 3. Success exits 0, invalid data or I/O errors exit 1, and CLI argument errors exit 2. Gate downstream publication separately on the bundle purpose and declaration status. A match cannot establish source rights.

From the checkout, try the same extract against each cutoff:

```sh
passport reconcile examples/etsy/warehouse.csv --bundle examples/etsy/before
passport reconcile examples/etsy/warehouse.csv --bundle examples/etsy/after --fail-on-difference
```

The first report contains one match. The second returns a value mismatch for the same fiscal quarter and the later filing accession. The ordinary `passport demo` command replays the public Berkshire and Hertz statement examples.
