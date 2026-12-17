# Developing Passport

## Set up a worktree

Use Python 3.11 or newer. Node 20+ and npm are needed for launcher development.
Start a topic branch from the shared integration branch. In a fresh clone:

```bash
git fetch origin
git switch -c feat/example origin/dev
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
bash scripts/check.sh
```

On Windows use the environment's Scripts directory for activation and run the
shell check script from Git Bash. The dev extra includes the MCP SDK. Core tests
work offline. Installing dependencies and constructing isolated build environments
can require network access.

## Trace a request through the code

1. The terminal parses options in `src/passport/cli.py`. The stdio adapter in
   `mcp_server.py` exposes the observations tool. Both use `Project` in
   `project.py`. Add business behavior to this shared API so all clients agree.
2. A connector obtains a response or reads a CSV. `store/raw.py` hashes its exact
   bytes and records a separate retrieval event. Parsers can fail after the
   receipt is saved. Check the receipt and response status before retrying.
3. Connectors persist observations with distinct period and availability clocks.
   For Q4, the EDGAR connector also records the annual and year-to-date inputs.
   Update schema initialization and migrations in `store/` together; exercise
   an upgrade of an existing database before relying on a new column.
4. `feed.py` selects one eligible vintage per period, evaluates the source
   declarations, checks clocks and evidence, and publishes a completed directory.
   `render.py` turns its Parquet rows into records or Markdown.
   `comparison.py` compares two completed bundles on series and period.
5. The Node executables in `bin/` bootstrap the packaged Python implementation.
   Their installer diagnostics go to stderr; CLI JSON and MCP protocol stdout must
   remain parseable on the first launch as well as a warm launch.

## Where to change fundamentals verification

| Responsibility | Module | Verification |
| --- | --- | --- |
| Terminal and Python entry points | `cli.py` handles arguments, output format and exit codes. The package exports `verify_rows` from `verify.py`. | Exercise both public interfaces in `tests/integration/test_verify.py`. |
| Collect filing proof | `filing_proof.py` maps accession documents to statement cells, records receipts through the SEC connector and persists candidates in DuckDB. | Replay the pinned statements. Check the accession, context, fiscal period and document hash. |
| Interpret the submitted CSV | `verify_input.py` parses cutoff dates, validates keys and applies exact decimal scaling and rounding. | Run `tests/unit/test_verify_input.py` for timestamps, scale and half-even ties. |
| Select and score a reference | `verify.py` applies the declaration gate and validates eligible evidence in a read-only transaction. | Run `tests/integration/test_verify_edges.py` for vintage ties, derived rows, missing proof and large amounts. |
| Measure coverage | `scripts/replay_verify.py` compares production output with frozen labels under `tests/fixtures/`. | Preserve the original labels and report review outcomes separately. See the [benchmark](verify-benchmark.md). |

## Verification by change type

| Change | Focused check | Evidence reviewers need |
| --- | --- | --- |
| New source or timing rule | Replay a recorded or synthetic response offline | Source URL, retrieval metadata, supported periods, units and timestamp basis |
| Store or migration | Run store and feed integration tests | Upgrade preserves old observations and their references; malformed inputs leave coherent state |
| CLI, Python or MCP contract | Run the corresponding integration tests | Normal entry point, return/exit behavior, example payload, blocked-declaration case |
| npm packaging | Pack, inspect and invoke the archive outside the checkout | Correct file list, working CLI and MCP help, no personal project state |
| Documentation | Execute the example against a fresh project or explicit fixture | Prerequisites, expected result and which steps use the network |

Run `bash scripts/check.sh` with the virtual environment active for the final tree.
It checks Ruff formatting and lint, strict mypy, pytest, and both Python distributions.
The CI workflow also installs the packed npm archive on Linux, macOS and Windows.
Avoid adding live SEC requests to the test suite.

## Verify a production promotion

Fetch before selecting a candidate and use the tested SHA throughout. These commands
assume an authorized maintainer has reviewed the dev changes and its checks.

```bash
git fetch origin
candidate=$(git rev-parse origin/dev)
git merge-base --is-ancestor origin/main "$candidate"
git log --oneline origin/main.."$candidate"
# After checking the candidate and the ancestry result:
git push origin "$candidate:refs/heads/main"
git ls-remote origin refs/heads/dev refs/heads/main
```

A normal push rejects a conflicting update to production. Compare the remote
production SHA with the selected candidate. After promotion, dev can move on to
the next feature. Keep private receipts, signer identities, databases, virtual
environments and generated distributions out of Git. Build distributable archives
from a tagged commit when publishing a package release.
