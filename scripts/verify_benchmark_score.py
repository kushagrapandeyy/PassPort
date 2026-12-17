"""Judge frozen input, candidate and label records independently of the verifier."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

NUMERIC = {"MATCH_EXACT", "MATCH_ROUNDED", "VALUE_MISMATCH"}
REVIEW = {
    "MISSING_REFERENCE",
    "REVIEW_DERIVED",
    "REVIEW_AMBIGUOUS",
    "REVIEW_EVIDENCE",
    "UNKNOWN_SERIES",
    "UNIT_MISMATCH",
}
UNITS = {"USD": 0, "USDk": 3, "USDm": 6}


def canonical(obj):
    return (
        json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
        + "\n"
    ).encode()


def monetary(row, reference):
    values = [Decimal(row["submitted_value"]), Decimal(reference)]
    if row["rounded_to"] is not None:
        values.append(Decimal(row["rounded_to"]))
    with localcontext() as context:
        scale = UNITS[row["submitted_unit"]]
        context.prec = (
            max(v.adjusted() for v in values)
            - min(v.as_tuple().exponent for v in values)
            + 10
            + scale
        )
        amount, filed = values[0].scaleb(scale), values[1]
        rounded = filed
        if len(values) == 3:
            quantum = values[2].normalize().scaleb(scale)
            if quantum <= 0 or quantum.as_tuple().digits != (1,):
                raise ValueError("invalid rounding quantum")
            rounded = filed.quantize(quantum, rounding=ROUND_HALF_EVEN)
        if amount == filed:
            status = "MATCH_EXACT"
        elif amount == rounded:
            status = "MATCH_ROUNDED"
        else:
            status = "VALUE_MISMATCH"
        return status, amount - filed


def ratio(count, total):
    return {
        "count": count,
        "denominator": total,
        "rate": count / total if total else None,
        "undefined_reason": None if total else "empty denominator",
    }


def meets(count, total, floor, minimum=1):
    return total >= minimum and Decimal(count) >= Decimal(floor) * total


def bin_status(status):
    if status in {"MATCH_EXACT", "MATCH_ROUNDED"}:
        return "match"
    if status == "VALUE_MISMATCH":
        return "mismatch"
    if status in REVIEW:
        return "review"
    return "failed"


def eligible(when, cutoff, comparator):
    a, b = datetime.fromisoformat(when), datetime.fromisoformat(cutoff)
    return a <= b if comparator == "<=" else a < b


def proof_errors(ref, candidate, sources):
    """Compare the reference to the independently transcribed cell and byte receipts."""
    if not ref or not candidate or not candidate["locator"]:
        return ["missing_required_proof"]
    loc = candidate["locator"]
    mapping = {
        "statement_url": "statement_url",
        "statement_title": "statement_title",
        "row": "statement_row",
        "row_label": "line_label",
        "fiscal_column_label": "fiscal_column",
        "period_start": "period_start",
        "period_end": "period_end",
        "scope": "scope",
        "unit": "unit",
        "namespace": "namespace",
        "tag": "tag",
        "context_id": "context_id",
        "fact_id": "fact_id",
        "reported_text": "display",
        "numeric_column": "numeric_column",
        "table": "table",
        "scale": "display_scale",
    }
    bad = [field for field, returned in mapping.items() if loc.get(field) != ref.get(returned)]
    if ref.get("statement_column") != loc.get(
        "column", loc.get("table_column", loc["numeric_column"] + 1)
    ):
        bad.append("numeric_column")
    if str(ref.get("decimals")) != str(loc["decimals"]):
        bad.append("decimals")
    if ref.get("dimensions") != [] or ref.get("corroborated") is not True:
        bad.append("consolidation")
    if Decimal(str(ref.get("value_usd"))) != Decimal(loc["value_usd"]):
        bad.append("value_usd")
    if not all(
        ref.get(k) and datetime.fromisoformat(ref[k]) == datetime.fromisoformat(candidate[k])
        for k in ("accepted_at", "usable_from")
    ):
        bad.append("clock")
    receipts = ref.get("receipts", {})
    if not isinstance(receipts, dict):
        return [*bad, "source_receipts"]
    received = {(r["url"], r["sha256"]) for r in receipts.values()}
    known = {(s["url"], s["sha256"]) for s in sources.values() if s.get("sha256")}
    if not received or not received <= known:
        bad.append("source_receipts")
    filing_url = (
        loc["statement_url"].rsplit("/", 1)[0] + "/" + candidate["accession"] + "-index.htm"
    )
    if ref.get("filing_url") != filing_url:
        bad.append("filing_url")
    kind = loc.get("locator_kind", "xbrl_fact")
    if ref.get("locator_kind") != kind:
        bad.append("locator_kind")
    required_urls = {filing_url, loc["statement_url"]}
    if kind != "html_cell":
        instance = sources.get(loc.get("instance_source_id"), {})
        if not instance or ref.get("instance_url") != instance["url"]:
            bad.append("instance_url")
        required_urls.add(ref.get("instance_url"))
    if None in required_urls or not required_urls <= {u for u, _ in received}:
        bad.append("missing_source_receipt")
    for key in ("statement_source_id", "instance_source_id"):
        if loc.get(key) and (sources[loc[key]]["url"], sources[loc[key]]["sha256"]) not in received:
            bad.append(key)
    return bad


def score(inputs, labels, candidates, inventories, events, sources, outputs):
    """outputs is a sequence of (input_id, row) pairs so duplicates stay detectable."""
    index = defaultdict(list)
    for ident, output in outputs:
        index[ident].append(output)
    errors = [
        {"code": "unexpected_output", "input_id": i} for i in sorted(index.keys() - inputs.keys())
    ]
    rows = []
    selections = defaultdict(list)
    unique = {}
    totals = Counter(
        dict.fromkeys(
            (
                "N",
                "G",
                "M",
                "numeric",
                "review",
                "aborted",
                "gradeable_numeric",
                "valid_numeric",
                "true_mismatch",
            ),
            0,
        )
    )
    slices = defaultdict(Counter)
    matrix = defaultdict(Counter)
    confusion = Counter()
    for ident, row in sorted(inputs.items()):
        gold = labels[ident]
        fiscal = row["fiscal_key"]
        event = events[row["event_id"]]
        sel_key = (
            canonical(fiscal),
            row["effective_cutoff"],
            row["comparator"],
            row["clock_policy_id"],
            row["inventory_id"],
        )
        headline = (
            *sel_key,
            Decimal(row["submitted_value"]),
            row["submitted_unit"],
            Decimal(row["rounded_to"]) if row["rounded_to"] else None,
        )
        repeats = headline in unique
        unique.setdefault(headline, ident)
        result = index[ident]
        actual = result[0] if len(result) == 1 and isinstance(result[0], dict) else {}
        state, ref = actual.get("status"), actual.get("reference")
        if not isinstance(state, str):
            state = None
        issues = []
        if (
            len(result) != 1
            or state not in NUMERIC | REVIEW
            or ref is not None
            and not isinstance(ref, dict)
        ):
            issues.append("infrastructure_error")
            ref = None
        if actual and any(
            actual.get(k) != v
            for k, v in {
                "series_id": row["series_id"],
                "period_start": fiscal["period_start"],
                "period_end": fiscal["period_end"],
            }.items()
        ):
            issues.append("infrastructure_error")
        grade = gold["gradeability"]
        winner = candidates.get(gold["selected_candidate_id"])
        accession = ref.get("accession") if ref else None
        selection = "missing" if not accession else "exact"
        incomplete = []
        try:
            for traced in actual.get("candidate_trace", []):
                if traced["accession"] not in inventories[row["inventory_id"]]["accessions"]:
                    issues.append("undeclared_reference")
                if traced.get("usable_from") and not eligible(
                    traced["usable_from"], row["effective_cutoff"], row["comparator"]
                ):
                    issues.append("future_reference")
            if ref is not None:
                if accession not in inventories[row["inventory_id"]]["accessions"]:
                    issues.append("undeclared_reference")
                if ref.get("usable_from") and not eligible(
                    ref["usable_from"], row["effective_cutoff"], row["comparator"]
                ):
                    issues.append("future_reference")
                if winner and accession != winner["accession"]:
                    selection = "wrong"
                    issues.append("wrong_winner")
                if winner and accession == winner["accession"]:
                    incomplete = proof_errors(ref, winner, sources)
                    if incomplete:
                        selection = "wrong"
                        issues.append("wrong_locator")
                if not winner and grade != "disputed":
                    issues.append("winner_on_no_winner")
            if state in NUMERIC:
                if grade == "mandatory_review":
                    issues.append("numeric_on_review")
                if (
                    not ref
                    or incomplete
                    or selection != "exact"
                    or (not winner and grade != "disputed")
                    or actual.get("selection_state") != "exact"
                ):
                    issues.append("missing_required_proof")
                if grade == "numeric":
                    if (
                        state != gold["expected_outcome"]
                        or not ref
                        or Decimal(ref["value_usd"]) != Decimal(gold["reported_value_usd"])
                    ):
                        issues.append("wrong_numeric")
                    if Decimal(actual["delta_usd"]) != Decimal(gold["expected_delta_usd"]):
                        issues.append("wrong_delta")
            elif (
                grade == "mandatory_review"
                and actual.get("reason_code") not in gold["allowed_review_reasons"]
            ):
                issues.append("disallowed_review")
        except (KeyError, ValueError, TypeError, ArithmeticError):
            issues.append("infrastructure_error")
        signature = canonical(
            {
                k: actual.get(k)
                for k in (
                    "candidate_trace",
                    "reference",
                    "selection_state",
                    "inventory_state",
                    "inventory_id",
                )
            }
        )
        selections[sel_key].append(
            (gold["selection_id"], bool(winner), selection, signature, grade)
        )
        for issue in sorted(set(issues)):
            errors.append({"input_id": ident, "code": issue})
        rows.append(
            {
                "input_id": ident,
                "selection_id": gold["selection_id"],
                "expected": gold["expected_outcome"],
                "gradeability": grade,
                "actual": state,
                "actual_row": actual,
                "selection": selection,
                "proof_errors": incomplete,
                "errors": sorted(set(issues)),
                "headline_input_id": unique[headline],
            }
        )
        if repeats or grade == "disputed":
            continue
        group = bin_status(state)
        expected = bin_status(gold["expected_outcome"]) if grade == "numeric" else "review"
        matrix[expected][group] += 1
        good = state in NUMERIC and not issues
        flags = dict(
            N=1,
            G=int(grade == "numeric"),
            M=int(expected == "mismatch"),
            numeric=int(state in NUMERIC),
            review=int(state in REVIEW),
            aborted=int(group == "failed"),
            gradeable_numeric=int(state in NUMERIC and grade == "numeric"),
            valid_numeric=int(
                state in NUMERIC
                and grade == "numeric"
                and not set(issues)
                & {
                    "missing_required_proof",
                    "wrong_locator",
                    "infrastructure_error",
                    "wrong_winner",
                    "future_reference",
                    "undeclared_reference",
                }
            ),
            true_mismatch=int(good and group == expected == "mismatch"),
        )
        totals.update(flags)
        for key in (
            f"issuer/{fiscal['cik']}",
            f"event_type/{event['event_type']}",
            f"metric/{fiscal['metric']}",
            f"interval_kind/{fiscal['interval_kind']}",
            f"event/{event['event_id']}",
        ):
            slices[key].update(flags)
        if state in REVIEW:
            slices[f"review_reason/{actual.get('reason_code')}"].update(flags)
        if state in NUMERIC and grade == "numeric":
            confusion[
                {
                    ("mismatch", "mismatch"): "TP",
                    ("match", "match"): "TN",
                    ("mismatch", "match"): "FN",
                    ("match", "mismatch"): "FP",
                }[(expected, group)]
            ] += 1
    selections_out = []
    for group in selections.values():
        s_id, has_winner, selection, _, grade = group[0]
        if len({r[3] for r in group}) != 1:
            errors.append({"selection_id": s_id, "code": "input_dependent_selection"})
            selection = "wrong"
        selections_out.append(
            {
                "selection_id": s_id,
                "gradeability": grade,
                "has_gold_winner": has_winner,
                "result": selection,
            }
        )
    sel_counts = Counter(
        r["result"]
        for r in selections_out
        if r["has_gold_winner"] and r["gradeability"] != "disputed"
    )
    report = {
        "denominators": dict(totals),
        "expanded_inputs": len(rows),
        "deduplicated_inputs": len(unique),
        "gradeabilities_expanded": dict(
            Counter(label["gradeability"] for label in labels.values())
        ),
        "numeric_coverage_gradeable": ratio(totals["gradeable_numeric"], totals["G"]),
        "verified_coverage": ratio(totals["valid_numeric"], totals["G"]),
        "coverage_all": ratio(totals["numeric"], totals["N"]),
        "review_rate_all": ratio(totals["review"], totals["N"]),
        "mismatch_recall_all": ratio(totals["true_mismatch"], totals["M"]),
        "proof_completeness": ratio(
            sum(
                1
                for r in rows
                if r["actual"] in NUMERIC
                and r["input_id"] == r["headline_input_id"]
                and r["gradeability"] != "disputed"
                and not set(r["errors"])
                & {"missing_required_proof", "wrong_locator", "infrastructure_error"}
            ),
            totals["numeric"],
        ),
        "selection_counts": dict(sel_counts),
        "selection_exact_rate": ratio(sel_counts["exact"], sum(sel_counts.values())),
        "numeric_confusion": {k: confusion[k] for k in ("TP", "TN", "FP", "FN")},
        "binary_precision_numeric_subset": ratio(
            confusion["TP"], confusion["TP"] + confusion["FP"]
        ),
        "matrix": dict(matrix),
        "slices": dict(slices),
        "error_counts": dict(Counter(e["code"] for e in errors)),
    }
    return report, rows, sorted(selections_out, key=lambda r: r["selection_id"]), errors
