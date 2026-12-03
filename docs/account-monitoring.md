# From a filing revision to an owned incident

**Desk scenario.** A research data engineer is about to rebuild historical features after an earnings refresh. The warehouse holds $678.026m for Etsy Q3 2025. A later filing shows $624.153m for that quarter. Both pass the usual checks for dates, units and positive revenue. Overwriting the earlier history would let a 2025 simulation see a presentation published in 2026.

The filing data is real. The desk, batch job and escalation below are an illustrative workflow. The later filing's discontinued-operations table reports $53.873m of Depop revenue for the 2025 quarter, exactly the difference. An analyst can use that evidence to preserve the original as-reported series while using the new basis for continuing-operations comparisons. Passport detects the difference and saves the evidence; the analyst establishes the cause by reading the note. [Earlier filing](https://www.sec.gov/Archives/edgar/data/1370637/000137063725000100/etsy-20250930.htm) · [Later filing](https://www.sec.gov/Archives/edgar/data/1370637/000137063726000092/etsy-20260930.htm)

## Work a real example offline

From any directory, choose a new demo account path. The installed package supplies the recorded filings and sample warehouse row.

```sh
passport demo --incident-account desk-demo
export PASSPORT_ACCOUNT="$PWD/desk-demo"
passport watch review
passport watch show 1
passport watch update 1 take --owner data-engineer
passport watch update 1 escalate --owner fundamentals-lead --note "Review Depop reporting scope before backfill"
passport watch update 1 resolve --owner fundamentals-lead --note "Preserve original as-reported revenue and keep the later continuing-operations vintage"
passport watch inbox
```

The first comparison matches, the later one opens incident 1. Show includes the supplied value, reference value, filing accession, evidence source, cutoff, review status and timestamped handoff history. The escalation assigns the local incident. Your team decides whether to pause or rerun its warehouse job. The demo creates an unsigned inspection account.

## Monitor an account

Use one persistent directory per desk or client. For live SEC collection configure the contact identity as in the [installation guide](installation.md). Each bookmark defaults to revenue. Choose `--concept operating_income` for operating income.

```sh
export PASSPORT_ACCOUNT="$PWD/research-desk"
passport watch bookmark ETSY
passport watch bookmark AAPL
passport watch list
passport watch run --inspection --every 60
```

Every cycle processes the bookmarks sequentially, then waits 60 minutes. The first successful check for each ticker saves a baseline. Subsequent checks alert on changed values, changed units and removed periods. Newly reported quarters join the baseline. Fresh retrieval receipts alone do not prompt a reviewer. A missing series or backward cutoff is a check error. Ctrl-C stops the foreground loop. For an unattended account, run the one-shot command from your scheduler with absolute paths and one active writer. Completed live pulls create dated bundles under the project. Provision storage and retention accordingly.

To check a specific warehouse extract, add `--extract /absolute/path/etsy.csv` when bookmarking. Each row must belong to the bookmarked series. The batch rereads that file and checks its submitted periods against the current reference. Replace the extract atomically between cycles. Add `--bundle /absolute/path/snapshot` to read a saved reference offline. Repeating the bookmark updates its inputs. Use `passport watch remove ETSY` to stop monitoring while retaining incident evidence.

## Batch and notification contract

- A cycle prints a JSON summary on stdout, including new incident IDs and errors by ticker. Each new incident also prints a prompt on stderr. The account inbox persists across process restarts. Email, Slack and hosted push delivery require an external scheduler or integration.
- A one-shot batch exits 0 for a completed cycle without new incidents, 3 when it opened incidents, or 1 if any check failed. Partial failures retain successful companies' incidents and return both arrays. For publication gates, consult unresolved inbox states as well as batch errors. An unchanged outstanding incident does not repeatedly page the desk.
- Incident IDs are local to the account. Use the same PASSPORT_ACCOUNT or `passport watch --account PATH` for every command. Takes and escalations change the owner; a note is required for escalation or resolution. A later clean scan never closes an investigation. An extract discrepancy can produce a new incident when it disappears in a successful check and recurs.
- Inspection is explicit on live runs. A saved bundle retains its original declaration status. Account state and the evidence captured when an incident opens are in `.passport/watch.sqlite3`. Owner names are team-supplied labels; file permissions determine access. Account directories provide local organization, not hosted tenant authentication.


## Browser review and issuer coverage

Run `passport watch review` to open a read-only HTML snapshot for the selected account. It includes the watchlist, changed amounts, filing links when the CIK and accession are available, ownership and handoff notes. Rerun after a scan or handoff to refresh it. On a headless host, `passport watch review --no-open` prints the generated path. The report contains local account evidence; apply the same access controls as the account directory.

Etsy supplies the offline demo. Live bookmarks accept SEC tickers and support recognized USD US-GAAP revenue or operating income duration facts in 10-Q and 10-K filings and their amendments. A successful bookmark saves a request; the first successful scan establishes actual coverage for that ticker and metric. Foreign issuers reporting only on 20-F or 6-K, custom-only tags, missing ticker mappings and non-USD facts can fall outside this connector. A coverage error appears under the ticker in the batch result. To try Apple, run `passport watch bookmark AAPL` then `passport watch run --inspection` with your SEC contact configured.
