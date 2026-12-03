# Using Passport as a local research data feed

A data engineer can schedule a single writer to collect public SEC facts, Wikimedia daily
article views and permitted CSV snapshots into one project. A quant can read a completed
export using DuckDB, pandas or a Parquet warehouse loader. A reviewer can inspect the
source declarations, selected vintages and raw evidence. Store the project and bundles
under your organization's file permissions and retention policy. Source YAML may identify
reviewers, and local receipt URLs identify input paths.

## Collect and export

Activate the virtual environment, initialize the project and set its SEC client identity.
Wikimedia requests identify the Passport project, use English Wikipedia, all access modes
and the user agent category. Dates are inclusive. Missing days fail the requested range.
HTTP errors stop collection and keep their raw receipts. Schedule the next attempt according
to the source's rate policy and any Retry-After header.

```bash
passport init research
# Set client_label in research/passport.yaml before contacting the SEC.
passport fetch edgar --project research --ticker ETSY --concept revenue
passport fetch wikimedia --project research --article Etsy --start 2025-07-01 --end 2025-09-30
passport export --project research --as-of 2026-01-01T00:00:00Z \
  --series edgar:ETSY:revenue --series wiki:Etsy --out bundles/etsy-20260101
```

The default export requires complete declarations for every selected source. Complete
them only after reviewing the actual collection and use. For an unsigned research trial,
add `--inspection` and choose a fresh output directory. Inspection bundles retain all
findings and have a distinct purpose. In an automated downstream job accept only
`schema_version == 1`, `purpose == "declared_feed"` and `declaration_status == "PASS"`,
then verify each file against the manifest. A PASS records the outcome of the software’s
declaration rules. Legal permission, signer identity, and investment suitability need
independent review. Checksums can detect corruption; authentication requires a trusted
copy of the manifest.

## Feed in a file

The repository includes a synthetic two-row example and an unsigned source template.
For a real source, use a distinct source ID, describe it accurately in its passport, and
keep the actual receipt timing policy. Each CSV has the exact UTF-8 header
`series,period_start,period_end,value,unit`. Use ISO dates, finite numeric values,
and one row per series and period per file. Give economically different measures or
units separate series names. Input files are read into memory.

```bash
cp examples/csv_snapshot/sample-file.yaml research/passports/sample-file.yaml
passport import-csv examples/csv_snapshot/sample.csv --source sample-file --project research
```

Export `csv:sample-file:activity` with a cutoff at or after the import. Every receipt
adds a vintage, including repeat imports. A failed parse keeps its receipt and rolls
back all observations from that import. CSV timing is verified **from local receipt**.
The period written in the file cannot backdate availability.

## Bundle contract v1

| File | Contents |
| --- | --- |
| observations.parquet | One eligible row per series and period at the inclusive cutoff. Fields include period dates, numeric value, unit, vintage, both clocks, timing policy and basis, derived flag, source ID, URL, retrieval timestamp, fetch ID and raw SHA-256. |
| lineage.parquet | Input series, dates, vintage, role, value, usability, provenance and hash for each selected derived row. |
| Source YAML files | Snapshots of the local declarations used when generating this bundle. |
| manifest.json | Schema and software versions, UTC cutoff, creation time, purpose, declaration status and findings, counts by series and timing basis, file checksums. |

A fresh output directory is published after all checks succeed. Each requested series
must have eligible data. The local project retains raw bytes. The historical cutoff
applies to modeled usability. EDGAR uses a business-day rule, and the first historical
Wikimedia observation uses D+2. A later changed pageview count first becomes eligible
at the later of receipt and D+2. Inspect the timing basis before using a feed in a backtest.

## Query the two series

Run from the workspace with the included live inspection bundle, or substitute your own path.

```python
import duckdb

print(
    duckdb.sql("""
    SELECT series_id, unit, count(*) AS rows, sum(value) AS quarter_total
    FROM read_parquet('.context/etsy-feed/observations.parquet')
    WHERE period_start >= DATE '2025-07-01' AND period_end <= DATE '2025-09-30'
    GROUP BY series_id, unit ORDER BY series_id
""").fetchall()
)
```

This January 2026 cutoff selects one Q3 2025 revenue observation of $678,026,000
and 92 daily article observations totaling 76,846 views. The API returned the pageview
history in December 2026. This query demonstrates data delivery and vintage selection.
Testing forecast performance requires earlier origins, eligible training periods and a baseline.

The local writer upgrades a v1 DuckDB store transactionally on first open to support
file receipts without inventing an HTTP status. Back up persistent project data before
upgrading. Use a single writer per project and deliver completed bundles to concurrent readers.
