# Passport: architecture spec (v0.1 draft, rev 2)


An open-source Python library and CLI that tests whether an alternative-data signal deserves to be believed. It enforces three things in code: where the data came from, when each number was knowable, and whether the signal beats a plain baseline on periods it never saw.

Status: specification only. Nothing is built, no repository exists, nothing is published. The name is a working title.

---

## 1. Purpose

Alt-data research tends to fail in three ways:

1. **Look-ahead.** A quarter's revenue describes January to March but becomes known in May. Tests that align by period instead of by availability use the future. Restated values rewrite history.
2. **Bad comparisons.** Fiscal calendars differ, seasonality can fake predictive power, and panel membership can change.
3. **Overfitting.** A company has roughly 20 usable quarterly observations. Try enough signals and one looks good by chance.

A fourth question sits beside the statistics: is the data public, how was it collected, under what terms, and who has reviewed that.

Related open-source projects cover parts of this space (section 12). Passport's intended scope is the combination: a gate on source evidence and timing in front of a signal test.

## 2. Principles

- **Refuse by default.** Missing or invalid evidence blocks a run. It is never a skippable warning.
- **Two clocks.** Every value has the period it describes and the moment it became usable.
- **Say what is assumed.** Every timing is tagged `verified`, `rule_based` or `assumed`, and the report prints the mix.
- **Plain baseline first.** A signal is only interesting if it improves on a seasonal baseline out of sample.
- **Small samples get small claims.** v0.1 reports descriptive evidence. It does not issue a statistical pass.
- **Nulls are results.** "No evidence of skill" is a normal output.
- **Evidence, not certification.** Passport records declared provenance and enforces review fields. It cannot decide that data is legally usable or free of material non-public information. Compliance and legal sign-off stay with people.

## 3. Users and flow

User: an analyst or data engineer evaluating whether a dataset is worth trusting.

```
passport init                         # scaffold project + passport templates
passport fetch edgar --ticker ETSY --concept revenue
passport fetch wikimedia --article Etsy --start 2015-07-01
passport check                        # passports, contracts, clock integrity
passport test --signal wiki:Etsy --target edgar:ETSY:revenue
passport report --out report.html
```

`test` returns two separate things: a **run status** (`OK`, `BLOCKED`, `INVALID`) and, only when status is `OK`, a **statistical outcome** (section 8.8).

## 4. Core concepts

### 4.1 Two clocks

| Field | Meaning |
|---|---|
| `period_start`, `period_end` | Span the value describes |
| `observed_at` | Timestamp reported by the source for the event that made the value public (SEC acceptance time, release time). Nullable |
| `usable_from` | Earliest instant the engine allows a test to use the value. Derived from `observed_at` by a named policy |
| `timing_policy` | Name and version of the policy that produced `usable_from` |
| `availability_basis` | `verified`, `rule_based` or `assumed` (section 8.1) |
| `vintage_id` | The filing or release the value came from |

`observed_at` is a fact from the source. `usable_from` is a modeling decision. They are stored separately and never coerced into one date.

### 4.2 Vintages

The same period can appear in many filings, with the same or revised values. Passport keeps every vintage. An **as-of query** for date D returns, per period, the latest vintage with `usable_from <= D`. An **as-first-reported query** returns the earliest vintage. Tests use as-of queries for inputs. Evaluation truth is configurable (section 8.3).

### 4.3 Passport

A YAML file attached to every source and every derived series. It declares origin, access method, terms, collection details, transformations and review status (section 6.2).

### 4.4 Gate

A function that runs before any statistical test and returns either pass or a list of blocking findings. The CLI cannot bypass it. The library requires an explicit `override_reason` that is written into the run log and printed in the report.

## 5. Architecture

```
            +-----------------------------+
            |  CLI (typer)  /  Python API |
            +--------------+--------------+
                           |
                 +---------v---------+
                 |   Orchestrator    |  gate -> integrity -> tests -> report
                 +----+----+----+----+
                      |    |    |
    +-----------------+    |    +--------------------+
    |                      |                         |
+---v-------+     +--------v--------+       +--------v-------+
| Connectors|     |   Contracts &   |       |   Test engine  |
| edgar     |     |   Gate          |       | baselines, WF  |
| wikimedia |     | passport check  |       | origins, drift |
| (plugin)  |     | clock integrity |       | uncertainty    |
+---+-------+     +--------+--------+       +--------+-------+
    |                      |                         |
    +----------+-----------+-------------------------+
               |
        +------v-------+        +------------------+
        |  Store       |------->|  Report builder  |
        | DuckDB +     |        |  HTML + JSON     |
        | Parquet      |        +------------------+
        +--------------+
```

