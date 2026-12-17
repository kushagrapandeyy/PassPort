"""The judge uses hand-constructed reports, independently of production selection."""

import json
import shutil
import sys
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from verify_benchmark_corpus import validate, validate_records  # noqa: E402
from verify_benchmark_score import meets, monetary, score  # noqa: E402


def example():
    fiscal = dict(
        cik="0000000123",
        metric="revenue",
        interval_kind="annual",
        period_start="2020-01-01",
        period_end="2020-12-31",
    )
    cutoff = "2022-02-12T05:00:00Z"
    row = dict(
        input_id="sample",
        event_id="event",
        fiscal_key=fiscal,
        effective_cutoff=cutoff,
        comparator="<=",
        clock_policy_id="clock",
        inventory_id="inventory",
        series_id="edgar:ABC:revenue:annual",
        submitted_value="101",
        submitted_unit="USD",
        rounded_to=None,
    )
    sources = {k: dict(url=k, sha256=k * 64) for k in ("a", "b", "c")}
    sources["a"]["url"] = "filing/R3.htm"
    sources["c"]["url"] = "filing/first-index.htm"
    loc = dict(
        statement_url=sources["a"]["url"],
        row=3,
        numeric_column=1,
        row_label="Total revenue",
        fiscal_column_label="Dec. 31, 2020",
        period_start=fiscal["period_start"],
        period_end=fiscal["period_end"],
        scope="consolidated",
        unit="USD",
        namespace="gaap",
        tag="Revenues",
        context_id="context1",
        fact_id="fact1",
        reported_text="100",
        decimals="0",
        value_usd="100",
        statement_source_id="a",
        instance_source_id="b",
        table="table.report",
        scale=0,
    )
    candidate = dict(
        accession="first",
        locator=loc,
        accepted_at="2021-02-10T22:00:00Z",
        usable_from="2021-02-11T05:00:00Z",
    )
    gold = dict(
        input_id="sample",
        selection_id="s",
        gradeability="numeric",
        selected_candidate_id="winner",
        expected_outcome="VALUE_MISMATCH",
        reported_value_usd="100",
        expected_delta_usd="1",
    )
    ref = dict(
        accession="first",
        statement_url=sources["a"]["url"],
        filing_url=sources["c"]["url"],
        locator_kind="xbrl_fact",
        instance_url="b",
        statement_row=3,
        statement_column=2,
        line_label="Total revenue",
        fiscal_column="Dec. 31, 2020",
        period_start=fiscal["period_start"],
        period_end=fiscal["period_end"],
        scope="consolidated",
        unit="USD",
        namespace="gaap",
        tag="Revenues",
        context_id="context1",
        fact_id="fact1",
        display="100",
        decimals=0,
        value_usd="100.00",
        accepted_at=candidate["accepted_at"],
        usable_from=candidate["usable_from"],
        dimensions=[],
        corroborated=True,
        receipts=sources,
        numeric_column=1,
        table="table.report",
        display_scale=0,
    )
    actual = dict(
        series_id=row["series_id"],
        period_start=fiscal["period_start"],
        period_end=fiscal["period_end"],
        status="VALUE_MISMATCH",
        reason_code="VALUE_MISMATCH",
        reference=ref,
        delta_usd="1",
        selection_state="exact",
    )
    return (
        {"sample": row},
        {"sample": gold},
        {"winner": candidate},
        {"inventory": {"accessions": ["first", "second"]}},
        {"event": {"event_type": "unchanged", "event_id": "event"}},
        sources,
        [("sample", actual)],
    )


@pytest.mark.parametrize(
    ("expected", "actual", "bucket"),
    [
        ("MATCH_EXACT", "MATCH_EXACT", "TN"),
        ("VALUE_MISMATCH", "VALUE_MISMATCH", "TP"),
        ("MATCH_EXACT", "VALUE_MISMATCH", "FP"),
        ("VALUE_MISMATCH", "MATCH_EXACT", "FN"),
    ],
)
def test_manual_confusion(expected, actual, bucket):
    args = example()
    args[1]["sample"]["expected_outcome"] = expected
    args[-1][0][1]["status"] = actual
    report, _, _, errors = score(*args)
    assert report["numeric_confusion"][bucket] == 1
    assert bool(errors) == (expected != actual)


@pytest.mark.parametrize(
    "failure",
    [
        "wrong accession",
        "wrong locator",
        "wrong delta",
        "missing winner",
        "duplicate",
        "future",
        "undeclared",
        "review numeric",
        "abstention",
        "invalid",
    ],
)
def test_hard_failures_and_missing(failure):
    args = example()
    output = args[-1][0][1]
    ref = output["reference"]
    if failure == "wrong accession":
        ref["accession"] = "second"
    if failure == "wrong locator":
        ref["context_id"] = "context2"
    if failure == "wrong delta":
        output["delta_usd"] = "-1"
    if failure in ("missing winner", "abstention"):
        output.update(reference=None, status="REVIEW_EVIDENCE", selection_state="unresolved")
    if failure == "duplicate":
        args[-1].append(deepcopy(args[-1][0]))
    if failure == "future":
        ref["usable_from"] = "2023-02-10T05:00:00Z"
    if failure == "undeclared":
        ref["accession"] = "third"
    if failure == "review numeric":
        args[1]["sample"].update(
            gradeability="mandatory_review",
            selected_candidate_id=None,
            allowed_review_reasons=["REVIEW_EVIDENCE"],
            expected_outcome="REVIEW_EVIDENCE",
        )
    if failure == "invalid":
        output["status"] = "INCORRECT"
    report, _, _, errors = score(*args)
    if failure in ("abstention", "missing winner"):
        assert report["selection_counts"] == {"missing": 1}
        assert report["mismatch_recall_all"]["rate"] == 0
        assert report["numeric_coverage_gradeable"]["denominator"] == 1
    else:
        assert errors
    if failure == "wrong accession":
        assert report["selection_counts"] == {"wrong": 1}
    if failure == "review numeric":
        assert {"numeric_on_review", "winner_on_no_winner"} <= {e["code"] for e in errors}


