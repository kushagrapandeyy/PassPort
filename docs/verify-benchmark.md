# Verify benchmark

The benchmark asks whether a warehouse value agrees with a specific consolidated filing line available under Passport's clock. The expected answer includes the accession. A correct dollar value from the wrong filing still fails the vintage check.

## Corpus and scope

| Split | Companies | Changed pairs | Unchanged pairs | Coverage |
| --- | --- | ---: | ---: | --- |
| Development | Berkshire Hathaway, Hertz Global Holdings | 2 | 1 | Annual revenue, including a changed presentation, a restatement and an intervening same-value filing |
| Holdout | Sanmina, CPI Aerostructures | 20 | 2 | Annual and quarterly statements, including a non-calendar fiscal year, same-period amendments and later comparative quarters |
| Holdout | Apple, Microsoft, Nvidia, Costco | 0 | 24 | Consecutive periodic filings, with annual and quarterly controls |
| **Total** | **8 issuers** | **22** | **27** | **49 public fiscal-key pairs** |

A pair is one issuer, metric, exact fiscal interval and filing event. Testing both old and revised submissions at two cutoffs adds replay rows, not independent filing events. All cases from one issuer belong to the same split. A separate Berkshire expenses comparison checks that a new accession with an unchanged value produces an evidence change. Expenses fall outside the public verify catalog and the totals above. Synthetic inputs, including rounding and integrity failures, also fall outside these counts.

The labels were frozen separately from the verifier. Reviewers transcribed the consolidated statement, identified the duration and units, and checked the exact context against the filing. Another reviewer independently reproduced the labelled cells and acceptance times. This review used software agents. The specification supplied the two development seeds in advance. [Development labels](../tests/fixtures/verify_corpus/seed-labels.json) · [Amendment labels](../tests/fixtures/verify_amendments/labels.json) · [Consecutive-filing controls](../tests/fixtures/verify_controls/manifest.json)

## Replay and release decision

Run these commands in the development environment from the repository root. The replay initializes a temporary test project with a fixture-only declaration and retained SEC bytes. The production verifier reads that project offline.

```sh
python -m pytest -q tests/integration/test_verify.py::test_labeled_seeds tests/integration/test_verify.py::test_paired_cost_control
python scripts/replay_verify.py
```

**Development replays.** All 10 distinct Berkshire and Hertz submissions selected the expected accession, value, precision and locator. Six matched exactly and four produced the expected signed mismatch. The separate expenses control returned `EVIDENCE_CHANGED`. Repeated reports were identical and the project snapshot was unchanged. The seed integration test disables socket connections while verifying.

**Holdout replays.** With mapping `sec_consolidated_statement_v1`, the six other issuers produced 184 submissions over 46 fiscal-key pairs. For an unchanged pair, the old and revised CSV input variants contain the same number and both appear in the denominator. The test used only the selected filing accessions. [Full persisted results and per-row discrepancies](../tests/fixtures/verify_holdout/results.json) · [Holdout capture receipts](../tests/fixtures/verify_holdout/receipts.json)

| Frozen expectation | Reported match | Reported mismatch | Evidence review | Total |
| --- | ---: | ---: | ---: | ---: |
| Match | 90 | 0 | 54 | 144 |
| Value mismatch | 0 | 36 | 4 | 40 |
| **Total** | **90** | **36** | **58** | **184** |

Numeric coverage was **126/184 (68.48%)** and the review rate was **58/184 (31.52%)**. Among numeric decisions there were 36 true positives, 90 true negatives, zero false positives and zero false negatives. Across all 40 submissions expected to differ, Passport identified 36 numerically and returned four for evidence review. All 36 numeric mismatches carried a statement URL, context and retrieval receipts. The replay found zero references with a usable time beyond the cutoff.

**Release decision: the frozen acceptance target was missed.** Four rows disagreed with their frozen accession labels. These are the two FY2023 Costco figures tested twice at the instant before the new annual comparative became usable. The replay selected the intermediate December 2023 10-Q and requested evidence review. Independent inspection of the broader captured companyconcept history also found the annual figures in a June 2024 10-Q. The saved labels expected the original 10-K. This discrepancy involves the benchmark's restricted accession set as well as its historical label. The published counts retain all four rows. The annual observations embedded in later quarterlies require source-cell review before a replacement benchmark can establish the expected vintage. [Intermediate 10-Q](https://www.sec.gov/Archives/edgar/data/909832/000090983223000065/0000909832-23-000065-index.htm) · [June 2024 10-Q](https://www.sec.gov/Archives/edgar/data/909832/000090983224000029/0000909832-24-000029-index.htm)

