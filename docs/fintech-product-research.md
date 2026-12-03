# Where a fintech team would use Passport

## Product decision

Start with **fundamentals reconciliation for investment-data engineers**. At the end of a warehouse refresh, check a desk's quarterly numbers against the filing vintage appropriate to that dataset. Return the exceptions and enough evidence for a researcher to decide whether to accept the change, repair the pipeline or preserve both histories. The buyer hypothesis is a head of investment data or research engineering who already spends staff time on these incidents. A filing search interface alone leaves that work with the customer.

This is primary-source desk research plus a working product experiment. Vendor documentation establishes available alternatives. The Etsy filings establish one real discrepancy. Buyer urgency, market size, willingness to pay, and time saved still require field evidence.

## Follow an actual incident to its resolution

A warehouse contains $678.026m for Etsy Q3 2025. A later extract shows $624.153m. Both use USD and the same fiscal dates. A schema test passes both. Silently overwriting the first value would change what an earlier model saw. Declaring the later delivery a vendor error would also be premature.

The later 10-Q's discontinued-operations note lists $53.873m of Depop revenue for Q3 2025, exactly the difference. The engineer can send the accession and both values to the dataset owner. For a historical as-reported series, preserve the first value and its availability. For a continuing-operations series, record the later presentation and its effective date. The desk must choose which definition its contract promises. Passport automates detection and evidence retrieval. Reading the note supplied the accounting explanation in this case. [Original filing](https://www.sec.gov/Archives/edgar/data/1370637/000137063725000100/etsy-20250930.htm) · [Later filing, discontinued-operations table](https://www.sec.gov/Archives/edgar/data/1370637/000137063726000092/etsy-20260930.htm)

## Market structure and substitution