Choices:

- **Storage:** DuckDB over Parquet. One file, no server, easy to ship fixtures.
- **Immutable raw layer:** every retrieval is recorded before parsing (section 6.1). Parsers can be fixed and re-run offline.
- **Pure core functions:** clock policies, calendar alignment and tests take dataframes and return dataframes.
- **Connector interface:** a connector yields raw artifacts plus a draft passport. A new source is one class.
- **Stack:** Python 3.11+, pandas or polars, pydantic, typer. Keep dependencies small.

## 6. Data model

### 6.1 Tables (DuckDB)

Content and retrieval events are separate, so repeated retrievals of identical bytes keep their own timestamps.

```
content_blob(
  blob_hash TEXT PK,             -- sha256 of body bytes
  body_path TEXT,
  byte_size BIGINT
)

fetch_event(
  fetch_id TEXT PK,              -- unique per retrieval
  blob_hash TEXT FK,             -- identifies content only
  source_id TEXT,
  url TEXT,
  requested_at TIMESTAMP,
  response_received_at TIMESTAMP,
  http_status INT,
  response_headers JSON,
  client_label TEXT              -- declared User-Agent label, no secrets
)

observation(
  series_id TEXT,
  period_start DATE,
  period_end DATE,
  value DOUBLE,
  unit TEXT,
  vintage_id TEXT,
  observed_at TIMESTAMP NULL,
  usable_from TIMESTAMP,
  timing_policy TEXT,
  availability_basis TEXT,       -- verified | rule_based | assumed
  derived BOOLEAN,
  fetch_id TEXT FK,              -- retrieval this row was parsed from
  PRIMARY KEY (series_id, period_start, period_end, vintage_id)
)

derivation_input(
  series_id TEXT, period_start DATE, period_end DATE, vintage_id TEXT,      -- the derived row
  input_series_id TEXT, input_period_start DATE, input_period_end DATE,
  input_vintage_id TEXT, role TEXT                                          -- e.g. annual, ytd_9m
)

series(series_id TEXT PK, kind TEXT, frequency TEXT, passport_id TEXT FK)

passport(
  passport_id TEXT PK, yaml TEXT, status TEXT,   -- draft | declared | reviewed
  declared_by TEXT NULL, declared_at TIMESTAMP NULL,
  reviewed_by TEXT NULL, reviewed_at TIMESTAMP NULL
)

run(
  run_id TEXT PK, started_at TIMESTAMP, config JSON, code_version TEXT,
  run_status TEXT, stat_outcome TEXT NULL, report_path TEXT
)
```

For data that is only observable going forward (for example snapshots you take yourself), `fetch_event.response_received_at` is the evidence for `verified` timing from that date on. It proves nothing about earlier dates.

### 6.2 Passport schema (YAML)

```yaml
passport_version: 1
source:
  id: wikimedia-pageviews
  name: Wikimedia Analytics API, per-article pageviews
  url: https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/reference/page-views.html
  access: public_api            # public_api | file_download | scrape | vendor | other
  public: true
  license: CC0-1.0
  terms_url: https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/documentation/access-policy.html
  personal_data: false
collection:
  method: rest
  user_agent_declared: true
  rate_limit_respected: true
  code_version: 0.1.0
timing:
  period_granularity: daily
  timing_policy: wikimedia_next_day_v1
  verified_history: false
transformations:
  - step: aggregate_to_target_periods
risk_flags:
  mnpi_risk: none_declared      # none_declared | unknown | flagged
  scraping_risk: none_declared
declaration:
  declared_by: "Name of the person attesting to this passport"
  declared_at: 2026-12-02T14:03:00Z
review:
  reviewer: null
  reviewed_at: null
  notes: ""
```

### 6.3 Gate policy (single rule set)

Every passport must have `declared_by` and `declared_at`. A separate reviewer is required if any of these holds:

- `public` is false
- `access` is `scrape`, `vendor` or `other`
- `mnpi_risk` is `unknown` or `flagged`
- `personal_data` is true
- `license` or `terms_url` is missing

A passport that meets none of those conditions (a public API or file with a stated license, terms URL, no personal data and `mnpi_risk: none_declared`) needs the declaration only. The template default for `mnpi_risk` is `unknown`, so a user must make a deliberate statement to clear it.

