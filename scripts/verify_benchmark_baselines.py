"""API-only negative controls. Neither baseline returns a statement citation."""

import json
from collections import defaultdict
from datetime import datetime
from decimal import Decimal

from verify_benchmark_corpus import source_bytes
from verify_benchmark_score import eligible, monetary, ratio


def baselines(root, rows, labels, candidates, sources, inventories):
    tags = {
        "revenue": [
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "Revenues",
            "SalesRevenueNet",
        ],
        "operating_income": ["OperatingIncomeLoss"],
    }
    facts = defaultdict(list)
    for source in sources.values():
        if "/companyconcept/" not in source["url"] or source["http_status"] != 200:
            continue
        obj = json.loads(source_bytes(root, source), parse_float=Decimal)
        for v in obj["units"].get("USD", []):
            if v.get("start"):
                facts[str(obj["cik"]).zfill(10), obj["tag"], v["start"], v["end"]].append(v)
    # The clock table uses only SEC submissions, never the gold candidate classifications.
    clocks = {}
    from datetime import date

    from passport.connectors.edgar import usable_time

    for source in sources.values():
        if "/submissions/" not in source["url"] or source["http_status"] != 200:
            continue
        data = json.loads(source_bytes(root, source))
        filings = data.get("filings", {}).get("recent", data)
        for a, d, ts in zip(
            *(filings[k] for k in ("accessionNumber", "filingDate", "acceptanceDateTime")),
            strict=True,
        ):
            if ts:
                accepted = datetime.fromisoformat(ts)
                clocks[a] = usable_time(date.fromisoformat(d), accepted), accepted
    reports = {}
    for name in ("lookahead_latest_captured", "cutoff_eligible_api"):
        outputs = []
        graded = 0
        correct_value = 0
        correct_accession = 0
        for row in rows.values():
            f = row["fiscal_key"]
            choices = {}
            allowed = set(inventories[row["inventory_id"]]["accessions"])
            for tag in tags[f["metric"]]:
                for fact in facts[f["cik"], tag, f["period_start"], f["period_end"]]:
                    acc = fact["accn"]
                    if acc not in allowed or acc not in clocks:
                        continue
                    if name == "cutoff_eligible_api" and not eligible(
                        clocks[acc][0].isoformat(), row["effective_cutoff"], row["comparator"]
                    ):
                        continue
                    choices.setdefault(acc, {}).setdefault(tag, set()).add(
                        Decimal(str(fact["val"]))
                    )
            ident = row["input_id"]
            label = labels[ident]
            obs = {"input_id": ident, "accession": None, "value_usd": None, "proof": "unavailable"}
            if choices:
                best = max(clocks[a] for a in choices)
                winners = [a for a in choices if clocks[a] == best]
                if len(winners) == 1:
                    acc = winners[0]
                    vals = next(iter(choices[acc].values()))
                    if len(vals) == 1:
                        value = format(next(iter(vals)), "f")
                        status, delta = monetary(row, value)
                        obs.update(
                            accession=acc,
                            value_usd=value,
                            status=status,
                            delta_usd=format(delta, "f"),
                        )
            if label["gradeability"] == "numeric":
                graded += 1
                correct_value += obs["value_usd"] is not None and Decimal(
                    obs["value_usd"]
                ) == Decimal(label["reported_value_usd"])
                correct_accession += (
                    obs["accession"] == candidates[label["selected_candidate_id"]]["accession"]
                )
            outputs.append(obs)
        reports[name] = {
            "value_accuracy": ratio(correct_value, graded),
            "accession_accuracy": ratio(correct_accession, graded),
            "returned": sum(x["accession"] is not None for x in outputs),
            "outputs": outputs,
            "universe": "expanded inputs",
            "proof": "unavailable",
        }
    return reports
