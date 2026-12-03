# Development release status

**2 December 2026 · 0.1.0.dev0**

| Area | Available in this build | Boundary |
| --- | --- | --- |
| Distribution | MIT source, Python wheel and source archive, npm archive with CLI and MCP executables | Local artifacts; npm/PyPI registry releases pending. Node launcher requires Python 3.11+ and first-run dependency installation. |
| SEC records | Ticker or known CIK, USD revenue and operating income, 10-K/10-Q forms and amendments, timestamp joins and Q4 lineage | Support depends on recognized US-GAAP tags. Foreign forms, arbitrary custom concepts and full filing-text extraction are outside current coverage. |
| Other inputs | English Wikipedia daily user pageviews and user-supplied CSV receipts | Historical pageview availability is modeled. CSV verification starts when Passport reads the file. |
| Point-in-time feeds | Inclusive as-of selection, offline vintages, Parquet, lineage, manifest hashes and source declarations | Local database with one writer. Human reviewers establish source rights. |
| Review | Blocking declaration rules, explicit inspection bundles, Markdown and JSON records, comparison markers | Reviewers are identified by declared names. External signing, multi-tenant access controls and regulatory certification are outside current scope. |
| Agent access | Local MCP stdio discovery and SEC observation queries, optional refresh, bounded responses | Each call targets the operator-selected project and creates a local feed. |
| Signal testing | Architecture and release criteria documented | Walk-forward scoring, leakage selfcheck, statistical outcomes and research reports are planned. |

The Etsy walkthrough checks two versions of a real reported quarter. It demonstrates traceability and record selection. Signal performance and buyer demand remain open research questions.