Additional blocking rules: `access: scrape` also requires `user_agent_declared` and `rate_limit_respected` to be true. Missing required fields block. The gate checks that the declarations exist and are internally consistent. It does not verify that they are true.

## 7. Modules

```
passport/
  cli.py
  config.py                 paths, declared client label
  store/
    duck.py                 schema, migrations, queries
    raw.py                  content_blob + fetch_event writer
  connectors/
    base.py                 Connector protocol
    edgar.py                companyconcept, submissions join by accession
    wikimedia.py            per-article pageviews
  clocks/
    policies.py             named, versioned timing policies
    calendar_us.py          business days, holidays, ET handling
    vintages.py             as-of and as-first-reported queries
  align/
    fiscal.py               fiscal quarter from period dates
    resample.py             daily to target periods, 52/53-week weighting
    seasonal.py             seasonal baselines
  passport_/
    schema.py               pydantic models
    gate.py                 gate policy (6.3)
  engine/
    origins.py              forecast origins and eligibility (8.2)
    baselines.py            seasonal baselines
    evaluate.py             loss, paired differences, uncertainty (8.3, 8.4)
    integrity.py            clock and lineage checks, selfcheck (8.6)
    drift.py                panel drift (v0.2)
  report/
    build.py
    templates/
  examples/
    etsy_wikipedia/
tests/
  unit/  integration/  fixtures/
docs/
```

## 8. Validation rules

### 8.1 Timing policies

A timing policy is a named, versioned function from source facts to `usable_from` and a basis. Tests record which policy produced each value.

**Policy `sec_conservative_v1` (SEC filings)**

- `observed_at`: the `acceptanceDateTime` field from `https://data.sec.gov/submissions/CIK##########.json`, joined to XBRL facts on accession number (`accn`). The submissions response checked on 30 Nov 2026 returns `acceptanceDateTime` as a UTC timestamp, plus `filingDate`, `accessionNumber` and `reportDate`, as parallel arrays. The XBRL `companyconcept` response carries `filed` (a date) but no acceptance time, so the join is required. Older filings may sit in the additional files the submissions response links to. Handle those too.
- Convert `observed_at` to America/New_York before applying any rule.
- SEC statement, and nothing beyond it: on the "Accessing EDGAR Data" page, the SEC says that filings submitted after 5:30 p.m. ET (10:00 p.m. ET for ownership forms 3, 4 and 5) may be disseminated the next business day. Source: https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data . The SEC does not state when a value becomes usable by a researcher.
- Modeling choice (Passport's, not the SEC's): `usable_from` is 00:00 America/New_York on the next business day after the acceptance date, for every filing, whatever the time of day. This is deliberately conservative. A configurable alternative policy may allow same-day use for filings accepted before the cutoff. The default errs toward late.
- Basis: `rule_based`. The timestamp is observed. The usability rule is a choice.
- If no acceptance time can be joined: `usable_from` is 00:00 ET two business days after `filed`, basis `assumed`.
- A date alone is never converted to midnight and treated as the true time of availability.

**Policy `wikimedia_next_day_v1`**

- Daily value for day D has `usable_from` 00:00 UTC on D+2. Basis `assumed`.
- The API returns the current version of history. It does not prove what the endpoint returned on earlier dates.

**General rules**

- A connector must name a policy for every series.
- `verified` requires stored `fetch_event` records showing the value (or its earlier version) was retrieved at or before the claimed `usable_from`. That is only achievable for data collected going forward.
- A flow value with `usable_from` earlier than its `period_end` is invalid (section 8.6).

### 8.2 Forecast origins, horizon and eligible signal days

Definitions, for a target series reported quarterly:

