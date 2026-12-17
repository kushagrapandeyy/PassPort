"""Measure a fresh interpreter and repeated verifier call on a declared smoke workload."""

import csv
import io
import json
import platform
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from time import perf_counter

from verify_benchmark_runtime import offline

from passport.verify import verify_bytes


def measure(project, row, count):
    # Duplicate fiscal keys are invalid in production. Keep one observed input and vary
    # additional synthetic annual/quarterly keys beyond the filing window.
    period = row["fiscal_key"]
    start, end = (date.fromisoformat(period[k]) for k in ("period_start", "period_end"))
    base = max(end, date.fromisoformat(row["effective_cutoff"][:10]))
    data = io.StringIO(newline="")
    writer = csv.writer(data)
    writer.writerow(("series_id", "period_start", "period_end", "value", "unit", "rounded_to"))
    for position in range(count):
        last = base + timedelta(days=position) if position else end
        writer.writerow(
            (
                row["series_id"],
                last - (end - start),
                last,
                row["submitted_value"],
                row["submitted_unit"],
                row["rounded_to"],
            )
        )
    body = data.getvalue().encode()
    times = []
    with offline():
        for _ in range(2):
            before = perf_counter()
            result = verify_bytes(body, project=project, as_of=row["cutoff"])
            times.append(perf_counter() - before)
            if result["run_status"] != "OK" or len(result["rows"]) != count:
                raise ValueError("performance smoke failed")
    try:
        import resource

        maximum = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        peak = maximum if platform.system() == "Darwin" else maximum * 1024
    except ImportError:
        peak = None
    return dict(
        rows=count,
        cold_process_seconds=times[0],
        second_call_seconds=times[1],
        process_peak_rss_bytes=peak,
        outcomes=Counter(r["status"] for r in result["rows"]),
    )


if __name__ == "__main__":
    print(json.dumps(measure(Path(sys.argv[1]), json.loads(sys.stdin.read()), int(sys.argv[2]))))
