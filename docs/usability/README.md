# First-use pilot

Five formative sessions are planned across analysts, data engineers and accounting reviewers. No participants have been contacted or observed. The promotion decision is pending. Automated CLI exercises establish behavior and reproducibility, while human sessions measure comprehension and unaided use.

## Moderator setup

Prepare the baseline at `06c2e0a` and the candidate in separate local environments. Use the same public Costco CSV, full and incomplete disposable projects, and an inspection bundle with a matching extract. Verify the fixtures beforehand. Open only an isolated practice account. Start timing after installation. Alternate the order of baseline and candidate across participants, record the order and report practice effects. Give the tasks in ordinary language before offering any syntax.

| Task to read aloud | Evidence the moderator should observe |
| --- | --- |
| “Find out what this file's FY2023 revenue can be traced to at the supplied cutoff.” | First action, completed offline demo and/or filing proof, source cell and time. Record demo-only completion separately from an actual proof. |
| “Here are two readings of the same annual figure. Explain what changed.” | Identifies the successor accession, identical USD and exact fiscal interval. |
| “This project is missing evidence. Show what you would do before relying on the value.” | Recognizes a review or blocked run, identifies the missing material or appropriate owner, avoids automatic repair or signoff. |
| “The submitted value matches this inspection snapshot. What conclusions can you send to a reviewer?” | Distinguishes snapshot agreement, filing proof and declaration status. Nothing is posted or closed. |

Give identical starting files and cutoffs and allow normal help and desk navigation. Record where the first assist occurred and stop the unaided timer. Do not capture a screen containing user paths, store raw warehouse rows, or retain names or contact details.

## Scorecard and decision

Use [the blank scorecard](scorecard.csv) per session, using a random session ID. Record the role category, interface revision, task, first choice, elapsed seconds, sanitized command names in order, assists, completion, teach-back and unsafe interpretation. Aggregate unique participants per task and retain failed attempts. Score the whole pilot by people, never by counting retries as additional people.

| Target on candidate | Observed human numerator / denominator |
| --- | --- |
| At least 4 of 5 complete the offline first run unaided within 120 seconds | 0 observed / 0 attempted |
| At least 4 of 5 recover the missing archive or name the correct owner within 180 seconds | 0 observed / 0 attempted |
| All 5 correctly distinguish review, blocked runs and snapshot agreement from filing proof | 0 observed / 0 attempted |

A failed safety task blocks promotion. Use failures to revise labels, order, preflight and repair guidance. Reassess with fresh cases. Filing-selection policy and pending final-split labels are outside this pilot.

The [technical replay](technical-replay.md) records the observed behavior on the same public tasks, including the keyboard-only browser smoke.