- **Target period** P with dates [S, E].
- **First-report time** R(P): `usable_from` of the first vintage of P.
- **Horizon:** the forecast is for the first-reported value of P.
- **Forecast origin** T: a calendar date at which a forecast is made. Origins are defined relative to the period end as offsets in days, for example {-30, 0, +15, +30} (negative values are partial-quarter nowcasts). Every origin must satisfy T < R(P). An origin at or after R(P) is rejected.
- **Eligible signal data at T:** signal observations with `usable_from <= T`. With `wikimedia_next_day_v1`, the last eligible day at origin T is T-2.
- **Eligible target history at T:** target observations with `usable_from <= T`, by as-of query. At offsets before about 40 days after quarter end, the previous quarter may not be reported yet, so the model may only see quarters older than that. The origin logic must determine this from `usable_from`, never from a fixed lag.
- **Partial-quarter nowcasts:** at origin T the signal covers [S, last eligible day]. The model must compare against the same day-of-quarter window in the prior year (same number of days from S), never partial against full. The resampler records `days_covered` and `days_in_period`. Features built from partial windows are marked as such, and a model that was fit on full-quarter aggregates cannot be applied to a partial one without a declared scaling.
- **Training set at T:** for each earlier period P', use the signal window at the same relative offset to P' end and the target as-of T. This keeps training features identical in construction to prediction features.
- **Evaluation truth:** first-reported value of P by default. Config option: latest available value, reported separately.
- **Purge:** drop training rows whose target period or signal window overlaps [S, E] of the test period.

### 8.3 Baselines and error metric

Baselines (all computed with only data eligible at T):

- seasonal naive: same quarter last year
- seasonal naive plus trailing growth: last year's value scaled by the most recent year-over-year growth known at T
- last known value, as a sanity check

Model and baselines forecast the **year-over-year growth rate**, in log terms (`log(value_P / value_P-4)`). Primary loss is **absolute error in growth, in percentage points**. It stays defined when growth is near zero. Percentage error ratios (MAPE and similar) are not used.

Skill is reported as a **scaled error** against the baseline, which avoids dividing by near-zero growth values:

```
skill = 1 - MAE(model) / MAE(baseline)        # both over the same test quarters
```

Report also the median of per-quarter paired differences, `loss(baseline) - loss(model)`, and directional accuracy of growth changes.

### 8.4 Uncertainty with small samples

Quarterly data is serially correlated and short.

- **Always shown:** the per-quarter paired loss differences as a table and chart, the number of test quarters, and a sign count (quarters where the model beat the baseline).
- **Inference gating:** below 16 test quarters, v0.1 reports no confidence interval and no p-value, only the descriptive table and the label `INDICATIVE_ONLY`.
- **At 16 or more test quarters:** a moving-block bootstrap on the paired loss differences, with block length at least 4 quarters (one seasonal cycle), is reported as an interval, with a note that coverage is approximate with short series. A small-sample-corrected Diebold-Mariano style comparison may be shown alongside. An independent (iid) bootstrap is not used.
- The report states the effective number of independent observations is smaller than the count of quarters, and that origins within the same period are not independent test points. Multiple origins per period are averaged within the period before inference.

### 8.5 Multiplicity and holdout (scope)

- v0.1 counts every signal and transformation tried in a project and prints the count in the report. It does not adjust p-values and does not issue a statistical pass.
- v0.2 adds multiple-comparison control and a locked final holdout scored once per project. Until those exist, no output may be labeled as having "survived" testing.

### 8.6 Integrity checks and the selfcheck

**Integrity checks** (a failure makes the run `INVALID`):

- `usable_from` earlier than `observed_at` when `observed_at` exists
- flow values with `usable_from` earlier than `period_end`
- vintages whose `usable_from` order contradicts their filing order
- derived rows whose inputs are missing or whose `usable_from` is earlier than any input
- a `verified` basis without supporting `fetch_event` rows
- passport transformations that name a step the pipeline did not run

**Selfcheck** (`passport test --selfcheck`): injects a synthetic signal built from the target's future first-reported values, with the timing metadata the pipeline would attach to it, and confirms the engine excludes it at every origin. It detects leakage that the recorded timing and lineage expose. It cannot detect incorrect metadata. If a connector labels a value as available earlier than it really was, or a user edits timestamps, the selfcheck passes and the leak remains. Boundaries for the reader:

- Passport tests the consistency of the recorded timeline, not its truth.
- Only `verified` timing (stored retrieval events, going forward) comes with independent evidence.
- Connector contract tests and the integrity checks above reduce, but do not remove, the risk of wrong timing metadata.

### 8.7 Derived values (fiscal Q4)

