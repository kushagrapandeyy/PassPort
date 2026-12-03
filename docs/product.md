# Passport product brief

**Proposed release contract · 1 December 2026**

Passport helps an investment research team decide whether an alternative dataset merits a larger trial. An analyst brings a candidate signal, identifies a financial result it might anticipate, and chooses the date at which a forecast would have been made. Passport produces a reviewable record of the source, the information available on each forecast date, and the candidate’s performance against a simple baseline. A colleague should be able to reproduce the result from the same stored evidence.

## The decision this product supports

Consider a fundamental equity analyst covering Etsy. She wants to know whether attention to the Etsy Wikipedia article helps anticipate year-over-year revenue growth. Her team must decide whether to spend analyst time investigating that relationship. For a commercial dataset, the analogous decision is whether to extend a vendor trial before committing budget. The analyst builds the experiment. A data engineer supplies the retrieval and transformation history. A reviewer examines the source declarations and any flagged risks. The research lead uses the report to continue the investigation, ask for better evidence, or stop.

The choice of revenue history alone can change the answer. Etsy reported $678.026 million for Q3 2025. A year later its continuing-operations comparison showed $624.153 million for that quarter. Passport already stores both vintages. A forecast made in early 2026 must use the earlier figure. A reviewer also needs to know whether changes in business scope make the periods comparable. [Original filing](https://www.sec.gov/Archives/edgar/data/1370637/000137063725000100/etsy-20250930.htm) · [Later comparison](https://www.sec.gov/Archives/edgar/data/1370637/000137063726000092/etsy-20260930.htm)

## The completed v0.1 experience

| Analyst action | What Passport must deliver |
| --- | --- |
| Initialize a local project | Editable source passports and project configuration. A person supplies their contact identity and signs declarations. A source that triggers review needs a separate reviewer. |
| Collect target and signal | SEC filing facts with accessions, real fiscal periods and all supported vintages. Wikimedia daily user pageviews for a named article and project. Each retrieval retains its URL, timestamp, response metadata and exact bytes. Repeated downloads produce distinct events. |
| Choose a forecast | A target, candidate, transformation, origin offset and evaluation truth. Default truth is first-reported revenue growth. A report using latest truth identifies that choice separately. |
| Check eligibility | Missing source evidence blocks the run. Broken timing or lineage invalidates it. For each valid forecast, Passport selects values usable by that instant and excludes the target’s own first release. It reports how many observations rely on verified, rule-based or assumed timing. |
| Compare the forecasts | A walk-forward comparison against seasonal naive, seasonal naive with trailing growth, and last known value on identical test quarters. The analyst sees absolute errors in growth percentage points, scaled error improvement, paired quarter differences and how often the candidate helped. |
| Hand off the result | A local HTML report for a reviewer and JSON for a notebook or research pipeline. Include config, code version, source declarations, run status, timing assumptions, exclusions, number of attempted signals and transformations, and quarter-level evidence. |

The first complete example runs on a laptop with public SEC and Wikimedia data. EDGAR acceptance time supplies a source timestamp. Passport’s conservative policy allows use at midnight Eastern on the next business day. A historical Wikimedia daily count becomes eligible two days after its measured date under an **assumed** policy. Downloading that history today supplies evidence for today’s retrieval. It cannot establish the exact count the endpoint served years ago.

## How a reviewer reads the report

The first screen answers three questions. Could this experiment run? Which claims depend on assumed history? Did the signal improve forecasts on the same held-out quarters as the baseline?

| Result | What the reviewer learns |
| --- | --- |
| BLOCKED | A declaration or required review is missing. Show the affected source and what a person needs to supply. |
| INVALID | A clock, lineage or leakage check failed. Identify the offending rows or transformation. |
| OK | The experiment cleared the required checks. Show a separate statistical outcome and the evidence behind it. |

For v0.1, use eight distinct test quarters as the proposed minimum for comparison. Below that, report INSUFFICIENT_DATA. From eight through fifteen, report INDICATIVE_ONLY with each paired result. From sixteen onward, average multiple origins within each quarter and use a moving-block interval with blocks of at least four quarters. SKILL_OBSERVED requires improvement beyond the configured margin and an interval that supports positive improvement. Otherwise report NO_EVIDENCE_OF_SKILL. Print the margin, baseline, sample size and trial count alongside the outcome. A short series and repeated experimentation limit the claim even when the observed improvement is large.

## Release acceptance

1. **Reproduce the Etsy case offline.** From recorded inputs, another analyst can recover both Q3 2025 figures and navigate from each to the filing, retrieval and timing policy. A cutoff before the later filing returns the earlier vintage. Adding the later filing cannot alter that result.
2. **Demonstrate refusal.** Remove a required declaration and the CLI returns BLOCKED before statistics. Break a derived row’s input timing and it returns INVALID. A library override carries its explicit reason into the run log and report.
3. **Demonstrate a fair forecast.** A partial-quarter forecast uses the same elapsed window for the prior-year comparison. Every training value meets its cutoff. Purging excludes overlapping periods. A synthetic future-target signal fails eligibility at every origin.
4. **Explain every scored quarter.** The report exposes the eligible window, days covered, origin, target vintage, model and baseline errors, and paired difference. Multiple origins for a quarter contribute one quarter to inference.
5. **Make the result portable.** Run the documented example from a clean installation, produce matching HTML and JSON results from identical evidence and configuration, and exercise the offline workflow in CI. Document undefined comparisons, including zero baseline error, without manufacturing a skill score.

## Delivery scope and decisions

**Working today.** Local initialization, unsigned passports, declaration checks, raw storage, EDGAR collection and filing-vintage inspection. The Etsy deck demonstrates the filing comparison. The full signal experiment remains to be built.

**Remaining v0.1 build order.** First implement and test as-of selection and timing evidence. Then add Wikimedia and replay both sources offline. Add fiscal alignment and forecast eligibility before fitting baselines or scoring. Finish with integrity checks, report generation and a clean-install walkthrough. SEC and Wikimedia access are keyless. The human review requirement applies before signal testing.

**Decisions before scoring.** Specify the first candidate model and features, the primary comparison baseline, the improvement margin, and the treatment of undefined ratios. Freeze those choices for the example before inspecting its test results. Record the bootstrap settings and seed for replay. These choices affect the interpretation of skill and remain open to the product owner.

**After v0.1.** The architecture proposes panel drift checks, multiple-comparison control, another signal source and a locked holdout for v0.2. Plugin guidance and reviewer exports follow in v0.3. A hosted service, pricing model and trading workflow would each need a separate product decision. The initial deliverable is the local Python library, CLI and evidence report.

For implementation details, see the [architecture specification](architecture-spec.md) and [milestone tracker](roadmap.md). For adoption hypotheses and comparable products, see the [fintech research](fintech-research.md).
