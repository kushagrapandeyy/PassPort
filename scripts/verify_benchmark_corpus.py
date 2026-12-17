"""Validate an offline SEC benchmark sidecar before materializing any evidence."""

from __future__ import annotations

import gzip
import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from jsonschema import Draft202012Validator, FormatChecker
from verify_benchmark_score import REVIEW, canonical, eligible, monetary

from passport.connectors.edgar import usable_time
from passport.verify_input import parse_cutoff

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "benchmarks/verify/v1/schema"
TABLES = {
    "events": "event_id",
    "sources": "source_id",
    "inventory": "inventory_id",
    "candidates": "candidate_id",
    "inputs": "input_id",
    "labels": "input_id",
}
LIMIT = 64 * 1024 * 1024


def require(test, message):
    if not test:
        raise ValueError(message)


def contained(root, name):
    parts = PurePosixPath(name)
    require(
        name == parts.as_posix()
        and parts.parts
        and not parts.is_absolute()
        and ".." not in parts.parts
        and "\\" not in name
        and ":" not in name,
        "invalid relative corpus path",
    )
    path = root.joinpath(*parts.parts)
    require(
        path.resolve() == path and path.is_file(),
        f"missing, nonregular or linked corpus file {name}",
    )
    return path


def digest(body):
    return hashlib.sha256(body).hexdigest()


def pairs(items):
    value = {}
    for key, obj in items:
        require(key not in value, f"duplicate JSON key {key}")
        value[key] = obj
    return value


def read_json(body):
    return json.loads(
        body, object_pairs_hook=pairs, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x))
    )


def source_bytes(root, source):
    p = contained(root, source["raw_path"])
    require(
        p.stat().st_size <= LIMIT and source["uncompressed_bytes"] <= LIMIT,
        "source exceeds byte limit",
    )
    if source["compression"] == "gzip":
        with gzip.open(p, "rb") as f:
            body = f.read(source["uncompressed_bytes"] + 1)
    else:
        body = p.read_bytes()
    require(
        len(body) == source["uncompressed_bytes"] and digest(body) == source["sha256"],
        f"source receipt mismatch {source['source_id']}",
    )
    return body


def validate_obj(name, obj):
    schema = read_json((SCHEMA / (name + ".json")).read_bytes())
    error = next(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(obj), None
    )
    if error:
        raise ValueError(f"{name} {list(error.path)}: {error.message}")


@dataclass
class Corpus:
    root: Path
    manifest: dict
    policy: dict
    tables: dict
    files: dict


def validate(root):
    root = Path(root).resolve()
    manifest = read_json(contained(root, "manifest.json").read_bytes())
    validate_obj("manifest", manifest)
    files = manifest["files"]
    names = [x["path"] for x in files]
    require(
        names == sorted(set(names)) and "manifest.json" not in names,
        "unsorted or duplicate manifest files",
    )
    require(
        digest(canonical(files)) == manifest["archive_sha256"], "archive manifest hash mismatch"
    )
    for entry in files:
        path = contained(root, entry["path"])
        require(
            path.stat().st_size == entry["bytes"] <= LIMIT
            and digest(path.read_bytes()) == entry["sha256"],
            f"manifest mismatch {entry['path']}",
        )
    require(
        {"policy.json", *(name + ".jsonl" for name in TABLES)} <= set(names),
        "unhashed corpus component",
    )
    policy = read_json((root / "policy.json").read_bytes())
    require(
        digest((root / "policy.json").read_bytes()) == manifest["policy_sha256"],
        "policy SHA mismatch",
    )
    require(
        policy == read_json((SCHEMA.parent / "policy.json").read_bytes()),
        "unsupported scoring policy",
    )
    tables = {}
    for name, pk in TABLES.items():
        objs = [
            read_json(line)
            for line in (root / (name + ".jsonl")).read_bytes().decode("utf-8").splitlines()
        ]
        for obj in objs:
            validate_obj(name, obj)
        keys = [obj[pk] for obj in objs]
        require(keys == sorted(set(keys)), f"{name} duplicate/unsorted IDs")
        tables[name] = dict(zip(keys, objs, strict=True))
    corpus = Corpus(root, manifest, policy, tables, {e["path"]: e["sha256"] for e in files})
    validate_records(corpus)
    return corpus


