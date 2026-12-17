# Costco FY2023 filing selection

## Baseline reproduced before editing production code

Local checkout `37b962c4de1339664ccbc80281814d70bc93546b` on `dev`. The editable development install succeeded. `bash scripts/check.sh` passed Ruff, formatting, strict mypy and 342 tests; wheel and sdist built.

| Replay flags | Inputs | Numeric | Reviews | Accession disagreements | Stdout SHA-256 |
| --- | ---: | ---: | ---: | ---: | --- |
| `(none)` | 184 | 126 | 58 | 4 | `21a1ddaf4c303aa8c90dec98fe1f289a99c6234c5872b08cce916e93d584e558` |
| `--complete-keys` | 184 | 126 | 58 | 4 | `e3d29954cfab9c1ac20e205fbc6419548e0dddf8fd9f4183b9dec72cee3edc40` |
| `--complete-keys --qualified` | 176 | 124 | 52 | 0 | `7daa91943beba47381e32b7edad309a143f903170c3755f1e00cefe72ce5236d` |

Each stdout is byte-identical to its corresponding checked-in JSON in [the v0 archive](../../tests/fixtures/verify_holdout/). Reproduce with `python scripts/replay_verify.py` and the flags above. The original denominator is 184. The 176-row result excludes both disputed fiscal keys and serves only as a diagnostic.

All eight previously observed issuers are development data for v1. The new thresholds and split rules were recorded before changing the mapping. Policy SHA-256: `499e3c089c8aab9c8d3098f80cac26a8f9ef153cee66e8d3357c20dd36b5b8b5`.

## Decision recorded before changing selection

Two software reviewers independently inspected the filing indexes, summaries, rendered primary statements and instance contexts for the five periodic filings in the declared window. A third check used the SEC income statement's duration headings. The three quarterlies reproduce both annual values in dimension-free XBRL contexts, but none of their primary income statement columns covers Aug 29, 2022 through Sep 3, 2023. Exclude these candidates for that exact annual key. A missing document would instead require review.

The FY2023 10-K supplies consolidated revenue of $242,290 million and operating income of $8,114 million before Oct 9, 2024, 00:00 New York (04:00 UTC). At that instant and immediately afterwards, the FY2024 10-K supplies the same figures in its comparative column. The new citation matters despite a zero dollar delta. The maintainer owns human label review. Their verdict is pending. [Candidate decisions and inventory](../../benchmarks/verify/v1/decisions/costco.json)

## Development mapping check

The v0 run recorded 58 `REVIEW_EVIDENCE` rows. Re-reading the primary cell in each *expected accession* with the v2 mapping and the supplemental Microsoft captures reproduced the labeled USD amount in 58 expanded rows. Microsoft supplied 24, Costco 14, Apple 12 and CPI Aerostructures 8. The check required corroboration for the exact duration and one numeric cell position. Because it was handed the expected accession, it measures cell extraction only. Selecting a winner across all filings is exercised separately in the Costco replay. Human adjudication and the new final split remain open.

Kushagra Pandey accepted development label review and chose to leave final-split custody unassigned. The development reviewers can begin immediately with the two Costco comparisons. The final split has no custodian or confirmed events. Code changes informed by this review count as development tuning.
