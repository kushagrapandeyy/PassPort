# When a newer filing changes an old fiscal year

A warehouse that keeps a single value per fiscal year loses the distinction between the amount first published and the amount subsequently presented. These hand-selected development examples show both changes of citation and changes of value. Each source in the package is a compressed copy of a public SEC document. The digest in the receipt covers the original, decompressed body. [Receipt manifest and saved documents](../examples/filing-demo)

## Two-minute terminal walkthrough

1. Run `passport demo`. Read down each issuer’s three filings. The first two report the same number under different accessions. The third changes the number.
2. Run `passport demo --json > receipts.json`. With jq installed, run `jq '.receipts[2] | {period_start,period_end,line_label,statement_row,statement_column,display,accepted_at,usable_from,delta_usd,statement:.sources.statement}' receipts.json`. Open the statement URL and locate the cited row and column. Both coordinates start at one and count physical cells.
3. Read `jq '.inventory_check' receipts.json`. The six selected filings lack a complete declared inventory. The selection policy returns `REVIEW_EVIDENCE` with a null reference for that check. Even a correct amount in a specific source cannot establish the winning accession across an uncovered filing window.

The CLI reads SEC acceptance times from the filing indexes, computes modeled availability and parses the rendered annual statement cells. All times below are UTC. The policy models eligibility from midnight in New York on the next US federal business day after the local acceptance date. Later retrieval of a document establishes what the archived bytes contain. The timestamp of that retrieval alone cannot establish historic API availability. [Verification contract](verify.md)

## Berkshire Hathaway, CIK 1067983

A pipeline submitted $223,604 million for January 1 through December 31, 2016. Each row below points to **Total revenues**, in the twelve-month column ending December 31, 2016.

| Filing | Accepted UTC | First modeled use UTC | Row / column | Filed USD millions |
| --- | --- | --- | --- | ---: |
| [FY2016 10-K](https://www.sec.gov/Archives/edgar/data/1067983/000119312517056969/R4.htm) | 2017-02-25 02:03:56 | 2017-02-27 05:00 | 6 / 3 | 223,604 |
| [FY2017 10-K comparative](https://www.sec.gov/Archives/edgar/data/1067983/000119312518057033/R4.htm) | 2018-02-26 11:12:56 | 2018-02-27 05:00 | 6 / 4 | 223,604 |
| [FY2018 10-K comparative](https://www.sec.gov/Archives/edgar/data/1067983/000119312519048926/R4.htm) | 2019-02-25 11:20:28 | 2019-02-26 05:00 | 5 / 5 | 215,114 |

The FY2017 comparative gives the warehouse a newer citation at the same amount. At the FY2018 comparative boundary, the original input exceeds the as-presented figure by **$8,490 million**. Berkshire presented investment and derivative gains separately in the later filing. An analyst can document the change in presentation before deciding which series definition serves the research question. The numerical difference alone cannot diagnose an accounting error. [Berkshire presentation note](https://www.sec.gov/Archives/edgar/data/1067983/000119312519048926/R9.htm)

## Hertz Global Holdings, CIK 1364479

A pipeline submitted $10,771.9 million for January 1 through December 31, 2013. Use **Total revenues** in the twelve-month column. The restated table also contains quarterly and year-to-date columns.

| Filing | Accepted UTC | First modeled use UTC | Row / column | Filed USD millions |
| --- | --- | --- | --- | ---: |
| [FY2013 10-K](https://www.sec.gov/Archives/edgar/data/1364479/000136447914000006/R4.htm) | 2014-03-19 19:46:59 | 2014-03-20 04:00 | 7 / 2 | 10,771.9 |
| [FY2013 10-K/A](https://www.sec.gov/Archives/edgar/data/1364479/000136447914000008/R4.htm) | 2014-03-20 00:50:35 | 2014-03-20 04:00 | 7 / 2 | 10,771.9 |
| [FY2014 10-K restated comparative](https://www.sec.gov/Archives/edgar/data/1364479/000136447915000013/R4.htm) | 2015-07-16 20:03:20 | 2015-07-17 04:00 | 7 / 15 | 10,775 |

The 10-K/A corrected the auditor’s consent exhibit and repeated the revenue amount. Both 2014 filings became usable at the same modeled instant. The amendment was accepted later. Hertz subsequently restated FY2013 and published its comparative using whole millions. The original warehouse input is **$3.1 million below** the later as-presented amount. The extra decimal place belongs to the original filing. [Amendment explanation](https://www.sec.gov/Archives/edgar/data/1364479/000136447914000008/hgh2013form10-ka.htm) · [Hertz Note 2 on restatement](https://www.sec.gov/Archives/edgar/data/1364479/000136447915000013/R10.htm)

## Operational interpretation

Store the accession and both timestamps alongside the submitted and reported amounts. Renew a citation when the newer filing repeats the number. Route a difference with the exact period, signed delta and note to an analyst. Keep rows with insufficient evidence open for review. The walkthrough reproduces six chosen document cells. The production verifier additionally requires a declared filing inventory to identify the winning accession in a project. The held-out evaluation and human adjudication have separate gates. [Benchmark card](verify-benchmark.md)
