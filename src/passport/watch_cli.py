"""Terminal commands for a local account's watchlist and incident inbox."""

import json
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from passport import ntfy, watch

app = typer.Typer(
    no_args_is_help=True, help="Monitor an account and hand off filing discrepancies."
)


@contextmanager
def account_store(path: Path) -> Iterator[sqlite3.Connection]:
    try:
        with watch.store(path) as db:
            yield db
    except (OSError, sqlite3.Error, ValueError) as exc:
        typer.echo(f"Watch failed: {exc}", err=True)
        raise typer.Exit(1) from exc


@app.callback()
def account(
    ctx: typer.Context,
    account: Annotated[
        Path, typer.Option(envvar="PASSPORT_ACCOUNT", help="Local account directory.")
    ] = Path("."),
) -> None:
    ctx.obj = account.resolve()


@app.command()
def bookmark(
    ctx: typer.Context,
    ticker: str,
    extract: Annotated[Path | None, typer.Option(exists=True, dir_okay=False)] = None,
    bundle: Annotated[
        Path | None,
        typer.Option(
            exists=True,
            file_okay=False,
            help="Use a saved bundle. Omit to refresh SEC on every run.",
        ),
    ] = None,
    concept: str = "revenue",
) -> None:
    """Bookmark a ticker for filing revisions or compare an optional warehouse CSV."""
    with account_store(ctx.obj) as db:
        watch.bookmark(db, ticker, concept, extract, bundle)
    typer.echo(f"Watching {ticker.upper()} {concept}")


@app.command()
def remove(ctx: typer.Context, ticker: str, concept: str = "revenue") -> None:
    """Stop monitoring a series and keep its incident history."""
    with account_store(ctx.obj) as db, db:
        symbol = ticker.strip().upper()
        cursor = db.execute("DELETE FROM bookmark WHERE ticker=? AND concept=?", (symbol, concept))
        if not cursor.rowcount:
            raise ValueError("No such bookmark")
        db.execute("DELETE FROM checkpoint WHERE series=?", (f"edgar:{symbol}:{concept}",))
        db.execute("UPDATE incident SET present=0 WHERE ticker=? AND concept=?", (symbol, concept))
    typer.echo(f"Removed {symbol} {concept}")


@app.command("list")
def list_bookmarks(ctx: typer.Context) -> None:
    """List bookmarked companies and their inputs."""
    with account_store(ctx.obj) as db:
        typer.echo(json.dumps(watch.bookmarks(db)))


@app.command()
def run(
    ctx: typer.Context,
    inspection: bool = False,
    every: Annotated[
        int | None, typer.Option(min=1, help="Repeat in the foreground after this many minutes.")
    ] = None,
) -> None:
    """Check all bookmarks and prompt on new incidents. Omit --every for a single batch."""
    while True:
        with account_store(ctx.obj) as db:
            report = watch.run(db, ctx.obj, inspection)
            if warning := ntfy.attempt(ctx.obj, db):
                report["errors"].append({"notification": warning})
        typer.echo(json.dumps(report))
        for alert in report["new_incidents"]:
            typer.echo(
                f"NEW #{alert['id']} {alert['ticker']} {alert['period_end']} {alert['reason']}"
                f" — inspect with passport watch show {alert['id']} in this account",
                err=True,
            )
        if every is None:
            if report["errors"] or report["new_incidents"]:
                raise typer.Exit(1 if report["errors"] else 3)
            return
        time.sleep(60 * every)


@app.command()
def inbox(ctx: typer.Context) -> None:
    """List this account's incident IDs, owners and states."""
    with account_store(ctx.obj) as db:
        typer.echo(json.dumps(watch.inbox(db)))


@app.command()
def show(ctx: typer.Context, incident: int) -> None:
    """Read original evidence and handoff history."""
    with account_store(ctx.obj) as db:
        typer.echo(json.dumps(watch.details(db, incident), indent=2))


class Action(StrEnum):
    take = "take"
    escalate = "escalate"
    resolve = "resolve"


@app.command()
def update(
    ctx: typer.Context,
    incident: int,
    action: Action,
    owner: Annotated[str, typer.Option()],
    note: str = "",
) -> None:
    """Take ownership, escalate to a named reviewer, or record a resolution."""
    with account_store(ctx.obj) as db:
        watch.handoff(db, incident, action, owner, note)
        if action == "escalate" and (warning := ntfy.attempt(ctx.obj, db)):
            typer.echo(f"Escalation recorded; delivery pending: {warning}", err=True)
    typer.echo(f"Recorded {action.value} for #{incident} ({owner})")


