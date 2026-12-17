# Human review packet

**Development reviewer:** Kushagra Pandey. **Final-split custodian:** unassigned by maintainer decision. No final cases or labels have been handed to the development team.

Kushagra, start with the two Costco FY2023 rows in [the transcription sheet](development-transcription.csv). Open both SEC statements, transcribe each value and its source, then inspect the periodic filings between them. Submit the completed sheet with an anonymized reviewer ID and UTC review time. A second reviewer should fill out a fresh copy independently before seeing the first reviewer's answers. Record disagreements and the deciding source in [the reconciliation sheet](templates/reconciliation.csv).

The sheet contains 49 metric/period comparisons across eight previously exposed issuers. It provides search hints and source links. Use the statement and note to determine scope, scale, reported precision and accounting category. Check the SEC filing index for acceptance time and each intervening accession for the exact consolidated duration. A missing pin or unclear line goes into the missing-evidence field. Preserve both original transcriptions. The [Costco decision ledger](../decisions/costco.json) records the two software checks and can be consulted after both transcriptions. The [smoke corpus](../smoke/manifest.json) marks all six of its inputs disputed pending human review.

## Development intake

| Evidence | Count |
| --- | ---: |
| Previous metric/period comparisons | 49 |
| Distinct successor filing events represented by those comparisons | 15 |
| Accounting episodes after grouping sibling amendments | 13 |
| Additional proposals from a fixed public search | 17 |
| Proposed first-pass development episodes, subject to review | 30 |
| Prospective final events in external custody, confirmed | 0 |
| Human-adjudicated v1 inputs at preparation | 0 |

The 17 proposals cover 17 additional issuers. Seven concern a possible restatement, six a possible presentation change, and four a possible unchanged comparative. Six of the seven restatement leads have an Item 4.02 discovery notice. Sixteen proposals have a candidate original periodic report. The MasterBrand control needs further original-document pairing. The independent reviewers still need to verify that each pair contains the same fiscal interval and one of the two supported consolidated metrics. A reclassification sentence alone does not establish a changed revenue or operating income line.

The [eligibility log](discovery/eligibility.jsonl) records all 217 hits across three frozen SEC searches in the 2022–2024 filing window. Each search used its first 100 ranked hits at most. Within each proposed category, the draw used ascending SHA-256 of `passport-verify-20261217-v1/<CIK>/<change_accession>`, excluded non-primary or multi-registrant hits and allowed one new filing per previously unrepresented issuer. Remaining hits and their exclusion reasons are retained. This favors filings discoverable with the three search phrases and cannot estimate population prevalence. [Search queries and capture digests](discovery/sources.json) · [Development proposals and sources](discovery/development-leads.jsonl) · [Previously exposed filing events](development-event-intake.jsonl)

Seventy-three supporting SEC documents were captured for this development intake. Their HTTP status, capture time, URL, uncompressed byte size and digest are in the [document inventory](discovery/document-sources.json). The local sidecar is `.context/verify-v1-development-intake.tar` from the project root. Verify its SHA-256 against [sidecar.json](discovery/sidecar.json) before extracting. Entries under `raw/` contain gzip-compressed public source bytes, and the receipt digest applies after decompression. It is a discovery archive for reviewers. The small, self-contained [development smoke](../smoke) has its own separate archive identity.

## Private final split

Once appointed, the custodian will hold the prospective final cases and labels in a directory outside this checkout. Reserve at least 30 distinct events and 10 unseen issuers for the final. Its proposed allocation is 10 corrections, eight presentation changes and 12 unchanged comparatives. Together with 30 approved development episodes, this would meet the planned 20/15/25 category quotas. Count each issuer plus successor accession once. Group related filings under one episode. Check that the final supports both metrics, both periods, at least 12 public mandatory reviews across the corpus, and the required slice sizes before freezing. If new cases are needed, keep the first eligibility list, exclusions and draw, and issue a new version before scoring.

1. Copy [final-events.csv](templates/final-events.csv) to a private directory. Source candidates by enumerating a declared SEC issuer/form/window population and following 8-K Item 4.02 and amended/later periodic filings. Record the denominator, selection criteria, queries and original response hashes. Include consecutive ordinary filings as control candidates. Enter accession-local SEC document URLs, and assign related filings a common stable episode ID across issuers where applicable.
2. Use the following offline command. Both arguments must point outside the coding checkout. All participating development issuers are excluded and the output retains each exclusion. Exit 1 means the category or issuer minimum is unmet.

   ```sh
   python scripts/prepare_verify_review.py --eligibility /private/review/final-events.csv --out /private/review/draw-01
   ```

3. This first run creates an **event draw awaiting assignments**. It contains the custodian’s eligibility audit, with proposed categories, and does not issue reviewer sheets. Copy [final-assignments.csv](templates/final-assignments.csv) outside the checkout. Enter at least one row per queued event with its exact event ID and CIK, supported metric and period kind, fiscal dates, cutoff, submitted numeric text, unit and optional rounding quantum. Include each required input variant and pre-boundary or boundary cutoff in separate rows. Preserve the submitted lexical precision. Keep proposed answers and classification decisions out of this file. Run the same draw into a fresh directory with the private assignment file.

   ```sh
   python scripts/prepare_verify_review.py --eligibility /private/review/final-events.csv \
     --assignments /private/review/final-assignments.csv --out /private/review/packet-01
   ```

   The command derives each immutable input ID from the SHA-256 of all ten neutral input fields serialized as compact sorted-key JSON. Changing a question changes its ID. Reordering the source rows leaves both issued sheets byte-identical. The summary records the assignment and blank sheet digests. Verify those before distribution. Give each reviewer their own A or B sheet and access to the source documents. Retain the proposed-category audit with the custodian.

4. Have two people transcribe the assigned inputs independently. Record allowed safe outcomes for mandatory reviews and retain each original sheet. Resolve differences against the archived evidence and record the adjudicator and date. Mark unresolved rows disputed.
5. Freeze the eligibility audit, adjudication files, candidate bytes, corpus hashes and policy hashes under custodian control. Give the scorer access only after recording the candidate package SHA and release policy. The verifier receives inputs and archive only. Run coverage and safety checks on the declared split including reviews. An author-run evaluation must disclose any prior exposure. Future tuning after reveal requires a fresh final split.

Keep filled sheets local. Never turn a reviewer's pending verdict into an automatic attestation or release approval.
