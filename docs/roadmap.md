# Implementation milestones

The original spec is preserved in `architecture-spec.md`. This roadmap records the
implementation boundary, not a claim that the whole spec is built.

1. **Initial scaffold (implemented):** package and CLI, configuration/templates,
   connector protocol, passport schema/gate, versioned DuckDB schema, immutable
   raw response storage, offline tests and CI. Parquet feeds and local CSV receipts are now available.
2. **EDGAR (implemented for USD revenue and operating income on 10-Q/K filings):** declared contact User-Agent; rate-limited retrievals and first recorded
   fixtures; ticker resolution, revenue tag priority, companyconcept/submissions join
   including older submission files, duration filtering, all vintages and Q4 lineage.
3. **Clocks and queries:** ET business-day/holiday policies, timezone edge cases,
   as-of/as-first-reported selection and property tests. Build verified-timing evidence checks.
4. **Wikimedia (daily English article views implemented):** explicit date windows, raw receipts, revision handling and assumed historical timing.
5. **Alignment and origins:** real fiscal periods, partial-window features, purge and eligibility.
6. **Engine:** baseline comparisons, growth losses, block bootstrap, integrity and leakage
   selfcheck. Run gate before integrity and statistics; persist explicit Python overrides.
7. **Reports/example:** HTML/JSON and Etsy, including timing mix and all trials counted.

Set the SEC contact identity before live collection. Review declarations before signal testing.
FRED/ALFRED vintage queries are available separately with a free FRED key; no API keys are required for the first two connectors.

The development branch includes a read-only fundamentals verifier and explicit accession-proof collection. Its measured holdout results and unresolved release criteria are tracked in [the verification benchmark](verify-benchmark.md).