@app.command()
def review(
    ctx: typer.Context,
    launch: Annotated[
        bool, typer.Option("--open/--no-open", help="Open the snapshot in your browser.")
    ] = True,
) -> None:
    """Render a local HTML review with filing comparisons, owners and handoff history."""
    import webbrowser

    from passport.review import write_review

    with account_store(ctx.obj) as db:
        output = write_review(ctx.obj, db)
    typer.echo(str(output))
    if launch:
        webbrowser.open(output.as_uri())


@app.command()
def investigate(ctx: typer.Context, incident: int) -> None:
    """Corroborate a filing amount and look for a period-matched revenue explanation."""
    from xml.etree.ElementTree import ParseError

    import duckdb
    import yaml

    from passport.investigate import investigate as check_filing

    with account_store(ctx.obj) as db:
        try:
            typer.echo(json.dumps(check_filing(ctx.obj, db, incident), indent=2))
        except (ParseError, duckdb.Error, yaml.YAMLError) as exc:
            raise ValueError(str(exc)) from exc


@app.command()
def desk(
    ctx: typer.Context,
    port: Annotated[int, typer.Option(min=0, max=65535)] = 0,
    enable_ai: Annotated[
        bool, typer.Option(help="Enable optional OpenAI questions for this session.")
    ] = False,
    launch: Annotated[bool, typer.Option("--open/--no-open")] = True,
) -> None:
    """Open the interactive local desk. Ctrl-C stops the server."""
    launch_desk(ctx.obj, port, launch, enable_ai)


def launch_desk(account: Path, port: int, launch: bool, enable_ai: bool) -> None:
    import webbrowser

    from passport.desk import make_desk

    with make_desk(account, port, ai=enable_ai) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        typer.echo(url)
        if launch:
            try:
                opened = webbrowser.open(url)
            except (OSError, webbrowser.Error):
                opened = False
            if not opened:
                typer.echo(
                    "No browser opened. Run again with --no-open and use the printed URL.", err=True
                )
                raise typer.Exit(1)
        server.serve_forever()


@app.command()
def instruments(ctx: typer.Context, incident: int, exchange: str = "US") -> None:
    """Look up current listed equity identifiers through OpenFIGI (no key required)."""
    import duckdb

    from passport.connectors.openfigi import lookup

    with account_store(ctx.obj) as db:
        try:
            result = lookup(ctx.obj, db, incident, exchange)
        except duckdb.Error as exc:
            raise ValueError(str(exc)) from exc
        typer.echo(json.dumps(result, indent=2))


@app.command()
def entities(ctx: typer.Context, incident: int, name: Annotated[str, typer.Option()]) -> None:
    """Search GLEIF by legal name, including published parent relationship links."""
    import duckdb

    from passport.connectors.gleif import lookup

    with account_store(ctx.obj) as db:
        try:
            typer.echo(json.dumps(lookup(ctx.obj, db, incident, name), indent=2))
        except (KeyError, TypeError, duckdb.Error) as exc:
            raise ValueError("Unable to load GLEIF records.") from exc


class AlertAction(StrEnum):
    enable = "enable"
    disable = "disable"
    status = "status"
    test = "test"
    flush = "flush"


@app.command()
def alerts(
    ctx: typer.Context, action: Annotated[AlertAction, typer.Argument()] = AlertAction.status
) -> None:
    """Enable, test or manage ntfy delivery for this account. Disable discards pending alerts."""
    with account_store(ctx.obj) as db:
        if action == AlertAction.enable:
            ntfy.enable(ctx.obj, db)
        elif action == AlertAction.disable:
            with db:
                db.execute("DELETE FROM ntfy_config")
                db.execute("DELETE FROM ntfy_pending")
        elif action == AlertAction.test:
            url, token = ntfy.settings(ctx.obj)
            ntfy.publish(url, token, "Passport test notification")
            typer.echo("Test notification accepted by ntfy.")
        elif action == AlertAction.flush:
            typer.echo(f"Delivered {ntfy.flush(ctx.obj, db)} queued alerts.")
        enabled = bool(db.execute("SELECT 1 FROM ntfy_config").fetchone())
        pending = db.execute("SELECT count(*) FROM ntfy_pending").fetchone()[0]
        typer.echo(f"ntfy {'enabled' if enabled else 'disabled'} · {pending} pending")
