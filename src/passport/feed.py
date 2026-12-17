"""Emit a versioned, point-in-time Parquet bundle from a local research project."""

import hashlib
import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import yaml

from passport._version import __version__
from passport.config import load_config
from passport.passport_.gate import gate
from passport.passport_.schema import Passport

# Explicit tie break: prefer directly reported values at the same usable instant,
# then later observed filings, then the stable vintage key.
VINTAGE_RANK = "usable_from DESC, derived ASC, observed_at DESC NULLS LAST"
SELECTION = f"""
SELECT o.*, f.url AS source_url, f.blob_hash, f.response_received_at AS retrieved_at,
       f.source_id
FROM observation o JOIN fetch_event f USING (fetch_id)
WHERE series_id IN (SELECT unnest(?)) AND usable_from <= ?
QUALIFY row_number() OVER (
    PARTITION BY series_id, period_start, period_end
    ORDER BY {VINTAGE_RANK},
        CASE WHEN f.source_id='wikimedia-pageviews' THEN f.response_received_at END DESC,
        vintage_id DESC
) = 1
ORDER BY series_id, period_start, period_end
"""
INPUTS = """
SELECT d.*, p.value AS input_value, p.usable_from AS input_usable_from,
       p.availability_basis AS input_basis, f.url AS source_url, p.fetch_id, f.blob_hash
FROM selected s JOIN derivation_input d USING (series_id, period_start, period_end, vintage_id)
JOIN observation p ON (p.series_id, p.period_start, p.period_end, p.vintage_id) =
(d.input_series_id, d.input_period_start, d.input_period_end, d.input_vintage_id)
JOIN fetch_event f ON p.fetch_id=f.fetch_id
ORDER BY ALL
"""


def checksum(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def export_feed(
    project: Path, series: list[str], cutoff: datetime, out: Path, inspection: bool = False
) -> int:
    if cutoff.utcoffset() is None:
        raise ValueError("As-of timestamp must include a UTC offset.")
    if out.exists():
        raise ValueError(f"Destination already exists: {out}")
    storage = load_config(project).storage_dir(project)
    out.parent.mkdir(exist_ok=True, parents=True)
    series = sorted(set(series))
    with (
        TemporaryDirectory(dir=out.parent) as tmp,
        duckdb.connect(str(storage / "passport.duckdb"), read_only=True) as db,
    ):
        # Stage inside a private sibling directory; publish only the completed bundle.
        bundle = Path(tmp) / "bundle"
        bundle.mkdir()
        db.execute("SET TimeZone='UTC'")
        db.execute("BEGIN")
        info = dict(
            db.execute(
                "SELECT series_id,passport_id FROM series WHERE series_id IN (SELECT unnest(?))",
                [series],
            ).fetchall()
        )
        if not series or series != sorted(info):
            raise ValueError(
                f"Unknown or empty series selection: {sorted(set(series) - set(info))}"
            )
        declarations = {}
        for source in sorted(set(info.values())):
            name = {"sec-edgar": "edgar", "wikimedia-pageviews": "wikimedia"}.get(source, source)
            if Path(name).name != name or name in {".", ".."}:
                raise ValueError("Invalid stored source ID")
            raw = (project / "passports" / f"{name}.yaml").read_bytes()
            passport = Passport.model_validate(yaml.safe_load(raw))
            if passport.source.id != source:
                raise ValueError(f"Passport source ID mismatch for {name}")
            findings = gate(passport)
            if findings and not inspection:
                raise ValueError(f"BLOCKED {source}: " + ", ".join(f.code for f in findings))
            (bundle / f"{name}.yaml").write_bytes(raw)
            declarations[source] = {
                "file": f"{name}.yaml",
                "findings": [asdict(f) for f in findings],
            }
        db.execute("CREATE TEMP TABLE selected AS " + SELECTION, [series, cutoff])
        db.execute("CREATE TEMP TABLE inputs AS " + INPUTS)
        counts = dict(db.execute("SELECT series_id,count(*) FROM selected GROUP BY 1").fetchall())
        if set(counts) != set(series):
            raise ValueError(f"No eligible data at cutoff for {sorted(set(series) - set(counts))}")
        bad = db.execute("""
            SELECT vintage_id FROM selected s JOIN series USING(series_id)
            WHERE source_id <> passport_id OR observed_at > usable_from
               OR period_end > CAST(usable_from AS DATE)
               OR (availability_basis='verified' AND retrieved_at > usable_from)
               OR (derived AND NOT EXISTS (SELECT 1 FROM inputs i WHERE
                    (i.series_id,i.period_start,i.period_end,i.vintage_id) =
                    (s.series_id,s.period_start,s.period_end,s.vintage_id)))
               OR EXISTS (SELECT 1 FROM inputs i WHERE
                    (i.series_id,i.period_start,i.period_end,i.vintage_id) =
                    (s.series_id,s.period_start,s.period_end,s.vintage_id)
                    AND i.input_usable_from > s.usable_from)
            LIMIT 1""").fetchone()
        if bad:
            raise ValueError(f"INVALID timeline or lineage for {bad[0]}")
        for digest, path in db.execute(
            "SELECT blob_hash,body_path FROM content_blob WHERE "
            "blob_hash IN (SELECT blob_hash FROM selected UNION SELECT blob_hash FROM inputs)"
        ).fetchall():
            if checksum(Path(path)) != digest:
                raise ValueError(f"INVALID raw evidence for {digest}")
        db.table("selected").order("series_id, period_start, period_end").write_parquet(
            str(bundle / "observations.parquet")
        )
        db.table("inputs").order("ALL").write_parquet(str(bundle / "lineage.parquet"))
        manifest = {
            "schema_version": 1,
            "passport_version": __version__,
            "as_of": cutoff.astimezone(UTC).isoformat(),
            "created_at": datetime.now(UTC).isoformat(),
            "purpose": "inspection" if inspection else "declared_feed",
            "declaration_status": "BLOCKED"
            if any(v["findings"] for v in declarations.values())
            else "PASS",
            "sources": declarations,
            "rows_by_series": counts,
            "availability_basis_counts": dict(
                db.execute("SELECT availability_basis,count(*) FROM selected GROUP BY 1").fetchall()
            ),
            "sha256": {p.name: checksum(p) for p in sorted(bundle.iterdir())},
        }
        (bundle / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        db.execute("COMMIT")
        bundle.rename(out)
    return sum(counts.values())
