"""Public project API shared by notebooks, batch jobs and the CLI."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from importlib.resources import files
from pathlib import Path
from typing import Any, NamedTuple
from uuid import uuid4

import duckdb
import yaml

from passport.config import ProjectConfig, load_config
from passport.connectors import edgar, wikimedia
from passport.connectors.csvfile import import_csv
from passport.connectors.http import json_reader
from passport.feed import export_feed
from passport.passport_.gate import check_file
from passport.render import markdown, read_bundle
from passport.store.duck import open_store


class EdgarCounts(NamedTuple):
    quarterly: int
    derived_q4: int
    joined: int
    total: int


class Vintage(NamedTuple):
    period_start: date
    value: float
    unit: str
    vintage_id: str
    observed_at: datetime | None
    usable_from: datetime
    availability_basis: str
    fetch_id: str


@dataclass(frozen=True)
class Feed:
    """Published bundle. Paths can be passed directly to Parquet and JSON readers."""

    directory: Path
    row_count: int

    @property
    def observations(self) -> Path:
        return self.directory / "observations.parquet"

    @property
    def manifest(self) -> Path:
        return self.directory / "manifest.json"

    def to_dict(
        self, *, period_end: date | None = None, limit: int | None = None
    ) -> dict[str, Any]:
        """Return a JSON-compatible observation document with provenance and gate status."""
        return read_bundle(self.directory, period_end=period_end, limit=limit)

    def to_markdown(self, *, period_end: date | None = None, limit: int | None = None) -> str:
        """Render the selected observations as a Markdown table."""
        return markdown(self.to_dict(period_end=period_end, limit=limit))


class Project:
    """An existing local research project. Constructing this object performs no I/O."""

    def __init__(self, path: str | Path = ".") -> None:
        self.path = Path(path).resolve()

    @classmethod
    def init(cls, path: str | Path = ".") -> "Project":
        """Create missing project files and open or migrate its local database."""
        project = Path(path).resolve()
        project.mkdir(parents=True, exist_ok=True)
        config_path = project / "passport.yaml"
        if not config_path.exists():
            with config_path.open("x") as stream:
                yaml.safe_dump(ProjectConfig().model_dump(), stream, sort_keys=False)
        config = load_config(project)
        passport_dir = project / "passports"
        passport_dir.mkdir(exist_ok=True)
        for name in ("edgar.yaml", "wikimedia.yaml"):
            destination = passport_dir / name
            if not destination.exists():
                with destination.open("x") as stream:
                    stream.write(files("passport.templates").joinpath(name).read_text())
        storage = config.storage_dir(project)
        (storage / "raw").mkdir(parents=True, exist_ok=True)
        (storage / "parquet").mkdir(exist_ok=True)
        connection = open_store(storage / "passport.duckdb")
        connection.close()
        return cls(project)

    def fetch_edgar(
        self, ticker: str, *, concept: str = "revenue", cik: int | None = None
    ) -> EdgarCounts:
        """Return quarterly, derived Q4, joined and total source fact counts."""
        config = load_config(self.path)
        storage = config.storage_dir(self.path)
        symbol = ticker.strip().upper()
        with open_store(storage / "passport.duckdb") as db:
            facts = edgar.collect(
                edgar.reader(db, storage / "raw", config.require_client_label()),
                symbol,
                concept,
                cik,
            )
            derived = edgar.persist(
                db,
                f"edgar:{symbol}:{concept}",
                files("passport.templates").joinpath("edgar.yaml").read_text(),
                facts,
            )
        return EdgarCounts(
            sum(f.kind == "quarterly" for f in facts),
            derived,
            sum(not f.assumed for f in facts),
            len(facts),
        )

    def fetch_wikimedia(self, article: str, *, start: date, end: date) -> int:
        """Collect an inclusive date range. Return the number of daily observations."""
        storage = load_config(self.path).storage_dir(self.path)
        with open_store(storage / "passport.duckdb") as db:
            read = json_reader(db, storage / "raw", wikimedia.CLIENT, wikimedia.SOURCE, 0.5)
            return wikimedia.collect_views(db, read, article, start, end)

    def import_csv(self, path: str | Path, *, source: str) -> int:
        """Record a CSV receipt and return the number of imported observations."""
        return import_csv(self.path, source, Path(path))

    def vintages(self, series: str, *, period_end: date) -> list[Vintage]:
        """Inspect stored versions in chronological order; empty list for a missing period."""
        storage = load_config(self.path).storage_dir(self.path)
        with duckdb.connect(str(storage / "passport.duckdb"), read_only=True) as db:
            db.execute("SET TimeZone='UTC'")
            rows = db.execute(
                "SELECT period_start,value,unit,vintage_id,observed_at,usable_from,"
                "availability_basis,fetch_id FROM observation WHERE series_id=? AND period_end=? "
                "ORDER BY usable_from,observed_at,vintage_id",
                [series, period_end],
            ).fetchall()
        return [Vintage(*row) for row in rows]

    def export(
        self,
        series: Sequence[str],
        *,
        as_of: datetime | None = None,
        out: str | Path | None = None,
        inspection: bool = False,
    ) -> Feed:
        """Export selected series offline. Omitting as_of selects the current UTC instant."""
        if isinstance(series, str):
            raise ValueError("Pass a sequence of series IDs, e.g. ['edgar:ETSY:revenue'].")
        cutoff = as_of if as_of is not None else datetime.now(UTC)
        destination = (
            Path(out).resolve()
            if out is not None
            else load_config(self.path).storage_dir(self.path) / "parquet" / uuid4().hex
        )
        count = export_feed(self.path, list(series), cutoff, destination, inspection)
        return Feed(destination, count)

    def pull(
        self,
        ticker: str,
        *,
        article: str | None = None,
        concept: str = "revenue",
        as_of: datetime | None = None,
        out: str | Path | None = None,
        inspection: bool = False,
    ) -> Feed:
        """Refresh SEC facts and export history with optional fiscal-quarter pageviews."""
        cutoff = as_of if as_of is not None else datetime.now(UTC)
        if cutoff.utcoffset() is None:
            raise ValueError("As-of timestamp must include a UTC offset.")
        if out is not None and Path(out).exists():
            raise ValueError(f"Destination already exists: {out}")
        symbol = ticker.strip().upper()
        if not symbol or (article is not None and not article.strip()):
            raise ValueError("Ticker and article must be nonblank.")
        self.init(self.path)
        if not inspection:
            for source in ["edgar", "wikimedia"] if article else ["edgar"]:
                path = self.path / "passports" / f"{source}.yaml"
                findings = check_file(path)
                if findings:
                    raise ValueError(f"BLOCKED {path}: " + ", ".join(f.code for f in findings))
        self.fetch_edgar(symbol, concept=concept)
        selected = [f"edgar:{symbol}:{concept}"]
        if article is not None:
            storage = load_config(self.path).storage_dir(self.path)
            with open_store(storage / "passport.duckdb") as db:
                period = db.execute(
                    "SELECT period_start,period_end FROM observation "
                    "WHERE series_id=? AND usable_from<=? "
                    "ORDER BY period_end DESC,usable_from DESC,period_start DESC LIMIT 1",
                    [selected[0], cutoff],
                ).fetchone()
            if period is None:
                raise ValueError("No eligible fiscal quarter at this cutoff.")
            self.fetch_wikimedia(article, start=period[0], end=period[1])
            selected.append("wiki:" + article.strip().replace(" ", "_"))
        return self.export(selected, as_of=cutoff, out=out, inspection=inspection)