def validate_records(c):
    t = c.tables
    events = t["events"]
    sources = t["sources"]
    inventories = t["inventory"]

    def fk(ids):
        require(set(ids) <= sources.keys(), "missing source ID")

    for s in sources.values():
        address = urlsplit(s["url"])
        require(
            address.scheme == "https"
            and address.netloc in {"data.sec.gov", "www.sec.gov"}
            and not address.query
            and not address.fragment,
            "unexpected source host",
        )
        if s["accession"]:
            require(
                f"/{s['accession'].replace('-', '')}/" in address.path,
                "accession/source URL mismatch",
            )
        if s["http_status"] == 200:
            require(s["raw_path"] in c.files, "missing pinned source")
            source_bytes(c.root, s)
        else:
            require(s["raw_path"] is None and s["sha256"] is None, "unavailable source has body")
    submitted = {}
    for source in sources.values():
        if "/submissions/" not in source["url"] or source["http_status"] != 200:
            continue
        match = re.fullmatch(
            r"/submissions/CIK([0-9]{10})(?:-submissions-[0-9]+)?\.json",
            urlsplit(source["url"]).path,
        )
        require(match, "invalid submissions URL")
        cik = match[1]
        payload = read_json(source_bytes(c.root, source))
        if "cik" in payload:
            require(str(payload["cik"]).zfill(10) == cik, "submission CIK mismatch")
        page = payload.get("filings", {}).get("recent", payload)
        for accession, form, filed, when in zip(
            *(page[k] for k in ("accessionNumber", "form", "filingDate", "acceptanceDateTime")),
            strict=True,
        ):
            metadata = (form, filed, datetime.fromisoformat(when) if when else None)
            require(
                submitted.setdefault((cik, accession), metadata) == metadata,
                "inconsistent SEC submissions metadata",
            )
    development_ciks = set(c.policy["development_ciks"])
    leads = SCHEMA.parent / "review/discovery/development-leads.jsonl"
    development_ciks.update(read_json(line)["cik"] for line in leads.read_bytes().splitlines())
    issuer_splits = {}
    episode_splits = {}
    event_groups = set()
    counts = c.manifest["counts"]
    for field, key in (("split", "by_split"), ("event_type", "by_event_type")):
        require(
            Counter(e[field] for e in events.values()) == Counter(counts[key]),
            "event count mismatch",
        )
    for e in events.values():
        fk(e["discovery_source_ids"])
        require(
            issuer_splits.setdefault(e["cik"], e["split"]) == e["split"]
            and episode_splits.setdefault(e["episode_id"], e["split"]) == e["split"],
            "overlapping split",
        )
        require(
            e["split"] != "final" or e["cik"] not in development_ciks,
            "seen issuer in final",
        )
        group = e["cik"], e["change_accession"]
        require(group not in event_groups, "double-counted event")
        event_groups.add(group)
    for inv in inventories.values():
        fk(inv["source_ids"])
        require(
            inv["window_start"] <= inv["window_end"]
            and len(set(inv["accessions"])) == len(inv["accessions"]),
            "invalid inventory window or duplicate accession",
        )
        if inv["inventory_status"] == "complete_for_window":
            require(inv["source_ids"] and not inv["unresolved_gaps"], "unsupported completeness")
            expected = {
                a
                for (cik, a), (form, day, _) in submitted.items()
                if cik == inv["cik"]
                and form in inv["forms"]
                and inv["window_start"] <= day <= inv["window_end"]
            }
            require(
                set(inv["accessions"]) == expected,
                "declared inventory differs from retained submissions",
            )

    clocks = {}
    for k in t["candidates"].values():
        e = events[k["event_id"]]
        inv = inventories[k["inventory_id"]]
        f = k["fiscal_key"]
        require(
            f["period_start"] <= f["period_end"]
            and f["cik"] == e["cik"] == inv["cik"]
            and k["accession"] in inv["accessions"]
            and k["form"] in inv["forms"],
            "candidate identity mismatch",
        )
        fk(k["source_ids"])
        metadata = submitted.get((f["cik"], k["accession"]))
        if metadata is not None:
            require(
                metadata
                == (
                    k["form"],
                    k["filed_date"],
                    datetime.fromisoformat(k["accepted_at"]) if k["accepted_at"] else None,
                ),
                "candidate and retained SEC acceptance metadata differ",
            )
        elif k["proof_state"] == "QUALIFIED":
            raise ValueError("qualified filing missing submission identity")
        clock = (f["cik"], k["form"], k["filed_date"], k["accepted_at"], k["usable_from"])
        require(
            clocks.setdefault(k["accession"], clock) == clock, "inconsistent accession timeline"
        )
        require(k["clock_policy_id"] == c.policy["clock_policy"], "candidate clock policy mismatch")
        if k["accepted_at"] is not None:
            require(
                k["usable_from"]
                and usable_time(
                    date.fromisoformat(k["filed_date"]), datetime.fromisoformat(k["accepted_at"])
                )
                == datetime.fromisoformat(k["usable_from"]),
                "candidate modeled time mismatch",
            )
        else:
            require(
                k["usable_from"] is None and k["proof_state"] == "UNRESOLVED",
                "invented candidate time",
            )
        loc = k["locator"]
        require(
            bool(loc) == (k["proof_state"] == "QUALIFIED"), "qualified candidate needs a locator"
        )
        if loc:
            require(
                loc["period_start"] == f["period_start"] and loc["period_end"] == f["period_end"],
                "locator interval mismatch",
            )
            kind = loc.get("locator_kind", "xbrl_fact")
            require(
                kind == "html_cell"
                or (
                    kind == "xbrl_fact"
                    and all(
                        loc.get(k) for k in ("instance_source_id", "namespace", "tag", "context_id")
                    )
                ),
                "incomplete locator identity",
            )
            for sid in filter(None, (loc["statement_source_id"], loc["instance_source_id"])):
                require(
                    sid in k["source_ids"]
                    and sources[sid]["accession"] == k["accession"]
                    and sources[sid]["http_status"] == 200,
                    "locator source mismatch",
                )
            require(
                sources[loc["statement_source_id"]]["url"] == loc["statement_url"],
                "locator URL mismatch",
            )
    decisions = {}

    def scan(obj):
        if isinstance(obj, list):
            for item in obj:
                scan(item)
        elif isinstance(obj, dict):
            if "decision_id" in obj:
                require(obj["decision_id"] not in decisions, "duplicate decision_id")
                decisions[obj["decision_id"]] = obj
            else:
                for value in obj.values():
                    scan(value)

    for name in c.files:
        if name.startswith("decisions/") and name.endswith(".json"):
            scan(read_json((c.root / name).read_bytes()))
    require(t["inputs"].keys() == t["labels"].keys(), "inputs/labels IDs differ")
    seen_keys = {}
    seen_ids = {}
    seen_gold = {}
    for ident, row in t["inputs"].items():
        label = t["labels"][ident]
        f = row["fiscal_key"]
        inv = inventories[row["inventory_id"]]
        require(
            f["cik"] == inv["cik"] == events[row["event_id"]]["cik"]
            and f["period_start"] <= f["period_end"],
            "input identity mismatch",
        )
        match = re.fullmatch(
            r"edgar:[A-Z0-9.-]+:(revenue|operating_income)(:annual)?", row["series_id"]
        )
        require(
            match
            and match[1] == f["metric"]
            and bool(match[2]) == (f["interval_kind"] == "annual"),
            "invalid series identity",
        )
        bound, op, _ = parse_cutoff(row["cutoff"])
        require(
            bound == datetime.fromisoformat(row["effective_cutoff"])
            and op == row["comparator"]
            and row["clock_policy_id"] == c.policy["clock_policy"],
            "input cutoff policy mismatch",
        )
        require(
            inv["window_start"] <= f["period_end"]
            and inv["window_end"]
            >= ((bound - timedelta(microseconds=1)) if op == "<" else bound)
            .astimezone(ZoneInfo("America/New_York"))
            .date()
            .isoformat(),
            "insufficient inventory window",
        )
        sig = canonical([f, bound.isoformat(), op, row["clock_policy_id"], row["inventory_id"]])
        sid = label["selection_id"]
        require(
            seen_keys.setdefault(sig, sid) == sid and seen_ids.setdefault(sid, sig) == sig,
            "unstable selection ID",
        )
        require(label["decision_id"] in decisions, "missing adjudication record")
        decision = decisions[label["decision_id"]]
        require(decision.get("fiscal_key") == f, "decision and input fiscal key differ")
        if label["gradeability"] != "disputed":
            truth = (
                label["selected_candidate_id"],
                label["reported_value_usd"],
                label["reported_precision"],
            )
            require(seen_gold.setdefault(sid, truth) == truth, "contradictory selection labels")
            reviewers = decision.get("reviewers", [])
            ids = set(label["reviewer_ids"])
            documented = {r.get("id") for r in reviewers}
            require(
                len(ids) >= 2
                and ids
                <= {r.get("id") for r in reviewers if r.get("reviewed_at") and r.get("verdict")}
                and len(documented) == len(reviewers)
                and any(
                    r.get("id") in ids
                    and r.get("reviewer_kind") == "human"
                    and r.get("verdict") == "agreed"
                    for r in reviewers
                ),
                "accepted label requires documented human and independent review",
            )
        if label["gradeability"] == "numeric":
            winner = t["candidates"][label["selected_candidate_id"]]
            require(
                winner["fiscal_key"] == f
                and winner["inventory_id"] == row["inventory_id"]
                and winner["proof_state"] == "QUALIFIED"
                and eligible(winner["usable_from"], row["effective_cutoff"], op),
                "invalid gold winner",
            )
            require(
                Decimal(winner["locator"]["value_usd"]) == Decimal(label["reported_value_usd"])
                and str(winner["locator"]["decimals"]) == str(label["reported_precision"]),
                "label and source cell differ",
            )
            related = [
                k
                for k in t["candidates"].values()
                if k["fiscal_key"] == f and k["inventory_id"] == row["inventory_id"]
            ]
            require(
                inv["inventory_status"] == "complete_for_window"
                and {k["accession"] for k in related} == set(inv["accessions"]),
                "numeric label requires a fully classified inventory",
            )
            rank = (
                datetime.fromisoformat(winner["usable_from"]),
                datetime.fromisoformat(winner["accepted_at"]),
            )
            for other in related:
                if (
                    other["candidate_id"] == winner["candidate_id"]
                    or other["proof_state"] == "EXCLUDED"
                ):
                    continue
                require(
                    other["usable_from"] and other["accepted_at"], "unbounded competing candidate"
                )
                if eligible(other["usable_from"], row["effective_cutoff"], op):
                    require(
                        (
                            datetime.fromisoformat(other["usable_from"]),
                            datetime.fromisoformat(other["accepted_at"]),
                        )
                        < rank,
                        "competing candidate may supersede gold",
                    )
            outcome, delta = monetary(row, label["reported_value_usd"])
            require(
                outcome == label["expected_outcome"]
                and delta == Decimal(label["expected_delta_usd"]),
                "incorrect numeric label",
            )
        else:
            require(
                all(
                    label[k] is None
                    for k in (
                        "selected_candidate_id",
                        "reported_value_usd",
                        "reported_precision",
                        "expected_delta_usd",
                    )
                ),
                "unadjudicated numeric label",
            )
            if label["gradeability"] == "mandatory_review":
                require(
                    bool(label["allowed_review_reasons"])
                    and set(label["allowed_review_reasons"]) <= REVIEW,
                    "invalid review reasons",
                )