The supplemental replay admitted **every captured companyconcept vintage for each submitted key**. Two of 92 distinct key/cutoff selections changed. Both were the Costco FY2023 keys. After quarantining both keys across all cutoffs, 176 submissions remained. Of those, 36 were correct numeric mismatches, 88 were correct matches and 52 needed review. There were zero wrong selected vintages and zero future references in that qualified set. The original frozen result above remains the release gate. [Full-history replay and review reasons](../tests/fixtures/verify_holdout/README.md)

## An unchanged value can have a new filing

Berkshire's FY2016 consolidated earnings statement shows **$223,604 million** in total revenues. The FY2017 filing repeats it. Immediately before and after the FY2017 filing becomes usable on February 27, 2018, the same warehouse row should match, and its reference accession should change. The FY2018 filing reports **$215,114 million** for the same FY2016 line. On February 26, 2019, the older warehouse value should flag a **+$8,490,000,000** difference. Note 1 describes presentation changes, and the later statement shows investment and derivative gains separately. This case compares the reported line as presented. [FY2016 earnings](https://www.sec.gov/Archives/edgar/data/1067983/000119312517056969/R4.htm) · [FY2017 earnings](https://www.sec.gov/Archives/edgar/data/1067983/000119312518057033/R4.htm) · [FY2018 earnings](https://www.sec.gov/Archives/edgar/data/1067983/000119312519048926/R4.htm) · [Presentation note](https://www.sec.gov/Archives/edgar/data/1067983/000119312519048926/R9.htm)

Hertz Global Holdings, CIK 1364479, originally reported FY2013 revenue of **$10,771.9 million**. The March 2014 amendment repeated the filing to correct an exhibit. The two accessions contain the same relevant fact, with distinct raw document hashes. The amendment was accepted later on the same Eastern day and supplies the pre-revision reference. The July 2015 10-K reports the restated year as **$10,775 million**, at whole-million precision. July 16 and 17 bracket usability. The unchanged old submission should then flag **−$3,100,000** against the published revised figure. [Original statement](https://www.sec.gov/Archives/edgar/data/1364479/000136447914000006/R4.htm) · [Intervening amendment](https://www.sec.gov/Archives/edgar/data/1364479/000136447914000008/hgh2013form10-ka.htm) · [Restated statement](https://www.sec.gov/Archives/edgar/data/1364479/000136447915000013/R4.htm) · [Restatement note](https://www.sec.gov/Archives/edgar/data/1364479/000136447915000013/R10.htm)

## Provenance and review

The development seed archive includes 33 SEC responses from six accessions. The source manifest records each URL, byte count and SHA-256. Where the fixture file ends in `.gz`, verify the digest after decompression. References include the filing index, exact rendered statement row and column, and XBRL context, tag, fact ID where supplied, unit and reported precision. Retrieval dates for benchmark fixtures describe capture or simulation. Only the declared timing policy determines eligibility for this replay. [Development source inventory](../tests/fixtures/verify_corpus/sources.json)

The cutoff labels use the SEC acceptance time expressed in New York and the next US federal business day at midnight there, with `holidays==0.109`. For the Sanmina amendment, three filings accepted on the same Friday became usable together on Monday. Independent reconstruction from nine pinned amendment-case filings checked all 88 expected accession selections, cited contexts and stated precision. For a given interim interval, the later accepted eligible quarterly filing can supersede the annual amendment. [Sanmina annual amendment](https://www.sec.gov/Archives/edgar/data/897723/000110465923062827/sanm-20221001x10ka.htm)

CPI's FY2020 amendment labels its statement unaudited. The corresponding rendered statement cell and exact period anchor the comparison even when the XML omits an element ID. Published precision, amendments, and presentation changes remain visible to reviewers. [CPI amendment](https://www.sec.gov/Archives/edgar/data/889348/000138713121011529/cvu-10ka_123120.htm)

The corpus deliberately enriches for amendments and repeated comparisons from a small number of events. It measures behavior on the pinned filings and fiscal keys. It cannot estimate the prevalence of discrepancies across issuers, the completeness of a live EDGAR collection, or performance on unrepresented statements. Review items count toward coverage and remain outside true-positive and true-negative counts.
