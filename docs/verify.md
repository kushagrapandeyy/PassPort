# Verify a fundamentals extract at a cutoff

Use `passport verify` when a warehouse row has an exact fiscal interval and you need to know which SEC filing supported its value at a research cutoff. The command reads the supplied CSV, the local project and archived responses. It writes one report to stdout. Collection and human declaration review happen separately.

## Try the public example offline

From the development checkout with the virtual environment active, prepare a **new disposable directory** from the pinned public Costco receipts. This explicit fixture step writes local files and uses the existing test declaration. Your own project needs its source owner's declaration.

```sh
python examples/verify_agent/prepare.py .context/costco-practice
passport verify examples/fundamentals.csv --project .context/costco-practice --as-of 2024-10-09T04:00:00Z --dry-run
passport verify examples/fundamentals.csv --project .context/costco-practice --as-of 2024-10-09T03:59:59.999999Z
passport verify examples/fundamentals.csv --project .context/costco-practice --as-of 2024-10-09T04:00:00Z
```

Compare `rows[0].reference.accession` in the two JSON results. Both cite $242,290 million for the same annual period. Before the boundary the reference is `0000909832-23-000042`. At the boundary the next annual filing supplies the comparative in `0000909832-24-000049`. Open the reported statement URL at the indicated row and column to inspect it. These previously seen development examples have pending human labels.

To check a saved snapshot, use `passport verify warehouse.csv --bundle snapshot`. The five-column CSV uses the snapshot's own units. The historical filing path also accepts an optional sixth `rounded_to` column. The versioned [interface contract](ux-contract.md) describes preparation and stop reasons for both modes.

## Prepare a project

For example, to collect Berkshire revenue and start an archive for its FY2016 replay, first configure your SEC contact in the project or export `PASSPORT_USER_AGENT`.

```sh
passport init research
passport fetch edgar --ticker BRK-B --cik 1067983 --project research
for accession in 0001193125-17-056969 0001193125-18-057033 0001193125-19-048926
do
  passport fetch filing-proof BRK-B "$accession" --cik 1067983 --project research
done
passport freeze-inventory BRK-B --cik 1067983 --start 2016-12-31 --end 2019-02-26 --project research
```

The three annual filings illustrate the changing citation. Use the pinned submissions history and returned candidate trace to locate any intervening periodic filings needing review. Collect their primary statement receipts, then freeze again. A later unresolved filing blocks a numeric answer. Freezing records the receipts you actually have and can produce a partial inventory.

Review and complete `research/passports/edgar.yaml` under your organization's source declaration process. A fresh installation contains an unsigned draft. Verification applies the same declaration gate as a declared feed. The benchmark uses a separate disposable test project.

## Verify the CSV

```csv
series_id,period_start,period_end,value,unit,rounded_to
edgar:BRK-B:revenue:annual,2016-01-01,2016-12-31,223604,USDm,
```

```sh
passport verify fundamentals.csv --project research --as-of 2019-02-25
passport verify fundamentals.csv --project research --as-of 2019-02-26 --format md
```

With a complete archive and proof for all intervening candidates, the first cutoff selects the FY2017 filing’s comparative value of $223,604 million. At the second cutoff the FY2018 filing reports $215,114 million for the same period. The old input yields `VALUE_MISMATCH` and a signed delta of `8490000000` USD. The filing presents investment and derivative gains separately. The report includes the accounting caveat and the exact consolidated statement cell.

A calendar date includes the entire day in New York. To check the instant at which a vintage becomes usable, pass an offset-aware timestamp such as `2019-02-26T05:00:00Z`. The JSON records the boundary and inclusion rule. A receipt can document a retrieval made years later. Eligibility follows the reported SEC acceptance clock and its modeled business-day delay.

| Input | Contract |
| --- | --- |
| Series | Quarterly `edgar:TICKER:revenue` or `edgar:TICKER:operating_income`. Append `:annual` for full fiscal years. |
| Period | Exact `YYYY-MM-DD` start and end as filed, including non-calendar years. Supply each key once. |
| Value and unit | Plain decimal and case-sensitive `USD`, `USDk` or `USDm`. The original input text and SHA-256 are retained. |
| Rounding | Omit `rounded_to` or leave blank for exact comparison. A positive power of ten declares the reporting quantum **in the input unit**. The submitted amount must be a multiple of it. Halfway values round to the even multiple. |

JSON includes every input row in order. For a scored row, inspect `reference.statement_url`, the one-based statement row and column, filing accession, exact decimal, acceptance and usability timestamps, and supporting receipt hashes. The signed difference is always submitted USD minus reported USD. Markdown summarizes the same result and lists the flagged rows.

| Exit | Meaning |
| --- | --- |
| 0 | All submitted rows matched exactly or at their declared rounding quantum. |
| 3 | Verification completed with at least one discrepancy, missing reference, unit issue or row requiring review. |
| 2 | Invalid CSV, arguments or cutoff. Correct the input and retry. |
| 1 | File access, declaration or integrity failure. A blocked or invalid source report has zero scored rows. |

`REVIEW_EVIDENCE` can mean that the selected accession has only an API observation or an assumed availability time. Collect filing proof for that accession. `REVIEW_AMBIGUOUS` preserves conflicting candidates, and `REVIEW_DERIVED` identifies a calculated quarter and its parents. A local project can contain only a subset of eligible filings. Run coverage and review counts reflect that project's contents.

## Python

```python
from passport import verify_rows

report = verify_rows("fundamentals.csv", project="research", as_of="2019-02-26")
print(report["run_status"], report["counts"])
```

Use `passport reconcile` to compare an extract against an already exported bundle. Verify uses the project store for cutoff selection, exact decimal filing proof and historical replay. The development and holdout results include coverage, review rates and known accession disagreements. [Benchmark results](verify-benchmark.md)

## Use the browser workspace

Run `passport start --account ./practice-account` for a separate practice account. In Workspace setup, choose **Check at a historical date** and explicitly select the absolute path to the evidence project. The form accepts a CSV inside that project. For the walkthrough above, copy the supplied example to the practice **project** first with `cp examples/fundamentals.csv .context/costco-practice/fundamentals.csv`. Enter `fundamentals.csv` and the specified cutoff, preview the plan, then choose the read-only filing check. Inspect the receipt disclosure for the filing, statement cell and trace. The account stores desk settings and the project supplies evidence.

Use **Match a saved snapshot** for an existing export. Compare two saved snapshots to see either a value change or a changed citation at the same amount. Opening an incident or notifying a reviewer requires a separate operator action.
