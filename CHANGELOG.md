# Changelog

## Unreleased

- Verify a fundamentals CSV at a research cutoff using `passport verify` or `passport.verify_rows`. Numeric discrepancies cite filing evidence. Unresolved rows go to review. [Developer preview and benchmark](docs/verify-benchmark.md)
- Open a persistent local desk with `passport start`. Try an offline practice incident or configure each data and notification service independently.

- Look up GLEIF legal entities and parent relationships from an incident. Enable per-account ntfy delivery with durable retry for opened and escalated incidents.

- Query FRED series by historical vintage using a project-local API key and retain credential-free retrieval evidence.

- Look up current listed equity identifiers from an incident using OpenFIGI. The desk, CLI and brief retain the query and candidates for review.

- Investigate a filing discrepancy in the local browser desk, export a cited brief, record handoffs and optionally ask model-assisted questions about the selected evidence.

- Bookmark companies per local account, run recurring batch checks, and take, escalate or resolve incidents with a retained evidence trail.

- Install and verify the CLI with one shell command. Run `passport demo` offline from the installed package.
- Reconcile a warehouse CSV against a dated bundle using `passport reconcile` or the public Python function. Route exceptions with `--fail-on-difference`.

- Read an existing export offline with `passport read BUNDLE` or `passport.read_bundle(path)`. Both return the selected observations and declaration status and check the observation file against the manifest.
- Run `passport export` with the current UTC cutoff by omitting `--as-of`. Existing explicitly dated exports keep their selection behavior.
- Reproduce the filing revision walkthrough from two bundled Etsy snapshots and compare the CLI output with screenshots.

## Development baseline · 0.1.0.dev0

The source distribution includes local SEC, Wikimedia and CSV intake, point-in-time Parquet exports, filing vintage comparisons and an optional MCP stdio server. See the [status matrix](docs/status.md) for supported data and review boundaries.

### Unreleased verification benchmark

- Freeze an issuer's local submissions and filing receipts with `passport freeze-inventory`. Verification ranks usable candidates by exact consolidated statement proof and returns review when a more recent candidate remains unresolved.
- Replay Berkshire and Hertz filing citations with `passport demo`. Use `passport demo --json` for the exact amounts, clocks and receipt hashes.
- The development benchmark reproduces the Costco cutoff change with six disputed inputs. Human adjudication and an unseen final run remain pending.
