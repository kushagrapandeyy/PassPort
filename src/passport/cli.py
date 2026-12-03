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
