# Technical replay of the first-use tasks

These observations come from automated executions on macOS arm64, with a separate installed environment for each revision. Both used the same public filing project, CSV and bundles. Each command ran outside the checkout with stdin closed and OS-level network denial. File hashes in the operator directory and the project matched before and after the CLI probe. No human completion times or comprehension scores were collected.

| Public task | Installed baseline at `06c2e0a` | Candidate |
| --- | --- | --- |
| Find the first action | Root help listed the command catalog. No arguments printed help and exited 2. | Help groups demo, verify and start before advanced commands. No arguments still prints help and exits 2. |
| Explain equal-dollar filing succession | Filing JSON showed the FY2023 accession before the cutoff and the FY2024 accession at the cutoff. | Same proof JSON for both instants. The public demo also explains a changed filing with an unchanged amount. |
| Check readiness before using the verifier | `verify --dry-run` exited 2 on stderr. Ordinary proof on the unsigned fixture exited 1 with zero scored rows. | Preflight passed on the prepared archive. The unsigned fixture returned `needs_preparation` with source-owner guidance. The prepared store without a frozen inventory returned `needs_preparation` with an issuer-specific check. Both preflights exited 3. |
| Match an inspection snapshot | `reconcile` returned one match, with inspection purpose and blocked declaration status. It exited 0 on a later snapshot with a discrepancy unless asked to fail on differences. | Legacy reconcile is byte-identical on both bundles. The explicit snapshot facade retains the inspection purpose and exits 0 on agreement or 3 on the later discrepancy. |
| Retrieve archived statement receipts | `demo --json` produced six receipts. | The compatible flag returns identical JSON. The formatted demo reports Berkshire's +8,490,000,000 USD and Hertz's −3,100,000 USD. |
| Navigate without a mouse | No baseline keyboard timing was collected. | A headless browser used Tab, Enter and typed values to replay the public filings and reach a ready historical preflight. The isolated account remained empty and the project hashes stayed unchanged. |

The side-by-side probes cannot establish that analysts understand the distinction between a review and a mismatch. The [human pilot](README.md) measures that separately.
