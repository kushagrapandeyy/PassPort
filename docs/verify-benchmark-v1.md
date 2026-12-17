# Version 1 fundamentals benchmark

**The release gate is open.** The development smoke covers one Costco filing event, two exact annual fiscal keys and six cutoff-specific inputs. Two software reviewers agreed on the source cells. The six labels remain disputed pending human review. Gradeable numeric inputs, adjudicated selections and final-split events therefore each have a denominator of zero. Release accuracy and recall are undefined. The older six-issuer replay remains available at its original code revision. [Costco decision](decisions/0001-costco-vintage.md) · [Frozen development corpus](../benchmarks/verify/v1/smoke/manifest.json) · [Historical replay](verify-benchmark.md)

## Offline replay

From the checkout with the development environment active, run the following commands. Use a fresh output directory. The validator checks schemas, source and file hashes, event counts, fiscal keys, joins and filing clocks. The runtime imports the public bytes and their recorded capture times into a temporary project with the deliberately synthetic fixture declaration. Verification blocks Python socket connections and reads the archive twice. The judge compares the returned selections and rows with the separate gold records.

```sh
source .venv/bin/activate
python scripts/benchmark_verify.py --corpus benchmarks/verify/v1/smoke --validate-only
python scripts/benchmark_verify.py --corpus benchmarks/verify/v1/smoke --split dev --output-dir .context/verify-v1-replay --performance --check
```

| Exit | Meaning |
| --- | --- |
| 0 | Validation succeeded, a diagnostic run completed, or every gate requested by `--check` passed |
| 1 | The judge emitted a report and one or more gates failed |
| 2 | Invalid corpus, command or runner input |

The command above should exit **1**. At the instant before October 9, 2024 at 04:00 UTC, Passport returned the 2023 annual filing for both inputs. At that instant and one microsecond later it returned the 2024 annual comparative. All six returned amounts matched the submissions. Counting these unadjudicated outputs as six correct decisions would invent a release result. [Stable replay rows](../benchmarks/verify/v1/results/dev-smoke/rows.jsonl) · [Scored gates](../benchmarks/verify/v1/results/dev-smoke/gates.json)

Within the same accession inventory, the cutoff-eligible API-only baseline selected the June 2024 quarterly filing before the boundary. The latest-capture baseline selected the October 2024 annual filing even before it became usable. Both returned the same dollars as the submissions. The scorer gives neither baseline credit for filing-cell proof. [Baseline outputs](../benchmarks/verify/v1/results/dev-smoke/report.json)

## Interpreting outputs

- `rows.jsonl` preserves each expanded replay with its returned evidence. Headline coverage counts identical submitted inputs once. `selections.jsonl` groups the adjudicated selection independently of dollars. A changed selection or trace between input variants fails the gate.
- `report.json` includes gradeable and all-input coverage, proof completeness, binary confusion, exact status errors, recall over all actual gold mismatches, per-slice counts, API-only baselines and issuer-cluster coverage intervals when the sample supports them.
- `gates.json` applies the preregistered thresholds and corpus quotas. A disputed input supplies diagnostic output only. A missing numeric decision on a gradeable mismatch remains in the recall denominator.
- `environment.json` records the installed distribution versions, local paths and measured latency separately from the canonical results. The optional performance smoke measures 1, 100 and 1,000 distinct keys. Each batch contains one archive-backed key and additional synthetic absent keys. Timings cover a fresh interpreter's first request and its repeated request. The runner reports peak process RSS on supported hosts.
- `errors.jsonl` retains scoring and infrastructure errors. `benchmark-card.md`, `manifest.json` and `SHA256SUMS` summarize the run and identify its bytes. The portable example retains the stable outputs. Run locally to generate the machine envelope.

The policy calls for 60 events across at least 20 issuers, including a final split of at least 30 events from ten unseen issuers and twelve real mandatory-review cases. These requirements still need source collection, independent human adjudication and a frozen release candidate. The smoke runner currently accepts one inventory window per ticker per materialization. [Scoring policy](../benchmarks/verify/v1/policy.json)

For an isolated replay from the wheel and source archive, use the [distribution recipe](verify-distribution.md). To begin development adjudication, use the [blank source transcription packet](../benchmarks/verify/v1/review/README.md).
