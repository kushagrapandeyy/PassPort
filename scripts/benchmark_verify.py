"""Validate and replay a pinned SEC corpus using the installed Passport verifier."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import random
import subprocess
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from verify_benchmark_baselines import baselines
from verify_benchmark_corpus import ROOT, digest, validate
from verify_benchmark_runtime import execute, materialize, offline, snapshot
from verify_benchmark_score import canonical, meets, score


def thresholds(report, corpus, split, checks, errors):
    policy = corpus.policy
    t = corpus.tables
    gates = {}

    def gate(name, passed, observed, required):
        gates[name] = {"passed": bool(passed), "observed": observed, "required": required}

    issue_counts = Counter(e["code"] for e in errors)
    for code in set(policy["zero_required"]) | set(issue_counts):
        gate(code, issue_counts[code] == 0, issue_counts[code], 0)
    for name in policy["hard_required"]:
        gate(name, checks.get(name) is True, checks.get(name), True)
    for field, minimum in (
        ("numeric_coverage_gradeable", policy["gradeable_coverage"]),
        ("mismatch_recall_all", policy["mismatch_recall"]),
    ):
        r = report[field]
        gate(field, meets(r["count"], r["denominator"], minimum), r, minimum)
    proof = report["proof_completeness"]
    gate("proof_completeness", meets(proof["count"], proof["denominator"], "1.0"), proof, "1.0")
    for marginal in policy["marginals"]:
        name = (
            "metric/" if marginal in {"revenue", "operating_income"} else "interval_kind/"
        ) + marginal
        r = Counter(report["slices"].get(name, {}))
        gate(
            name,
            meets(
                r["gradeable_numeric"],
                r["G"],
                policy["marginal_min_coverage"],
                policy["marginal_min_rows"],
            ),
            {"numeric": r["gradeable_numeric"], "gradeable": r["G"]},
            {"min_count": policy["marginal_min_rows"], "min_rate": policy["marginal_min_coverage"]},
        )
    real_reviews = {
        t["labels"][i]["selection_id"]
        for i, r in t["inputs"].items()
        if t["events"][r["event_id"]]["split"] == split
        and t["labels"][i]["gradeability"] == "mandatory_review"
    }
    gate(
        "real_mandatory_reviews",
        len(real_reviews) >= policy["min_real_mandatory_reviews"],
        len(real_reviews),
        policy["min_real_mandatory_reviews"],
    )
    episodes = Counter()
    by_type = {}
    for e in t["events"].values():
        by_type.setdefault(e["event_type"], set()).add((e["cik"], e["episode_id"]))
    for cat, target in policy["event_quotas"].items():
        episodes[cat] = len(by_type.get(cat, ()))
        gate("event_quota/" + cat, episodes[cat] >= target, episodes[cat], target)
    all_issuers = {e["cik"] for e in t["events"].values()}
    final = [e for e in t["events"].values() if e["split"] == "final"]
    for name, n, target in (
        ("issuers", len(all_issuers), policy["min_issuers"]),
        (
            "final_events",
            len({(e["cik"], e["episode_id"]) for e in final}),
            policy["min_final_events"],
        ),
        ("final_issuers", len({e["cik"] for e in final}), policy["min_final_issuers"]),
    ):
        gate(name, n >= target, n, target)
    gate("final_split", split == "final", split, "final")
    return {"passed": all(g["passed"] for g in gates.values()), "checks": gates}


def bootstrap(report, policy):
    counts = [v for k, v in sorted(report["slices"].items()) if k.startswith("issuer/") and v["G"]]
    n = len(counts)
    result = {
        "method": "percentile issuer-cluster resampling",
        "issuer_count": n,
        **policy["bootstrap"],
    }
    if n < 2:
        return {**result, "interval": None, "reason": "fewer than two gradeable issuers"}
    rng = random.Random(result["seed"])
    rates = []
    for _ in range(result["replicates"]):
        sample = rng.choices(counts, k=n)
        rates.append(sum(r["gradeable_numeric"] for r in sample) / sum(r["G"] for r in sample))
    rates.sort()
    return {
        **result,
        "metric": "numeric_coverage_gradeable",
        "interval": [rates[int(len(rates) * 0.025)], rates[int(len(rates) * 0.975) - 1]],
    }


def negative_suite():
    suites = [
        "tests/unit/test_verify_selection.py",
        "tests/integration/test_verify_v1.py",
        "tests/unit/test_verify_input.py",
    ]
    if not all((ROOT / s).is_file() for s in suites):
        return False, "guardrail suite unavailable"
    try:
        process = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", *suites],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=180,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False, "guardrail suite did not complete"
    return process.returncode == 0, process.stdout.strip().splitlines()[-1:] or ["no test summary"]


def artifacts(out, report, rows, selections, gates, errors, env, corpus):
    out.mkdir(parents=True, exist_ok=True)

    def put(name, data):
        (out / name).write_bytes(data)

    for name, data in (("report", report), ("gates", gates), ("environment", env)):
        put(name + ".json", canonical(data))
    for name, data in (("rows", rows), ("selections", selections), ("errors", errors)):
        put(name + ".jsonl", b"".join(canonical(item) for item in data))
    failed = [name for name, g in sorted(gates["checks"].items()) if not g["passed"]]
    card = f"# {corpus.manifest['corpus_id']} benchmark card\n\n"
    card += f"{corpus.manifest['authors_review_mode']}\n\n"
    card += f"Split {report['split']}. Expanded inputs {len(rows)}. "
    card += f"Adjudicated gradeable inputs {report['denominators'].get('G', 0)}. "
    card += (
        f"Mandatory-review and numeric inputs combined {report['denominators'].get('N', 0)}.\n\n"
    )
    card += "Gate " + ("passed" if gates["passed"] else "failed") + ".\n"
    for reason in failed:
        card += f"\n- {reason}"
    put("benchmark-card.md", (card + "\n").encode())
    outputs = [
        "report.json",
        "rows.jsonl",
        "selections.jsonl",
        "gates.json",
        "errors.jsonl",
        "benchmark-card.md",
    ]
    stable = {name: digest((out / name).read_bytes()) for name in outputs}
    put(
        "manifest.json",
        canonical(
            {
                "schema_version": 1,
                "verifier_code_sha256": report["verifier_code_sha256"],
                "corpus_manifest_sha256": digest((corpus.root / "manifest.json").read_bytes()),
                "policy_sha256": corpus.manifest["policy_sha256"],
                "stable_output_sha256": stable,
            }
        ),
    )
    put(
        "SHA256SUMS",
        "".join(
            f"{digest((out / name).read_bytes())}  {name}\n"
            for name in sorted(outputs + ["environment.json", "manifest.json"])
        ).encode(),
    )


def run(args):
    corpus = validate(args.corpus)
    if args.validate_only:
        print(
            f"Validated {corpus.manifest['corpus_id']}"
            f" and {len(corpus.tables['sources'])} source records."
        )
        return 0
    out = args.output_dir.resolve()
    if out.is_relative_to(corpus.root) or (
        out.exists() and (not out.is_dir() or any(out.iterdir()))
    ):
        raise ValueError("output must be a new or empty directory outside the corpus")
    t = corpus.tables
    inputs = {
        i: r for i, r in t["inputs"].items() if t["events"][r["event_id"]]["split"] == args.split
    }
    labels = {i: t["labels"][i] for i in inputs}
    performance = []
    with TemporaryDirectory() as tmp, offline():
        project = Path(tmp)
        ids = materialize(project, corpus.root, inputs, t["sources"], t["inventory"])
        before = snapshot(project)
        started = time.perf_counter()
        outputs, errors = execute(inputs, project, ids)
        seconds = time.perf_counter() - started
        again, more_errors = execute(inputs, project, ids)
        if args.performance and inputs:
            for size in (1, 100, 1000):
                response = subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "scripts/verify_benchmark_performance.py"),
                        str(project),
                        str(size),
                    ],
                    input=json.dumps(next(iter(inputs.values()))),
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                if response.returncode:
                    raise ValueError("performance smoke failed")
                performance.append(json.loads(response.stdout))
        checks = {
            "stable_offline_replay": bool(inputs) and outputs == again and errors == more_errors,
            "source_tree_unchanged": before == snapshot(project),
        }
    again_corpus = validate(args.corpus)
    checks["source_tree_unchanged"] &= (
        corpus.files == again_corpus.files and corpus.manifest == again_corpus.manifest
    )
    report, rows, selections, judge_errors = score(
        inputs, labels, t["candidates"], t["inventory"], t["events"], t["sources"], outputs
    )
    errors += judge_errors
    report["baselines"] = baselines(
        corpus.root, inputs, labels, t["candidates"], t["sources"], t["inventory"]
    )
    report["coverage_uncertainty"] = bootstrap(report, corpus.policy)
    passed, summary = negative_suite()
    checks["negative_suite_passed"] = passed
    import passport

    code_dir = Path(passport.__file__).parent
    code = hashlib.sha256()
    for p in sorted(code_dir.rglob("*.py")):
        code.update(canonical([str(p.relative_to(code_dir)), digest(p.read_bytes())]))
    report.update(
        schema_version=1,
        split=args.split,
        corpus_id=corpus.manifest["corpus_id"],
        verifier_code_sha256=code.hexdigest(),
    )
    gates = thresholds(report, corpus, args.split, checks, errors)
    env = {
        "schema_version": 1,
        "ran_at": datetime.now(UTC).isoformat(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "architecture": platform.machine(),
        "cpu_count": os.cpu_count(),
        "command": sys.argv,
        "verification_seconds_first_pass": seconds,
        "negative_suite": summary,
        "performance_smoke": performance,
        "performance_workload": (
            "One archive-backed row plus distinct synthetic absent fiscal keys. "
            "Fresh interpreter followed by a repeated call."
        ),
        "network_enforcement": "Python sockets blocked during fixture import and verification",
        "packages": {
            d.metadata["Name"]: d.version
            for d in importlib.metadata.distributions()
            if d.metadata["Name"]
        },
        "installed_verifier": str(code_dir),
        "tzpath": list(__import__("zoneinfo").TZPATH),
    }
    artifacts(out, report, rows, selections, gates, errors, env, corpus)
    misses = [name for name, g in sorted(gates["checks"].items()) if not g["passed"]]
    print(
        ("Gate failure: " + ", ".join(misses) if misses else "All gates passed.") + f" Wrote {out}"
    )
    return int(args.check and bool(misses))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--split", choices=["dev", "final"], default="dev")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument(
        "--performance", action="store_true", help="measure 1, 100 and 1,000-row fixture calls"
    )
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.output_dir is None and not args.validate_only:
        parser.error("--output-dir is required to score")
    try:
        return run(args)
    except (ValueError, OSError, KeyError, TypeError, ArithmeticError, RuntimeError) as exc:
        print(f"Benchmark input or runner error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
