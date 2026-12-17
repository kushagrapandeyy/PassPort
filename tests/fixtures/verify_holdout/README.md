# Offline holdout replay

The archive contains SEC directory indexes, filing indexes, rendered statements, filing summaries, extracted XBRL instances, submissions and companyconcept responses. Each `receipts.json` entry records the public URL, status, gzip path, SHA-256 of the returned entity and local capture time when available. A 404 records an unavailable companyconcept route. CI reconstructs retrieval events in an empty temporary project. The configured capture timestamps describe receipt of these snapshots. They do not indicate historical retrievability.

```sh
python scripts/replay_verify.py
python scripts/replay_verify.py --complete-keys
python scripts/replay_verify.py --complete-keys --qualified
```

The first run admits 25 labeled filings. The second admits all vintages returned by the pinned companyconcept responses for every submitted fiscal key, including supplementary filing proof for an intervening Costco 10-Q. The third removes both disputed Costco fiscal keys and all eight associated inputs after the complete-key run. Numerical outcomes and evidence coverage vary by issuer and scope. [Full evaluation and release criteria](../../../docs/verify-benchmark.md)

The original labels remain in the adjacent corpus directories. The SHA-256 hashes below cover the JSON serialization of each original `cases` array with sorted keys and compact separators. The archive uses mapping version `sec_consolidated_statement_v1` and the cutoff fixtures use holidays 0.109.

| Original labels | SHA-256 |
| --- | --- |
| Amendment cases | `4a17b31f99acbaf1795cf54b17aa9b466fffb0f3bd22bd10f513ce0205326c03` |
| Consecutive-filing controls | `f664ca5221db09d3a8a9866cc956b2a671f158891689d9256de1cc2a258785bf` |

## Review items

The first run sends 58 of 184 submitted values to review.

| Reason established from filing bytes | Inputs |
| --- | ---: |
| Microsoft uses the statement title “INCOME STATEMENTS”, outside the consolidated title mapping. | 24 |
| The Apple and Costco rendered revenue statements repeat a tag on breakdown lines. A displayed amount in the candidate set disagrees with the dimension-free XBRL fact. | 22 |
| The original and amended CPI statements use operating profit/loss labels outside the supported mappings. | 8 |
| Costco's later quarterly accession contributes an annual observation that lacks an eligible annual statement locator there. | 4 |

The last issue affects Costco consolidated FY2023 revenue and operating income before the 2024 annual comparator. The original paired labels identify the FY2023 10-K. In the 25-filing run, a subsequent Q1 filing wins. In the complete-key replay, a still later Q3 filing wins. It became usable on June 6, 2024. These are two disputed case/cutoff selections among 92 distinct selections. The published qualified denominator excludes all four replay permutations of each affected fiscal key.

The confusion matrix separates review from numeric classifications. For each reported mismatch the runner also checks the accession, signed delta, context, namespace, tag, exact interval, statement URL and hash, row label, fiscal column, and value against the independent labels. The regression test disables outgoing network connections and reproduces the original golden report.