- Fiscal quarters are derived from `period_start` and `period_end` (about 13 weeks), never from labels. In the SEC feed, `fy` and `fp` describe the filing. In the Etsy `companyconcept` response checked on 30 Nov 2026, a Q2 2017 row carries `fy: 2018` because it appears in a 2018 filing.
- Keep only facts whose duration matches the target (about 90 days for a quarter, about 365 for a year). Year-to-date facts appear in the same feed and must be filtered out of quarterly series.
- **Q4 derivation:** Q4 = annual value minus the nine-month year-to-date value (or minus the sum of Q1 to Q3). The derived row records every input in `derivation_input` with its `vintage_id`, so the lineage names both source vintages. `usable_from` is the **maximum** `usable_from` across inputs (the later of the annual filing and the Q3 filing). `availability_basis` is the weakest basis among inputs. `derived` is true. Restatements of any input create a new derived vintage.
- 52/53-week years are aligned on real period dates and daily signals are weighted by days covered.

### 8.8 Run status and statistical outcome

Run status (decided before any statistics):

```
BLOCKED   gate failed: a passport is missing, incomplete, or needs a reviewer
INVALID   integrity check or selfcheck failed
OK        gate and integrity passed
```

Statistical outcome (only reported when status is OK), v0.1:

```
INSUFFICIENT_DATA        fewer test quarters than the minimum for any comparison (suggest 8)
INDICATIVE_ONLY          comparison shown descriptively, no inference (fewer than 16 test quarters)
NO_EVIDENCE_OF_SKILL     at 16 or more test quarters, model does not beat baseline by the
                         configured scaled-error margin, or interval includes zero skill
SKILL_OBSERVED           at 16 or more test quarters, model beats baseline and the
                         block-bootstrap interval excludes zero (not a trading claim)
```

`SKILL_OBSERVED` is the strongest v0.1 output, is reachable only with a long history, and is not labeled as validated while multiplicity control and a locked holdout are deferred to v0.2. The report prints that sentence next to it.

## 9. Test strategy for the project

- **Unit:** timing policies (business days, holidays, ET/UTC conversion, daylight-saving changeover days, filings accepted near midnight UTC), fiscal derivation including a 52/53-week retailer, vintage queries, Q4 derivation and lineage, duration filtering, gate policy truth table.
- **Property tests (hypothesis):** an as-of query never returns a row with `usable_from > D`. Input order never changes results. Adding a later vintage never changes an earlier as-of result. No origin at or after R(P) is accepted.
- **Golden fixtures:** small committed JSON from SEC (companyconcept and submissions) and Wikimedia responses, with the retrieval date in the header, so tests run offline.
- **Selfcheck in CI.**
- **Sabotage tests:** deliberately break a timing policy and confirm tests fail.
- **Connector contract tests:** recorded responses replayed in CI, plus a scheduled low-volume live check for schema changes.
- **Tooling:** GitHub Actions with pytest, ruff, mypy. Pin Python versions.

## 10. Data access (checked 30 Nov 2026)

### SEC EDGAR

- API overview: https://www.sec.gov/search-filings/edgar-application-programming-interfaces
- Fair access: https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data . Current maximum 10 requests per second. Declare a User-Agent with a name or company and contact email, and send `Accept-Encoding: gzip, deflate`. No API key.
- Ticker to CIK map: https://www.sec.gov/files/company_tickers.json
- Per-concept history, Etsy (CIK 1370637) as the example:
  `https://data.sec.gov/api/xbrl/companyconcept/CIK0001370637/us-gaap/RevenueFromContractWithCustomerExcludingAssessedTax.json`
  Rows include `start`, `end`, `val`, `accn`, `fy`, `fp`, `form`, `filed` and sometimes `frame`. The same period appears in several filings.
- Filing timestamps: `https://data.sec.gov/submissions/CIK0001370637.json` includes `acceptanceDateTime` (UTC), `filingDate`, `accessionNumber` and `reportDate`. Join to XBRL facts on accession number.
- Other endpoints: `xbrl/companyfacts`, `xbrl/frames`.
- Bulk option: Financial Statement Data Sets, quarterly ZIPs, as filed: https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets . The SEC notes it cannot guarantee the accuracy of these sets and they are not a substitute for the filings.
- Notes: revenue tag names vary by company and over time, so each concept needs a tag-priority list. Marketplace KPIs such as GMV and take rate usually appear in filing text or shareholder letters rather than XBRL, so v0.1 targets XBRL-tagged items (revenue, operating income).
- Example request (put real contact details in the header):
  ```
  curl -H "User-Agent: Passport/0.1 (Your Name, you@example.com)" \
       -H "Accept-Encoding: gzip, deflate" \
       "https://data.sec.gov/submissions/CIK0001370637.json"
  ```

### Wikimedia pageviews

