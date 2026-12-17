# Choosing the evidence for a check

| User job | Command | What a result establishes |
| --- | --- | --- |
| Learn from a filing | `passport demo` | Six packaged statement cells illustrate a new citation with the same value and two later changes. The sequence is an incomplete filing inventory. |
| Check a historical claim | `passport verify FILE --project DIR --as-of CUTOFF` | A numeric outcome requires a usable, proven consolidated cell for the exact interval in the declared local archive. The signed difference is submitted USD minus reported USD. |
| Check snapshot agreement | `passport verify FILE --bundle DIR` | Each submitted key is compared in its supplied unit with one saved snapshot at its recorded cutoff. Its original purpose and declaration status travel with the result. |
| See what changed between snapshots | `passport compare BEFORE AFTER` | The signed change is later minus earlier. Equal amounts can receive the marker `EVIDENCE_CHANGED` when a filing, receipt or timing field changes. |
| Prepare or investigate evidence | `passport start` | Opens the existing loopback desk for the selected account. The account stores watch and review state. A filing check takes an explicitly chosen project. |

## Machine interface

At baseline `06c2e0a`, filing verification required a cutoff, defaulted to the current directory and emitted version 1 JSON. Snapshot checks used `reconcile`. Readiness inspection required several commands. The interface update adds an explicit bundle mode, a preflight for each mode, and `demo --format text|json`. Existing Python entry points, including `verify_rows(extract, *, project=".", as_of=...)`, and existing automation commands retain their calls.

- **Filing proof** uses `verification_version: 1`. First check `run_status` and `counts.checked`. A blocked or invalid run scores zero rows. For completed runs, inspect individual outcomes. `MATCH_EXACT`, `MATCH_ROUNDED` and `VALUE_MISMATCH` carry proved amounts. A review needs its reason and supporting trace. Only use a reference or delta when the row actually contains one.
- **Snapshot comparison** emits `schema_version: 1`, `kind: "snapshot_comparison"` and `mode: "bundle"`. Read `run_status`, then `counts.checked`, `counts.matched` and `counts.exceptions`. The resolved `bundle` path, recorded `as_of`, `purpose`, `declaration_status` and `bundle_sha256` (SHA-256 of manifest bytes) identify the snapshot. Completed runs include `extract_sha256` and carry the original reconciliation exceptions. A missing key, different unit or derived row calls for review. This comparison neither scales currencies nor establishes a primary statement cell.
- **Preflight** adds `--dry-run` to either mode and returns `kind: "verification_plan"`. Version 1 includes `mode`, `state`, `effects`, `context`, `checks` and ordered `next_actions`. Context records the resolved source, interval count, requested and effective cutoff, comparator, declaration state and known filing windows/inventory IDs. A check has a stable `code`, display `message`, `status` and optional `hint`. A ready plan reports which read would run. An individual row can still require review during execution. Preflight returns no numeric verdicts.
- **Conflicting or invalid inputs** include specifying both contexts (even `--project .`), supplying a filing cutoff to bundle mode, submitting a duplicate fiscal key, or supplying a timestamp without an offset. Choose one context and retry. An omitted project in filing mode resolves to the working directory. There is no search up the directory tree. An omitted cutoff never becomes today's date.
- **Streams** default to JSON for verify and text for demo. Use `--format md` for a verification report or plan. `demo --json` remains available. Invalid arguments and malformed CSV can stop on stderr before a report exists. Scripts should read the exit code and check stdout before parsing. Neither TTY status nor piped stdin selects a verification mode.

| Exit | Completed verification | Preflight |
| --- | --- | --- |
| 0 | All submitted rows matched on the chosen basis | Ready to attempt the read |
| 1 | Source, declaration, integrity or I/O prevented a run | Invalid context, unreadable data or integrity failure |
| 2 | Invalid argument or input | Invalid argument or input |
| 3 | One or more row exceptions or reviews | Preparation needed |

Legacy `reconcile` still exits 0 for a completed comparison with exceptions unless you supply `--fail-on-difference`, which makes it exit 3. It also retains its existing input-error behavior. Read the mode before combining reports from different commands.

## Advanced and automation

| Intent | Routes | Effects when explicitly invoked |
| --- | --- | --- |
| Prepare evidence | `init`, `fetch edgar`, `fetch filing-proof`, `freeze-inventory` | Init writes a local project and unsigned templates. Collection contacts the SEC using a configured contact and stores receipts. Freeze works offline, changes the active inventory and retains its history. A freeze can be partial. |
| Read or compare snapshots | `read`, `compare`, `reconcile`, `vintages`, `check`, `export`, `pull` | Saved bundle reads and comparisons run locally. Export writes a dated bundle. Pull can initialize, collect live data and write a bundle. `--period-end` selects an observed fiscal period on supported commands. |
| Monitor and review | `start`, `watch`, the explicit incident example | The loopback desk uses a local account. Bookmarks, ownership changes and practice records are local writes. A live watch run can fetch. An enabled ntfy delivery sends a network notification. The optional model question workflow can send context to its configured provider and incur charges. |
| Other data sources | `import-csv`, `fetch wikimedia`, `fred`, desk entity lookups | CSV import writes a local snapshot. Wikimedia and FRED fetch and archive responses. FRED needs a user-supplied key. GLEIF offers current candidate entities and OpenFIGI offers security candidates for an explicit investigation. Confirm the identity and share class before using them. A lookup can store evidence and neither source establishes historical filing identity. |
| Connect an agent | `python -m passport.verify_tool --project DIR` | One read-only host-bound operation accepts bounded public fixture or row requests. General MCP can export and optionally refresh. Only the single-tool adapter belongs in a proof-only host. |

## Acting on a review

Start with the first actionable check. An unsigned declaration goes to the source owner. A missing or partial inventory goes to the data engineer responsible for the issuer, submissions history and filing window. A potentially winning filing without a unique provable cell goes to the accounting reviewer. Suspected corruption calls for restoring intact receipts before rerunning verification.

For handoff, retain the exact interval, project/inventory or bundle identity, effective cutoff and comparator, status and reason, candidate accessions, and any returned proof ID, receipt hashes or statement locator. Include submitted values and their units. Include a reported amount and signed USD difference only if the filing was proved. Opening a new incident, escalating to a person, sending an alert or changing warehouse data is a separate operator action.

[Ready-to-run filing example](verify.md#try-the-public-example-offline) · [Usability pilot](usability/README.md) · [Single-tool agent boundary](verify-agent-eval.md)

## Implementation and evaluation

| Phase | Change and acceptance evidence |
| --- | --- |
| A. Preserve callers | Capture both streams and exit status from the installed baseline. Pin legacy JSON against the public fixtures. Keep Python, module, script and agent entry points. |
| B. Make modes explicit | Route the filing path to the existing verifier and the bundle path to the reconciliation comparator. Put readiness checks in a separate read-only plan. Test cutoff boundaries, review and invalid contexts independently of numeric output. |
| C. Guide the operator | Share the job names across help and the existing desk. Preview collection steps as commands with explicit local and network effects. Use an isolated account for keyboard and headless checks. |
| D. Observe people | Compare the same public tasks on both revisions and report time, assistance and unsafe interpretations. The five-person pilot remains outstanding. |
