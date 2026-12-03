"""English Wikipedia daily user pageviews and their modeled availability."""

from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from importlib.resources import files
from urllib.parse import quote

import duckdb

from passport.connectors.http import Response

SOURCE = "wikimedia-pageviews"
CLIENT = "Passport/0.1 (https://github.com/kushagrapandeyy/PassPort)"
BASE = (
    "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user"
)


def collect_views(
    db: duckdb.DuckDBPyConnection,
    read: Callable[[str], Response],
    article: str,
    start: date,
    end: date,
) -> int:
    title = article.strip().replace(" ", "_")
    if not title or not date(2015, 7, 1) <= start <= end < datetime.now(UTC).date():
        raise ValueError("Supply an article and completed days starting on or after 2015-07-01.")
    series = f"wiki:{title}"
    day = start
    rows = []
    while day <= end:
        last = min(end, day + timedelta(days=364))
        answer = read(f"{BASE}/{quote(title, safe='')}/daily/{day:%Y%m%d}/{last:%Y%m%d}")
        if answer.status != 200:
            raise ValueError(f"Missing pageview response for {day} through {last}.")
        seen = set()
        for item in answer.payload["items"]:
            when = datetime.strptime(item["timestamp"], "%Y%m%d00").date()
            value = item["views"]
            if (
                not day <= when <= last
                or when in seen
                or type(value) is not int
                or value < 0
                or item["article"] != title
                or item["agent"] != "user"
                or item["access"] != "all-access"
                or item["project"] != "en.wikipedia"
                or item["granularity"] != "daily"
            ):
                raise ValueError(f"Inconsistent Wikimedia observation for {when}")
            seen.add(when)
            rows.append((when, value, answer.fetch_id))
        if len(seen) != (last - day).days + 1:
            raise ValueError(f"Incomplete Wikimedia coverage for {day} through {last}.")
        day = last + timedelta(days=1)
    db.execute("BEGIN")
    try:
        db.execute(
            "INSERT INTO passport VALUES (?, ?, 'draft', NULL,NULL,NULL,NULL) "
            "ON CONFLICT DO NOTHING",
            [SOURCE, files("passport.templates").joinpath("wikimedia.yaml").read_text()],
        )
        db.execute(
            "INSERT INTO series VALUES (?, 'flow', 'daily', ?) ON CONFLICT DO NOTHING",
            [series, SOURCE],
        )
        for when, value, event in rows:
            previous = db.execute(
                "SELECT value FROM observation JOIN fetch_event USING(fetch_id) WHERE series_id=? "
                "AND period_end=? ORDER BY response_received_at DESC,vintage_id DESC LIMIT 1",
                [series, when],
            ).fetchone()
            if previous and previous[0] == value:
                continue
            usable = datetime.combine(when + timedelta(days=2), time(), UTC)
            if previous:
                received = db.execute(
                    "SELECT response_received_at FROM fetch_event WHERE fetch_id=?", [event]
                ).fetchone()
                if received is None:
                    raise ValueError("Missing revision evidence")
                usable = max(usable, received[0])
            db.execute(
                "INSERT INTO observation VALUES (?, ?, ?, ?, 'views', ?, NULL, ?, ?, "
                "'assumed', false, ?)",
                [
                    series,
                    when,
                    when,
                    value,
                    event,
                    usable,
                    "wikimedia_revision_v1" if previous else "wikimedia_next_day_v1",
                    event,
                ],
            )
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise
    return len(rows)
