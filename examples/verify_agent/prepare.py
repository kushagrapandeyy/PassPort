"""Explicitly import the public smoke receipts into a fresh host project, offline."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from verify_benchmark_runtime import materialize, offline  # noqa: E402


def prepare(project):
    if project.exists():
        raise ValueError("Choose a new directory for the fixture project.")
    corpus = ROOT / "benchmarks/verify/v1/smoke"

    def rows(table, key):
        with (corpus / (table + ".jsonl")).open() as stream:
            records = [json.loads(line) for line in stream]
        return {r[key]: r for r in records}

    with offline():
        materialize(
            project,
            corpus,
            rows("inputs", "input_id"),
            rows("sources", "source_id"),
            rows("inventory", "inventory_id"),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    prepare(parser.parse_args().project)
