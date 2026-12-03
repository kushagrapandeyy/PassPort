"""Local bootstrap and provenance checks. Research execution is not implemented yet."""

from importlib.resources import files
from pathlib import Path
from typing import Annotated

import typer
import yaml
from pydantic import ValidationError

from passport import __version__
from passport.config import ProjectConfig, load_config
from passport.passport_.gate import check_file
from passport.store.duck import open_store

app = typer.Typer(no_args_is_help=True, help="Passport: provenance and point-in-time research.")


def show_version(value: bool) -> None:
    if value:
        typer.echo(f"Passport {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool, typer.Option("--version", callback=show_version, is_eager=True)
    ] = False,
) -> None:
    """Start a local research project or check its source declarations."""


@app.command()
def init(
    path: Annotated[Path, typer.Argument(help="Project directory.")] = Path("."),
) -> None:
    """Create config, unsigned passports and a local database; preserve existing files."""
    project = path.resolve()
    try:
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
    except (OSError, ValueError, yaml.YAMLError) as exc:
        typer.echo(f"Initialization failed: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"Initialized Passport at {project}")
    typer.echo("Set client_label in passport.yaml; complete declarations in passports/*.yaml.")
    typer.echo("Run passport check. Templates intentionally block until completed.")


@app.command()
def check(
    path: Annotated[Path, typer.Option("--project", help="Project directory.")] = Path("."),
) -> None:
    """Check passport declarations only. Observation integrity checks are a later milestone."""
    try:
        load_config(path)
    except (OSError, ValueError, ValidationError, yaml.YAMLError) as exc:
        typer.echo(f"BLOCKED: project configuration: {exc}", err=True)
        raise typer.Exit(1) from exc
    passport_files = sorted((path / "passports").glob("*.yaml"))
    if not passport_files:
        typer.echo("BLOCKED: no passports found in passports/*.yaml", err=True)
        raise typer.Exit(1)
    blocked = False
    for passport_file in passport_files:
        findings = check_file(passport_file)
        for finding in findings:
            typer.echo(f"BLOCKED {passport_file.name} [{finding.code}]: {finding.message}")
        if not findings:
            typer.echo(f"PASS {passport_file.name}: provenance declarations complete")
        blocked = blocked or bool(findings)
    if blocked:
        raise typer.Exit(1)
    typer.echo(
        "Provenance gate passed. Observation integrity and research tests are not yet available."
    )


fetch_app = typer.Typer(help="Retrieve source evidence.")
app.add_typer(fetch_app, name="fetch")


@fetch_app.command("edgar")
def fetch_edgar(
    ticker: Annotated[str, typer.Option()],
    concept: Annotated[str, typer.Option()] = "revenue",
    project: Annotated[Path, typer.Option()] = Path("."),
    cik: Annotated[int | None, typer.Option(help="Use a known CIK and verify its ticker.")] = None,
) -> None:
    """Collect SEC facts and report their filing-time coverage."""
    from passport.connectors.edgar import collect, persist, reader

    try:
        config = load_config(project)
        storage = config.storage_dir(project)
        draft = files("passport.templates").joinpath("edgar.yaml").read_text()
        ticker = ticker.upper()
        with open_store(storage / "passport.duckdb") as db:
            read = reader(db, storage / "raw", config.require_client_label())
            facts = collect(read, ticker, concept, cik)
            count = persist(db, f"edgar:{ticker}:{concept}", draft, facts)
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
        typer.echo(f"EDGAR collection failed: {exc}", err=True)
        raise typer.Exit(1) from exc
    quarters = [f for f in facts if f.kind == "quarterly"]
    typer.echo(
        f"{ticker} {concept}: {len(quarters)} reported quarterly vintages, "
        f"{count} derived Q4 vintages. Filing times joined for "
        f"{sum(not f.assumed for f in facts)}/{len(facts)} source facts."
    )


@app.command()
def vintages(
    series: Annotated[str, typer.Argument(help="Series ID, such as edgar:ETSY:revenue.")],
    period_end: Annotated[str, typer.Option(help="Fiscal period end, YYYY-MM-DD.")],
    project: Annotated[Path, typer.Option()] = Path("."),
) -> None:
    """Inspect every stored version of a quarter, offline."""
    from datetime import date

    import duckdb

    try:
        end = date.fromisoformat(period_end)
        path = load_config(project).storage_dir(project) / "passport.duckdb"
        with duckdb.connect(str(path), read_only=True) as db:
            db.execute("SET TimeZone='UTC'")
            rows = db.execute(
                "SELECT period_start, value, unit, vintage_id, observed_at, usable_from, "
                "availability_basis, fetch_id FROM observation WHERE series_id=? AND period_end=? "
                "ORDER BY usable_from, observed_at, vintage_id",
                [series, end],
            ).fetchall()
    except (OSError, ValueError, yaml.YAMLError, duckdb.Error) as exc:
        typer.echo(f"Cannot read vintages: {exc}", err=True)
        raise typer.Exit(1) from exc
    if not rows:
        typer.echo(f"No observations for {series} ending {end}.", err=True)
        raise typer.Exit(1)
    for start, value, unit, vintage, observed, usable, basis, event in rows:
        typer.echo(
            f"{start} to {end} | {value:,.2f} {unit} | {vintage}\n"
            f"  observed {observed or 'unavailable'} | usable {usable} ({basis})\n"
            f"  fetch {event}"
        )


@fetch_app.command("wikimedia")
def fetch_wikimedia(
    article: Annotated[str, typer.Option()],
    start: Annotated[str, typer.Option(help="First day, YYYY-MM-DD.")],
    end: Annotated[str, typer.Option(help="Last day, inclusive.")],
    project: Annotated[Path, typer.Option()] = Path("."),
) -> None:
    """Collect daily user pageviews for an English Wikipedia article."""
    from datetime import date

    import duckdb

    from passport.connectors.http import json_reader
    from passport.connectors.wikimedia import CLIENT, SOURCE, collect_views

    try:
        storage = load_config(project).storage_dir(project)
        with open_store(storage / "passport.duckdb") as db:
            count = collect_views(
                db,
                json_reader(db, storage / "raw", CLIENT, SOURCE, 0.5),
                article,
                date.fromisoformat(start),
                date.fromisoformat(end),
            )
        typer.echo(
            f"Collected {count} daily observations for {article}. Historical timing: assumed."
        )
    except (OSError, ValueError, KeyError, TypeError, duckdb.Error, yaml.YAMLError) as exc:
        typer.echo(f"Wikimedia collection failed: {exc}", err=True)
        raise typer.Exit(1) from exc


@app.command("export")
def export_snapshot(
    series: Annotated[list[str], typer.Option(help="Repeat for each required series.")],
    as_of: Annotated[str, typer.Option(help="ISO timestamp including UTC offset.")],
    out: Annotated[Path, typer.Option(help="New directory for the complete Parquet bundle.")],
    project: Annotated[Path, typer.Option()] = Path("."),
    inspection: Annotated[
        bool, typer.Option(help="Label an inspection copy with gate findings.")
    ] = False,
) -> None:
    """Export one eligible vintage per period with evidence and source declarations."""
    from datetime import datetime

    import duckdb

    from passport.feed import export_feed

    try:
        count = export_feed(project, series, datetime.fromisoformat(as_of), out, inspection)
    except (OSError, ValueError, KeyError, duckdb.Error, yaml.YAMLError) as exc:
        typer.echo(f"Export failed: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(
        f"Exported {count} observations to {out} ({'inspection' if inspection else 'declared'})."
    )


@app.command("import-csv")
def csv_snapshot(
    path: Annotated[Path, typer.Argument(help="UTF-8 CSV snapshot.")],
    source: Annotated[str, typer.Option(help="Source ID matching passports/<source>.yaml.")],
    project: Annotated[Path, typer.Option()] = Path("."),
) -> None:
    """Record a local file and ingest its observations at receipt time."""
    import csv

    import duckdb

    from passport.connectors.csvfile import import_csv

    try:
        count = import_csv(project, source, path)
    except (
        OSError,
        ValueError,
        TypeError,
        AttributeError,
        csv.Error,
        duckdb.Error,
        yaml.YAMLError,
    ) as exc:
        typer.echo(f"Import failed: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"Imported {count} observations. Series prefix: csv:{source}:")
