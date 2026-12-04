# Investigate a financial data incident

Run `passport start` and choose **Explore offline example**. Passport opens a separate practice desk with an Etsy discrepancy ready for review. To investigate your actual watchlist, open its directory with `passport start --account ./research-demo`. You can revisit **Workspace setup** from the live desk at any time.

Click **Investigate filing** on the Etsy discrepancy. The filing reports $624.153m of consolidated revenue. A discontinued-operations revenue fact in the Depop context reports $53.873m for the same three months, exactly the difference from the $678.026m warehouse row. The page labels this a candidate explanation. Open the filing, verify the note and decide which definition the warehouse promises. Open **Assign, escalate or resolve** to record the owner and decision. **Download incident brief** creates a read-only HTML file for that case, including findings, source links and handoff history.

![An Etsy incident with the checked filing amount and the matching Depop disclosure](images/investigation-desk.png)

## Data access and verification

- The Etsy filing is packaged with the installation. Other qualifying incidents use the issuer CIK and accession from the selected observation to fetch the SEC archive index and its extracted XBRL instance. Set PASSPORT_USER_AGENT to an identifying name and contact email for live requests. SEC access requires no API key. The project retains live response receipts before parsing.
- The investigator can corroborate a directly reported USD revenue or operating income amount using a consolidated US-GAAP fact in the exact issuer, fiscal period and source tag. For revenue decreases it additionally checks a tagged discontinued-operations amount. A single period-matched group that bridges the difference is a candidate for review. The current rule does not attribute other causes such as acquisitions, currency changes or corrections.
- Missing coverage, unit changes and derived quarters return investigation guidance. An ambiguous document or insufficient disclosure leaves the cause unresolved. Transport or configuration errors are surfaced as failed requests and can be retried. Investigation and research answers do not change the incident state or source declarations.
- Each completed investigation is retained in the local watch database. The desk and exported brief show the latest one. Evidence includes the filing accession, XBRL context and fact IDs when available, receipt timestamp and document hash. Live response bytes and retrieval events remain in the project store.
- Use `passport watch --account research-demo investigate 1` for structured output. The existing `watch review` command exports a read-only snapshot for the account. The interactive desk binds to loopback and is intended for an individual operator. Stop it with Ctrl-C.

## Ask a question using a model

The SEC investigation and browser handoffs work without a model. In **Workspace setup → Model questions**, enter your own key and model to enable questions for this account. For a single CLI-launched session, supply your own OPENAI_API_KEY and set PASSPORT_OPENAI_MODEL to a model your account can use with structured outputs on the Responses API. Then run:

```sh
passport watch --account research-demo desk --enable-ai
```

After investigating a case, ask “What would I need to confirm before approving a backfill?” The form sends the question and a bounded packet of incident amounts, filing identifiers, timing, declaration status and available investigation evidence. The backend requests store=false. The reviewer initiates each billable request. Owner notes, project paths and the full filing stay out of the packet. A response must cite supplied sections. The desk labels it model commentary and retains the cited packet sections alongside the answer. A citation identifies the input used; the reviewer still assesses whether the conclusion follows. [OpenAI Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create)

## Pilot evidence

The offline Etsy case demonstrates an exact reconciliation. In a live Apple smoke test, an intentionally altered warehouse amount was $1 above the selected filing value for the quarter ended June 27, 2026. The investigator corroborated the reference amount from accession 0000320193-26-000020 and left the cause unresolved. The $1 discrepancy was synthetic. It does not indicate an issue with Apple's filing.

## Check which instrument a ticker identifies

Open an incident, expand **Check instrument identifiers**, choose an OpenFIGI exchange code and click **Look up identifiers**. For example, a vendor may identify a security by FIGI while the filing feed is keyed by issuer and ticker. The returned listing and share-class identifiers help a reviewer inspect that join. The lookup sends the ticker, exchange code and equity filter to OpenFIGI when requested. The default US filter queries listed equities. No account or API key is required.

From the terminal, use `passport watch --account research-demo instruments 1 --exchange US`. The JSON includes all returned candidates, the submitted query, retrieval timestamp, fetch ID and response hash. The desk and downloaded brief show the latest completed lookup. Multiple candidates remain available for manual review. No match means no listed equity was returned under those filters. Service failures surface separately. The public service rate-limits anonymous calls. Results reflect current mappings and do not establish historical issuer identity. [OpenFIGI mapping API](https://www.openfigi.com/api/documentation)

## Enable GLEIF and ntfy

**GLEIF is immediately available.** In an incident, open **Check legal entity and parents**, enter the legal name and click **Search GLEIF**. Or run `passport watch --account research-demo entities 1 --name Etsy`. Results include up to five candidates, the provider's total count, LEI, registration status, jurisdiction and links to available direct/ultimate parent information or reporting exceptions. A reporting exception means the provider documents an exception to reporting the parent. Review the candidates before relying on a match. No API key or signup is needed. The latest result is retained in the account desk and exported brief. [GLEIF API documentation](https://api.gleif.org/docs)

**ntfy requires a destination you control.** Subscribe your phone or desktop client to the same server and topic you intend to use. For a private desk use an access-controlled topic and a token with publish access. In **Workspace setup → Phone alerts**, enter the topic URL, send a test, then confirm receipt on the setup page. For terminal setup, in the account directory's `.env.local` (for example `research-demo/.env.local`), add these settings alongside any existing entries:

```dotenv
NTFY_TOPIC_URL=https://ntfy.sh/YOUR_TOPIC
NTFY_TOKEN=
```

Set the token if your server requires one. A blank token publishes anonymously when allowed. Process environment values override the file. The topic URL accepts HTTPS or HTTP on loopback for local testing. Check that your subscriber has read access. [Client subscription](https://docs.ntfy.sh/subscribe/phone/) · [Publish API](https://docs.ntfy.sh/publish/)

```sh
export PASSPORT_ACCOUNT="$PWD/research-demo"
passport watch alerts test
passport watch alerts enable
passport watch alerts status
```

Test sends one test message to the configured topic. Enable activates delivery for **future** new incidents and escalations in this account. An enabled one-shot or recurring watch run attempts pending deliveries. Escalating from the browser or CLI attempts delivery immediately. Only the incident ID, ticker and event type are sent. Delivery errors leave committed handoffs and queued messages intact. Run `passport watch alerts flush` to retry immediately. Delivery is at least once; after an interrupted acknowledgment a duplicate is possible. To stop delivery, run `passport watch alerts disable` (also discards unsent messages). Changing topics requires disabling and re-enabling, so old notifications cannot accidentally reach a different topic.
