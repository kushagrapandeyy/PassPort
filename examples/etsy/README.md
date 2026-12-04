# Two vintages of Etsy revenue

These inspection bundles contain 47 and 51 quarterly periods from the same local collection of SEC companyconcept and submissions responses. The cutoffs are January 1 and November 1, 2026 at 00:00 UTC. The receipts were collected later. The SEC policy models when a filing could be used. These bundles carry observation hashes, source references and Q4 lineage. The full collection database and raw HTTP bodies stay in the collecting project.

From the checkout, reproduce the README screenshots with Passport and jq:

```sh
passport read examples/etsy/before --period-end 2025-09-30 |
  jq '.declaration_status, (.observations[] |
    {period_end, value, unit, vintage_id, observed_at, usable_from})'

passport compare examples/etsy/before examples/etsy/after |
  jq '.observations[] | select(.period_end == "2025-09-30") |
    {marker, before: .before.value, after: .after.value, delta}'
```

The comparison matches the fiscal period across bundles. For Q3 the values come directly from two different filing accessions. Derived Q4 rows require an additional accounting-basis check across their annual and nine-month parents. [Usage audit](../../docs/usage-audit.md)

The demo also includes the SEC-extracted XBRL instance for accession 0001370637-26-000092. The compressed file preserves the document bytes. The adjacent filing.json records the source URL, actual retrieval timestamp and SHA-256 of the uncompressed bytes. Investigation replays those bytes and checks the issuer, context, period and USD unit. The later retrieval is distinct from the original filing time and modeled usable time.