- Reference: https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/reference/page-views.html . Data starts July 1, 2015.
- Access policy: https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/documentation/access-policy.html . Data license CC0 1.0. A compliant User-Agent is required. No key.
- Rate limits: https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits . The page says these limits are new in 2026 and subject to change. Listed: 200 requests per minute for unauthenticated bot requests with a compliant User-Agent, 3 or fewer concurrent requests, and honoring `Retry-After` on HTTP 429.
- Example request (returned data on 30 Nov 2026):
  `https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/Etsy/daily/20240101/20240105`
- Passport notes to record: article titles can change or redirect, `agent=user` excludes identified bots but is not a clean human count, and views measure Wikipedia attention, not purchases.

### Optional sources

- **ALFRED / FRED vintages**, to test the as-of logic against a source that publishes real historical vintages: https://fred.stlouisfed.org/docs/api/fred/realtime_period.html and https://alfred.stlouisfed.org/help/downloaddata . The API needs a free key: https://fred.stlouisfed.org/docs/api/api_key.html
- **Greenhouse public job boards**, as a later hiring signal: https://docs.greenhouse.io/job-board.html . They list current openings, so a series exists only from the day snapshots begin. Self-collected snapshots give `verified` timing from that date.

## 11. Release plan

**v0.1 (about 2 to 3 weekends).** One target, one signal, enforced gate, descriptive results.
1. Scaffold, DuckDB store, content_blob and fetch_event layer, CI.
2. EDGAR connector: companyconcept plus submissions join, tag-priority list, vintages, duration filter, Q4 derivation with lineage.
3. Timing policies and as-of queries.
4. Wikimedia connector.
5. Passport schema and gate policy.
6. Fiscal alignment, partial-window resampling, origin and eligibility logic.
7. Baselines, scaled error, paired differences, integrity checks, selfcheck.
8. HTML report and the Etsy example.

**v0.2.** Panel drift, a second signal type, ALFRED cross-check, multiple-comparison control, locked holdout, and then the first outcome label that can be described as surviving tests.

**v0.3.** Plugin docs, a third connector, reviewer sign-off export (JSON or PDF) for a compliance handoff.

**Demo with v0.1:** Etsy, eBay and two other consumer names, Wikipedia pageviews against reported revenue. With free data, null or indicative-only results are likely, and the report should say so plainly. A demo where Passport blocks or fails a tempting signal is as valuable as one that finds a relationship.

## 12. Related open-source projects

- Point-in-time SEC data: https://github.com/paul-weiss/asfiled , https://github.com/arielNacamulli/pitedgar , https://github.com/valuein/valuein
- Nowcasting: https://github.com/rsinon/nowcastkit , https://github.com/david984-code/Consumer-Gig-Nowcast
- Leakage linting: https://github.com/TPOALOS/backtestlint
- Polite crawling with logs: https://github.com/Zakhele-TechWannabe/respectscraper
- Industry guidance on alt-data diligence: https://github.com/siia-fisd/altdata-council and https://fisd.net/alternative-data-council/

Review these before writing code to avoid duplicated work, credit them in the README where ideas are reused, and state precisely what Passport adds.

## 13. Risks and limits

- **Timing is mostly modeled.** Today's API response is not proof of past availability. The report shows the verified, rule_based and assumed mix, and v0.1 data is largely rule_based or assumed.
- **Metadata can be wrong.** Passport checks the internal consistency of declared timing and lineage, not its truth (section 8.6).
- **Free data is thin.** Expect weak or null results.
- **Compliance scope.** Passport records declarations and enforces review fields. It does not certify legal use or absence of MNPI. State this in the README.
- **XBRL complexity.** Tag changes, restated segments and unusual fiscal years need tests and a maintained tag-priority list.
- **Policy drift.** Wikimedia's rate limits are new in 2026 and may change. Re-check both APIs' policies before release.
- **Scope.** No dashboards, trading simulation or LLM features in v0.1.
- **Licence and repository.** MIT or Apache-2.0, with README, LIMITATIONS.md and CONTRIBUTING.md. Creating a public repository is the owner's decision.

## 14. First steps

1. Choose the name, licence and the contact email for the User-Agent header.
2. Run the verified requests above with your own User-Agent and save the raw responses as the first fixtures.
3. Write the passport schema and gate truth-table tests before any connector code.
4. Build the EDGAR vintage table with the submissions join and prove the as-of query with a property test.
5. Add the Wikimedia connector and the first end-to-end test.
