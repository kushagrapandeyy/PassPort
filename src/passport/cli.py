"""Terminal entry points for evidence collection, verification and review."""

import json
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
import yaml
from pydantic import ValidationError

from passport import Project, __version__, read_bundle
from passport.config import load_config
from passport.passport_.gate import check_file
from passport.ux_actions import FRONT_DOORS, JOBS
from passport.watch_cli import app as watch_app

ADVANCED = "Advanced and automation"

app = typer.Typer(
    no_args_is_help=True,
    help="Learn with passport demo, check a file with passport verify, or open passport start.",
    context_settings={"help_option_names": ["-h", "--help"]},
    epilog="  ".join(f"{job.title} — {', '.join(job.commands)}." for job in JOBS),
)


app.add_typer(watch_app, name="watch", rich_help_panel=ADVANCED)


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


@app.command(rich_help_panel=ADVANCED)
def init(
    path: Annotated[Path, typer.Argument(help="Project directory.")] = Path("."),
) -> None:
    """Create config, unsigned passports and a local database; preserve existing files."""
    project = path.resolve()
    try:
        Project.init(project)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        typer.echo(f"Initialization failed: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"Initialized Passport at {project}")
    typer.echo("Set client_label in passport.yaml; complete declarations in passports/*.yaml.")
    typer.echo("Run passport check. Templates intentionally block until completed.")


@app.command(rich_help_panel=ADVANCED)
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
app.add_typer(fetch_app, name="fetch", rich_help_panel=ADVANCED)


@fetch_app.command("edgar")
def fetch_edgar(
    ticker: Annotated[str, typer.Option()],
    concept: Annotated[str, typer.Option()] = "revenue",
    project: Annotated[Path, typer.Option()] = Path("."),
    cik: Annotated[int | None, typer.Option(help="Use a known CIK and verify its ticker.")] = None,
) -> None:
    """Collect SEC facts and report their filing-time coverage."""
    try:
        quarters, count, joined, total = Project(project).fetch_edgar(
            ticker, concept=concept, cik=cik
        )
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
        typer.echo(f"EDGAR collection failed: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(
        f"{ticker} {concept}: {quarters} reported quarterly vintages, "
        f"{count} derived Q4 vintages. Filing times joined for "
        f"{joined}/{total} source facts."
    )


@app.command(rich_help_panel=ADVANCED)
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
        rows = Project(project).vintages(series, period_end=end)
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

    try:
        count = Project(project).fetch_wikimedia(
            article, start=date.fromisoformat(start), end=date.fromisoformat(end)
        )
        typer.echo(
            f"Collected {count} daily observations for {article}. Historical timing: assumed."
        )
    except (OSError, ValueError, KeyError, TypeError, duckdb.Error, yaml.YAMLError) as exc:
        typer.echo(f"Wikimedia collection failed: {exc}", err=True)
        raise typer.Exit(1) from exc


@app.command("export", rich_help_panel=ADVANCED)
def export_snapshot(
    series: Annotated[list[str], typer.Option(help="Repeat for each required series.")],
    out: Annotated[Path, typer.Option(help="New directory for the complete Parquet bundle.")],
    as_of: Annotated[str | None, typer.Option(help="Offset-aware cutoff, default now.")] = None,
    project: Annotated[Path, typer.Option()] = Path("."),
    inspection: Annotated[
        bool, typer.Option(help="Label an inspection copy with gate findings.")
    ] = False,
) -> None:
    """Export one eligible vintage per period with evidence and source declarations."""
    from datetime import datetime

    import duckdb

    try:
        cutoff = datetime.fromisoformat(as_of) if as_of else None
        count = (
            Project(project).export(series, as_of=cutoff, out=out, inspection=inspection).row_count
        )
    except (OSError, ValueError, KeyError, duckdb.Error, yaml.YAMLError) as exc:
        typer.echo(f"Export failed: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(
        f"Exported {count} observations to {out} ({'inspection' if inspection else 'declared'})."
    )


@app.command("import-csv", rich_help_panel=ADVANCED)
def csv_snapshot(
    path: Annotated[Path, typer.Argument(help="UTF-8 CSV snapshot.")],
    source: Annotated[str, typer.Option(help="Source ID matching passports/<source>.yaml.")],
    project: Annotated[Path, typer.Option()] = Path("."),
) -> None:
    """Record a local file and ingest its observations at receipt time."""
    import csv

    import duckdb

    try:
        count = Project(project).import_csv(path, source=source)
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


class OutputFormat(StrEnum):
    path = "path"
    json = "json"
    md = "md"


@app.command(rich_help_panel=ADVANCED)
def pull(
    ticker: Annotated[str, typer.Argument(help="SEC ticker symbol, e.g. ETSY.")],
    article: Annotated[str | None, typer.Option(help="Add English Wikipedia pageviews.")] = None,
    concept: Annotated[
        str, typer.Option(help="SEC concept: revenue or operating_income.")
    ] = "revenue",
    as_of: Annotated[str | None, typer.Option(help="Offset-aware timestamp; default: now.")] = None,
    out: Annotated[
        Path | None, typer.Option(help="New bundle directory; generated if omitted.")
    ] = None,
    project: Annotated[Path, typer.Option(help="Project directory; created if needed.")] = Path(
        "."
    ),
    output_format: Annotated[
        OutputFormat, typer.Option("--format", help="Output to stdout.")
    ] = OutputFormat.path,
    period_end: Annotated[
        str | None, typer.Option(help="Filter JSON/Markdown to YYYY-MM-DD.")
    ] = None,
    limit: Annotated[
        int | None, typer.Option(min=1, help="Maximum JSON/Markdown rows, newest first.")
    ] = None,
    inspection: Annotated[bool, typer.Option(help="Write a labeled inspection bundle.")] = False,
) -> None:
    """Pull SEC financial history. Print a bundle path, JSON records, or a Markdown table."""
    from datetime import date, datetime

    import duckdb

    try:
        if output_format == OutputFormat.path and (period_end is not None or limit is not None):
            raise ValueError("--period-end and --limit require --format json or md")
        end = date.fromisoformat(period_end) if period_end is not None else None
        feed = Project(project).pull(
            ticker,
            article=article,
            concept=concept,
            as_of=datetime.fromisoformat(as_of) if as_of is not None else None,
            out=out,
            inspection=inspection,
        )
        if output_format == OutputFormat.json:
            typer.echo(json.dumps(feed.to_dict(period_end=end, limit=limit), allow_nan=False))
        elif output_format == OutputFormat.md:
            typer.echo(feed.to_markdown(period_end=end, limit=limit), nl=False)
        else:
            typer.echo(feed.directory)
    except (OSError, ValueError, KeyError, TypeError, duckdb.Error, yaml.YAMLError) as exc:
        typer.echo(f"Pull failed: {exc}", err=True)
        raise typer.Exit(1) from exc


@app.command(rich_help_panel=ADVANCED)
def compare(
    before: Annotated[Path, typer.Argument(help="Baseline export bundle directory.")],
    after: Annotated[Path, typer.Argument(help="Comparison export bundle directory.")],
) -> None:
    """Print a JSON comparison by series and fiscal period, including revision markers."""
    import duckdb

    from passport.comparison import compare_bundles

    try:
        typer.echo(json.dumps(compare_bundles(before, after), allow_nan=False))
    except (OSError, ValueError, KeyError, duckdb.Error) as exc:
        typer.echo(f"Comparison failed: {exc}", err=True)
        raise typer.Exit(1) from exc


class RecordFormat(StrEnum):
    json = "json"
    md = "md"


@app.command(rich_help_panel=ADVANCED)
def read(
    bundle: Annotated[Path, typer.Argument(help="Completed bundle directory.")],
    output_format: Annotated[RecordFormat, typer.Option("--format")] = RecordFormat.json,
    period_end: Annotated[str | None, typer.Option(help="Fiscal period end, YYYY-MM-DD.")] = None,
    limit: Annotated[int | None, typer.Option(min=1, help="Maximum rows, newest first.")] = None,
) -> None:
    """Read a saved bundle offline as JSON or Markdown."""
    from datetime import date

    import duckdb

    from passport.render import markdown

    try:
        end = date.fromisoformat(period_end) if period_end else None
        records = read_bundle(bundle, period_end=end, limit=limit)
        if output_format == RecordFormat.md:
            typer.echo(markdown(records), nl=False)
        else:
            typer.echo(json.dumps(records, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, duckdb.Error) as exc:
        typer.echo(f"Read failed: {exc}", err=True)
        raise typer.Exit(1) from exc


@app.command("reconcile", rich_help_panel=ADVANCED)
def reconcile_csv(
    extract: Annotated[
        Path, typer.Argument(help="Warehouse CSV with one row per fiscal period and series.")
    ],
    bundle: Annotated[Path, typer.Option(help="Dated Passport reference bundle.")],
    fail_on_difference: Annotated[
        bool, typer.Option(help="Exit 3 when any row needs review.")
    ] = False,
) -> None:
    """Compare a warehouse extract with a saved reference. Emit a JSON exception report."""
    import csv

    import duckdb

    from passport import reconcile

    try:
        report = reconcile(extract, bundle)
        typer.echo(json.dumps(report, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, csv.Error, duckdb.Error) as exc:
        typer.echo(f"Reconciliation failed: {exc}", err=True)
        raise typer.Exit(1) from exc
    if fail_on_difference and report["exceptions"]:
        raise typer.Exit(3)


@app.command(short_help=FRONT_DOORS["demo"])
def demo(
    incident_account: Annotated[
        Path | None, typer.Option(help="Replay the incident in a new local account directory.")
    ] = None,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print all six filing receipts.")
    ] = False,
    output_format: Annotated[
        str | None, typer.Option("--format", help="Public replay output: text (default) or json.")
    ] = None,
) -> None:
    """Replay Berkshire and Hertz revenue statement cells from packaged SEC filings offline."""
    if output_format not in (None, "text", "json"):
        raise typer.BadParameter("Use passport demo --format text or --format json.")
    if json_output and output_format == "text":
        raise typer.BadParameter("Choose one output, e.g. passport demo --format json.")
    if incident_account is not None and (output_format is not None or json_output):
        raise typer.BadParameter("Use passport demo --incident-account DIR on its own.")
    if incident_account is None:
        from passport.filing_demo_replay import render, replay

        try:
            report = replay()
        except (OSError, ValueError) as exc:
            typer.echo(f"Demo evidence failed: {exc}", err=True)
            raise typer.Exit(1) from exc
        typer.echo(
            json.dumps(report, indent=2)
            if json_output or output_format == "json"
            else render(report)
        )
    else:
        from passport.onboarding import seed_example

        try:
            incident_account.mkdir(parents=True, exist_ok=False)
        except FileExistsError as exc:
            raise typer.BadParameter("Choose a new directory for the demo account") from exc
        ident = seed_example(incident_account)
        typer.echo(f"NEW #{ident} ETSY 2025-09-30 VALUE_MISMATCH")
        typer.echo(f"Investigate in your browser: passport watch --account {incident_account} desk")


@app.command(rich_help_panel=ADVANCED)
def fred(
    series: Annotated[str, typer.Argument(help="FRED series ID, for example GDP or UNRATE.")],
    project: Annotated[
        Path, typer.Option(help="Directory for .env.local and the raw receipt.")
    ] = Path("."),
    as_of: Annotated[
        str | None,
        typer.Option(help="Vintage date YYYY-MM-DD; defaults to today in US Central time."),
    ] = None,
    start: Annotated[str | None, typer.Option(help="Inclusive observation start date.")] = None,
    end: Annotated[str | None, typer.Option(help="Inclusive observation end date.")] = None,
    limit: Annotated[
        int, typer.Option(min=1, max=100000, help="Maximum observations, newest first.")
    ] = 10,
) -> None:
    """Read a dated macroeconomic series from FRED/ALFRED as JSON."""
    from datetime import date

    import duckdb

    from passport.connectors.fred import fred_observations

    try:
        result = fred_observations(
            series,
            project=project,
            as_of=date.fromisoformat(as_of) if as_of else None,
            start=date.fromisoformat(start) if start else None,
            end=date.fromisoformat(end) if end else None,
            limit=limit,
        )
        typer.echo(json.dumps(result))
    except (ValueError, KeyError, OSError, duckdb.Error, yaml.YAMLError) as exc:
        typer.echo(f"FRED lookup failed: {exc}", err=True)
        raise typer.Exit(1) from exc


@app.command(short_help=FRONT_DOORS["start"])
def start(
    account: Annotated[
        Path | None, typer.Option(envvar="PASSPORT_ACCOUNT", help="Account directory to open.")
    ] = None,
    port: Annotated[int, typer.Option(min=0, max=65535)] = 0,
    launch: Annotated[bool, typer.Option("--open/--no-open")] = True,
) -> None:
    """Open your persistent personal desk. All external services are optional."""
    from passport.watch_cli import launch_desk

    directory = account if account else Path.home() / ".local" / "share" / "passport" / "personal"
    launch_desk(directory.resolve(), port, launch, False)


@fetch_app.command("filing-proof")
def fetch_filing_proof(
    ticker: str,
    accession: str,
    cik: Annotated[int, typer.Option()],
    concept: Annotated[str, typer.Option()] = "revenue",
    project: Annotated[Path, typer.Option()] = Path("."),
) -> None:
    """Collect consolidated statement proof for an ingested SEC accession."""
    import duckdb
    from lxml import etree

    from passport.filing_proof import collect_proof

    try:
        count = collect_proof(project, ticker, concept, accession, cik)
    except (ValueError, OSError, KeyError, duckdb.Error, etree.XMLSyntaxError) as exc:
        typer.echo(f"Filing proof collection failed: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"Stored {count} filing candidates.")


@app.command("freeze-inventory", rich_help_panel=ADVANCED)
def freeze_inventory(
    ticker: str,
    cik: Annotated[str, typer.Option(help="Issuer's SEC central index key.")],
    start: Annotated[str, typer.Option(help="First filing date (YYYY-MM-DD).")],
    end: Annotated[str, typer.Option(help="Last filing date (YYYY-MM-DD).")],
    project: Annotated[Path, typer.Option()] = Path("."),
) -> None:
    """Pin the local SEC receipts for this issuer and filing window."""
    from datetime import date

    import duckdb

    from passport.verify_inventory import materialize_inventory

    try:
        ident = materialize_inventory(
            project, ticker, cik, start=date.fromisoformat(start), end=date.fromisoformat(end)
        )
    except (ValueError, OSError, KeyError, duckdb.Error) as exc:
        typer.echo(f"Unable to freeze inventory: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(ident)


@app.command(short_help=FRONT_DOORS["verify"])
def verify(
    csv: Annotated[Path, typer.Argument(help="Submitted CSV with exact fiscal dates and units.")],
    as_of: Annotated[
        str | None, typer.Option(help="Filing mode only. Eastern date or offset-aware instant.")
    ] = None,
    project: Annotated[
        Path | None, typer.Option(help="Check SEC filing evidence in this project (default: .).")
    ] = None,
    bundle: Annotated[
        Path | None,
        typer.Option(help="Instead compare with one saved snapshot at its recorded cutoff."),
    ] = None,
    format: Annotated[str, typer.Option(help="Output to stdout: json (default) or md.")] = "json",
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Check readiness without scoring or collecting.")
    ] = False,
) -> None:
    """Check at a historical date (--as-of) or match a saved snapshot (--bundle).

    For filing proof, use passport verify INPUT.csv --project DIR --as-of YYYY-MM-DD.
    For snapshot agreement, use passport verify INPUT.csv --bundle DIR.
    Add --dry-run to inspect the selected context and preparation steps.
    """
    from passport.verify import markdown, verify_rows
    from passport.verify_input import InputError

    if format not in {"json", "md"}:
        raise typer.BadParameter("Choose json or md.", param_hint="--format")
    if bundle is not None and project is not None:
        raise typer.BadParameter("Choose one source, e.g. passport verify INPUT.csv --bundle DIR.")
    if bundle is not None and as_of is not None:
        raise typer.BadParameter("A snapshot carries its cutoff. Remove --as-of or use --project.")
    if bundle is None and as_of is None:
        raise typer.BadParameter(
            "Filing proof requires --as-of YYYY-MM-DD or an offset-aware timestamp."
        )
    try:
        if dry_run or bundle is not None:
            from passport.verify_plan import (
                report_exit,
                report_markdown,
                verification_plan,
                verify_bundle,
            )

            if dry_run:
                result = verification_plan(csv, project=project, bundle=bundle, as_of=as_of)
            else:
                assert bundle is not None
                result = verify_bundle(csv, bundle)
            typer.echo(
                report_markdown(result).rstrip() if format == "md" else json.dumps(result, indent=2)
            )
            raise typer.Exit(report_exit(result))
        assert as_of is not None
        report = verify_rows(csv, project=project or Path("."), as_of=as_of)
    except InputError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    except OSError as exc:
        typer.echo(
            "Cannot read the selected input or source. Check its path and permissions.", err=True
        )
        raise typer.Exit(1) from exc
    typer.echo(markdown(report).rstrip() if format == "md" else json.dumps(report, indent=2))
    if report["run_status"] != "OK":
        raise typer.Exit(1)
    if any(not r["status"].startswith("MATCH_") for r in report["rows"]):
        raise typer.Exit(3)