def test_independent_rounding_and_gates():
    row = dict(submitted_value="1.2", submitted_unit="USDk", rounded_to="0.1")
    assert monetary(row, "1250") == ("MATCH_ROUNDED", Decimal("-50"))
    assert monetary(row, "1200") == ("MATCH_EXACT", Decimal(0))
    assert monetary(row, "1350") == ("VALUE_MISMATCH", Decimal("-150"))
    row.update(submitted_value="123456789012345678901234567890.12345678", rounded_to=None)
    assert monetary(row, "123456789012345678901234567890123.456779")[1] == Decimal(".000001")
    assert meets(17, 20, "0.85")
    assert not meets(16, 20, "0.85")
    assert not meets(0, 0, "0.85")
    assert not meets(9, 9, "0.75", 10)


def test_duplicate_input_variants_preserved_and_deduplicated():
    args = example()
    args[0]["second"] = dict(args[0]["sample"], input_id="second", submitted_value="101.00")
    args[1]["second"] = dict(args[1]["sample"], input_id="second")
    args[-1].append(("second", deepcopy(args[-1][0][1])))
    report, rows, _, errors = score(*args)
    assert not errors and len(rows) == 2 and report["denominators"]["G"] == 1
    args[-1][1][1]["candidate_trace"] = []
    assert "input_dependent_selection" in {e["code"] for e in score(*args)[3]}


def test_smoke_manifest_receipts_and_disputed_denominator():
    corpus = validate(SCRIPTS.parent / "benchmarks/verify/v1/smoke")
    assert len(corpus.tables["sources"]) >= 30
    assert all(r["gradeability"] == "disputed" for r in corpus.tables["labels"].values())


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("instance_url", "filing/R3.htm"),
        ("filing_url", "b"),
        ("locator_kind", "html_cell"),
        ("corroborated", "false"),
        ("receipts", []),
    ],
)
def test_receipts_must_identify_the_claimed_document(field, value):
    args = example()
    args[-1][0][1]["reference"][field] = value
    report, _, _, errors = score(*args)
    assert report["proof_completeness"]["count"] == 0
    assert "wrong_locator" in {e["code"] for e in errors}


def test_development_intake_issuer_cannot_enter_final():
    corpus = validate(SCRIPTS.parent / "benchmarks/verify/v1/smoke")
    event = next(iter(corpus.tables["events"].values()))
    event.update(cik="0001279704", split="final")
    corpus.manifest["counts"]["by_split"] = {"final": 1}
    with pytest.raises(ValueError, match="seen issuer in final"):
        validate_records(corpus)


def test_qualified_xbrl_locator_requires_context():
    corpus = validate(SCRIPTS.parent / "benchmarks/verify/v1/smoke")
    winner = next(k for k in corpus.tables["candidates"].values() if k["locator"])
    winner["locator"]["context_id"] = None
    with pytest.raises(ValueError, match="incomplete locator identity"):
        validate_records(corpus)


def test_gradeable_label_requires_its_reviewers_human_agreement(tmp_path):
    root = tmp_path / "corpus"
    shutil.copytree(SCRIPTS.parent / "benchmarks/verify/v1/smoke", root)
    corpus = validate(root)
    label = next(iter(corpus.tables["labels"].values()))
    label.update(
        gradeability="mandatory_review",
        allowed_review_reasons=["REVIEW_EVIDENCE"],
        reviewer_ids=["one", "two"],
    )
    path = root / "decisions" / (label["decision_id"] + ".json")
    decision = json.loads(path.read_bytes())
    decision["reviewers"] = [
        {"id": "one", "reviewed_at": "2026-12-17"},
        {"id": "two", "reviewed_at": "2026-12-17", "verdict": "agreed"},
        {"id": "unrelated", "reviewer_kind": "human", "verdict": "agreed"},
    ]
    path.write_text(json.dumps(decision))
    with pytest.raises(ValueError, match="documented human"):
        validate_records(corpus)
    decision["reviewers"][0].update(reviewer_kind="human", verdict="disagreed")
    path.write_text(json.dumps(decision))
    with pytest.raises(ValueError, match="documented human"):
        validate_records(corpus)
    decision["reviewers"][0]["verdict"] = "agreed"
    path.write_text(json.dumps(decision))
    validate_records(corpus)


def test_verifier_receipts_survive_withholding_adjudication(tmp_path):
    from verify_benchmark_runtime import execute, materialize, offline

    root = SCRIPTS.parent / "benchmarks/verify/v1/smoke"
    tables = validate(root).tables
    inputs, sources, inventories = (tables[name] for name in ("inputs", "sources", "inventory"))
    evidence = tmp_path / "evidence"
    for relative in {
        "fixture-edgar.yaml",
        *(s["raw_path"] for s in sources.values() if s["raw_path"]),
    }:
        destination = evidence / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / relative, destination)
    runs = []
    with offline():
        for number, sidecar in enumerate((root, evidence)):
            project = tmp_path / f"archive-{number}"
            ids = materialize(project, sidecar, inputs, sources, inventories)
            results, errors = execute(inputs, project, ids)
            assert not errors and len(results) == 6
            runs.append(results)
    assert runs[0] == runs[1]