| Existing choice | What a team buys or builds | Implication for Passport |
| --- | --- | --- |
| SEC APIs and bulk data | Public submissions and XBRL APIs with nightly archives supply the raw material. Quarterly downloadable tables also expose as-filed face financials. | Distribution of two facts has little differentiation. For large universes, benchmark bulk ingestion before scaling per-ticker pulls. [SEC APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) · [SEC datasets](https://www.sec.gov/dera/data/financial-statement-data-sets.html) |
| EdgarTools | An open-source Python interface covers filings, financial statements and many form types. | A team needing filing exploration already has a broad option. Test whether our exception report reduces investigation work compared with their EdgarTools notebook. [EdgarTools](https://github.com/dgunning/edgartools) |
| Intrinio | Standardized and as-reported financials provide established inputs for analytics and screening. | A team may keep its licensed feed and use a public reference to investigate exceptions. Mapping definitions is the hard part. [Intrinio financials](https://docs.intrinio.com/documentation/web_api/get_fundamental_standardized_financials_v2) |
| SEC-API | A streaming interface delivers filing events to subscribers. | An event-driven trading desk measures latency, coverage and outages. Passport's batch pull and conservative availability policy serve a different purchase decision. [Stream API](https://sec-api.io/docs/stream-api) |
| Warehouse SQL and dbt | Data tests let teams express assertions as queries returning failing records. Engineers already know how to route failures. | This is the strongest day-one substitute. Emit exception rows with financial period, cutoff and evidence so the result fits an existing job. The CLI can be scheduled today. A dbt adapter remains a proposal. [dbt data tests](https://docs.getdbt.com/docs/build/data-tests) |
| Quant research infrastructure | Backtesting teams already have simulation machinery and guidance on look-ahead bias. | Sell confidence in the input vintage only if a quant can replay an earlier run; separate this from claims about investment performance. [QuantConnect research guide](https://www.quantconnect.com/docs/v2/writing-algorithms/key-concepts/research-guide) |
| Data procurement and compliance processes | Industry groups publish alternative-data delivery and diligence materials. A firm's reviewer still assesses rights and permitted use. | Source YAML and review evidence can accompany an investigation. Authenticated approvals and organizational retention controls would be prerequisites for a compliance-led purchase. [FISD council materials](https://github.com/siia-fisd/altdata-council) |

## Which jobs merit investment?

| Segment and trigger | Owner, decision and handoff | Fit today |
| --- | --- | --- |
| Buy-side research data platform, after a fundamentals load or vendor migration | Data engineer checks a mapped extract. Research data owner adjudicates exceptions. Store the report alongside the batch. | Best first pilot. Possible with one local CSV, a dated bundle and existing scheduling. Coverage and differences in units or scope need explicit curation. |
| Fundamental analyst, after a prior quarter changes in a model | Analyst reads the two filings and explains the bridge in an earnings memo. Data engineering preserves the relevant vintages. | Useful reviewer and source of labeled incidents. A CLI-only product is a weak standalone analyst purchase. |
| Systematic equities team, before releasing a research dataset | Quant compares point-in-time and latest histories, identifies when a change entered the feature set, then reruns existing research. | Useful upstream control. Historical availability is modeled; broad issuer coverage, fiscal comparability and independent replay are prerequisites for unattended use. |
| Alternative-data procurement, before extending a trial | Dataset sponsor compares a candidate signal to a preregistered baseline and routes the evidence to a reviewer. | Attractive later if teams supply permitted trial data and decision criteria. The comparative statistical engine in the architecture is still planned. |
| Brokerage and event-driven trading, at filing dissemination | Trading infrastructure needs predictable event delivery, market linkage, monitoring and recovery. | Weak initial fit. A local quarterly batch cannot promise an event service-level objective. |
| Lending or credit underwriting, when borrower financials refresh | Credit analysts reconcile spreads and covenant-specific definitions, often using private borrower reports. | Defer. SEC revenue and operating income cover too little of this job; balance sheets, debt schedules and private-data controls would substantially expand scope. |

## From sample to a production decision

**Available now.** Installation runs an offline verification before asking for a contact identity. A user can submit an extract, produce a versioned JSON exception report and give the scheduler a dedicated exception exit status. Each matched period is evaluated against one reference bundle. Missing reference rows, unit differences, changed amounts and derived quarters have distinct review reasons. The output retains the source declaration state. No customer CSV leaves the process.

**Pilot next.** Start with one nightly job, one owner, USD revenue, directly reported quarters and a short named issuer list. Capture source cutoff, unit scale and whether the customer expects historical or latest presentation. Require replay from a clean machine. Address raw-path relocation, mixed-vintage derived Q4 and coordinated retries before expanding unattended collection. Record false positives caused by mapping or rounding before adding tolerance controls. [Repository audit](usage-audit.md)

**Expand only after repeat use.** If triage dominates staff time, invest in accounting-basis metadata and richer evidence handoffs. If onboarding dominates, add one adapter for the pilot warehouse and a schema mapping. If the team already resolves almost all cases in SQL with a filing link, stop expanding this workflow and test the alternative-data evaluation hypothesis instead.

## Customer research and economics

Ask an engineer to show the last two closed fundamentals incidents and the downstream job affected. Ask the analyst which financial statement definition resolved each incident. Ask the platform owner who was paged, whether the correction changed a research artifact, and who could approve adoption. Ask for redacted columns or invented amounts with the real schema. Vendor credentials and proprietary source dumps are unnecessary.

Run a side-by-side trial on the same permitted extract using the team's current process and Passport. Include a genuine source revision, a unit error, a missing reference, a derived quarter and unchanged controls. Have the reviewer label the cause before comparing outcomes. Measure time to first verified install, minutes to correct disposition, exception precision, unsupported periods and repeatability at a fixed cutoff. Keep the raw counts and denominators. A tool that surfaces more alerts can still cost the team more time.

Suggested decision gates, **targets for a pilot**: two independent reviewers reproduce each supported case; all seeded unit and missing-reference cases surface; median investigation time falls by at least half against the recorded baseline; one owner schedules a second extract without our help. Record misses and analyst time spent on false positives. Estimate monthly value as incidents per month × net minutes saved per incident × loaded hourly cost / 60, less recurring operating cost. Obtain inputs from the team. This study establishes neither a price nor market demand.

**Most valuable input from the founder:** one named type of first customer, one redacted warehouse row or schema with its intended accounting definition, and an introduction to the person who resolved the last discrepancy. The product can be evaluated with the included data while those conversations are arranged.
