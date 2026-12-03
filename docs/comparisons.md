# Compare two point-in-time records

To reproduce the Etsy revision, export the same series at two cutoffs from a populated research project. Comparing two local exports keeps the evidence consistent across runs. Use fresh destination directories each time.

```sh
passport fetch edgar --project research --ticker ETSY --concept revenue
passport export --project research --series edgar:ETSY:revenue --as-of 2026-01-01T00:00:00Z --out baseline --inspection
passport export --project research --series edgar:ETSY:revenue --as-of 2026-11-01T00:00:00Z --out later --inspection
passport compare baseline later > changes.json
```

Run `passport init research` and configure the SEC contact before first collection. The comparison itself runs offline. It checks the observations file against each bundle's manifest checksum. Both declaration statuses and purposes travel with the result. Inspection copies remain identifiable.

## Comparison version 1

The matching key is `(series_id, period_start, period_end)`. Rows are sorted by that key. The first argument is the baseline. Each output row contains its key, a marker, the signed numeric delta when units match, and the complete before and after records. An absent side is JSON null. The top-level counts summarize markers.

| Marker | Meaning |
| --- | --- |
| ADDED | A key appears only in the second bundle. |
| REMOVED | A key appears only in the baseline bundle. |
| UNIT_CHANGED | Both sides exist with different units. Delta is null. |
| VALUE_CHANGED | Comparable values differ. Delta equals after minus before. |
| EVIDENCE_CHANGED | Values and units match but the vintage, retrieval or timing evidence changed. |
| UNCHANGED | Values, units and compared evidence fields match. |

Presence markers describe the two selected bundles. Different series selections can produce additions or removals. A numerical change warrants reading both filings to understand changes in accounting scope. For Etsy's quarter ending September 30, 2025, the two cutoffs above give $678,026,000 and $624,153,000, a delta of −$53,873,000.

```python
from passport import compare_bundles

diff = compare_bundles("baseline", "later")
for row in diff["observations"]:
    if row["marker"] == "VALUE_CHANGED":
        print(row["series_id"], row["period_end"], row["delta"])
```

For an individual record directly, add `--format json --period-end 2025-09-30 --limit 1` to `passport pull`. These flags filter the printed document only. The underlying bundle retains the eligible series history. MCP clients can request that same period at both cutoffs with the `observations` tool. The CLI and Python library provide the comparison operation.
