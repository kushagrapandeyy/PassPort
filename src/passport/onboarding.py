"""Account-scoped browser onboarding and optional connection settings."""

import hashlib
import os
import re
import sqlite3
from datetime import date
from html import escape
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory

from dotenv import dotenv_values, set_key, unset_key

from passport import desk_guidance, ntfy, watch
from passport.config import load_config
from passport.connectors.fred import fred_observations
from passport.desk_guidance import field, form
from passport.render import read_bundle
from passport.verify_bundle import verify_bundle


def preferences(db: sqlite3.Connection) -> dict[str, str]:
    return dict(db.execute("SELECT name,value FROM desk_setting"))


def remember(db: sqlite3.Connection, name: str, value: str) -> None:
    with db:
        db.execute("INSERT OR REPLACE INTO desk_setting VALUES (?,?)", (name, value))


def save_local(account: Path, values: dict[str, str]) -> None:
    """Atomically update managed keys; preserve unrelated settings and comments."""
    if not values:
        return
    path = account / ".env.local"
    if any(os.getenv(k) for k in values):
        raise ValueError("This setting comes from the launch environment. Change it there.")
    if any(any(c in v for c in "\r\n\0") for v in values.values()):
        raise ValueError("Enter each setting on one line.")
    with TemporaryDirectory(dir=account) as directory:
        temp = Path(directory) / "settings"
        temp.write_bytes(path.read_bytes() if path.exists() else b"")
        for key, value in values.items():
            if value:
                set_key(str(temp), key, value)
            elif key in dotenv_values(temp, interpolate=False):
                unset_key(str(temp), key)
        temp.chmod(0o600)
        temp.replace(path)


def seed_example(account: Path) -> int:
    examples = Path(str(files("passport").joinpath("legacy_incident")))
    if not examples.is_dir():
        examples = Path(__file__).resolve().parents[2] / "examples/etsy"
    with watch.store(account) as db:
        existing = watch.inbox(db)
        if existing:
            return int(existing[0]["id"])
        for vintage in ("before", "after"):
            watch.bookmark(db, "ETSY", "revenue", examples / "warehouse.csv", examples / vintage)
            batch = watch.run(db, account, inspection=True)
            if batch["errors"]:
                raise ValueError(str(batch["errors"]))
        return int(batch["new_incidents"][0]["id"])


def page(
    account: Path,
    db: sqlite3.Connection,
    token: str,
    *,
    notice: str = "",
    body: str = "",
    session_ai: bool = False,
) -> str:
    local = dotenv_values(account / ".env.local", interpolate=False)
    prefs = preferences(db)

    def configured(key: str) -> bool:
        return bool(os.getenv(key) or local.get(key))

    enabled = bool(db.execute("SELECT 1 FROM ntfy_config").fetchone())
    label = load_config(account).client_label if (account / "passport.yaml").exists() else None
    sec = configured("PASSPORT_USER_AGENT") or bool(label)

    css = files("passport.templates").joinpath("review.css").read_text()

    def panel(title: str, status: str, text: str, controls: str) -> str:
        return (
            f'<article><header><h2>{title}</h2><span class="status">{status}</span></header>'
            f"<p>{text}</p>{controls}</article>"
        )

    def disclosure(title: str, controls: str) -> str:
        return f"<details><summary>{title}</summary>{controls}</details>"

    sec_form = form(
        token,
        "sec",
        field("Name or organization", "name") + field("Contact email", "email", "email"),
        "Save SEC contact",
    )
    if local.get("PASSPORT_USER_AGENT") and not os.getenv("PASSPORT_USER_AGENT"):
        sec_form += form(token, "forget-sec", "", "Remove saved contact")
    if sec:
        sec_form += form(
            token, "bookmark", field("Ticker", "ticker"), "Bookmark for revenue checks"
        )
        if watch.bookmarks(db):
            sec_form += form(
                token,
                "scan",
                "<p>Contacts SEC for live bookmarks and writes an inspection bundle. "
                "Enabled alerts can send notifications.</p>",
                "Run one check",
            )
    fred_form = form(token, "fred", field("FRED API key", "key", "password"), "Save key")
    if configured("FRED_API_KEY"):
        fred_form += form(
            token,
            "macro",
            field("Series ID, e.g. UNRATE", "series")
            + field("Vintage date (optional)", "date", "date", False),
            "Read latest three observations",
        )
        if not os.getenv("FRED_API_KEY"):
            fred_form += form(token, "forget-fred", "", "Remove saved key")
    ai = session_ai or prefs.get("ai") == "on"
    ai_form = form(
        token,
        "ai",
        field("OpenAI API key", "key", "password") + field("Model ID", "model"),
        "Enable model questions",
    )
    if not ai and configured("OPENAI_API_KEY") and configured("PASSPORT_OPENAI_MODEL"):
        ai_form = form(token, "use-ai", "", "Enable using configured credentials")
    if ai and not session_ai:
        ai_form += form(token, "forget-ai", "", "Disable model questions")
    if session_ai:
        ai_form = "<p>Questions are enabled by the launch flag for this session.</p>"
    if enabled:
        alerts = form(
            token,
            "disable-alerts",
            "<p>Disabling also discards unsent alerts.</p>",
            "Disable phone alerts",
        )
    else:
        alerts = form(
            token,
            "test-alerts",
            field("Topic URL from your ntfy app", "url", "url", False)
            + field("Publish token (only for protected topics)", "secret", "password", False)
            + "<p>Already configured? Leave both fields empty to test the saved destination.</p>",
            "Send test notification",
        )
        if prefs.get("tested_topic"):
            alerts += form(
                token,
                "enable-alerts",
                "<p>Confirm the test arrived on your device.</p>",
                "I received it — enable alerts",
            )
    offline = form(
        token,
        "bundle",
        field("Local bundle directory", "bundle")
        + field("Warehouse CSV path (optional)", "csv", required=False),
        "Inspect local data",
    )
    prep = desk_guidance.preparation_form(token)
    sections = desk_guidance.section(
        0,
        "prepare",
        desk_guidance.template_and_plan(token) + disclosure("Prepare an SEC archive", prep),
    )
    sections += desk_guidance.section(
        1,
        "snapshots",
        panel(
            "Saved bundles",
            "Offline",
            "Match a saved snapshot. Agreement uses its recorded cutoff and units. "
            "Filing-cell proof requires a historical check.",
            disclosure("Open local data", offline),
        )
        + disclosure("Compare two saved bundles", desk_guidance.compare_form(token)),
    )
    sections += desk_guidance.section(
        2,
        "monitor",
        panel(
            "SEC watchlist",
            "Contact set" if sec else "Optional",
            "Watch quarterly revenue. SEC requests include your contact identity.",
            disclosure("Manage live collection", sec_form),
        )
        + panel(
            "Phone alerts",
            "On" if enabled else "Off",
            "Subscribe in the ntfy app. Use an access-controlled topic for private alerts.",
            disclosure("Manage notifications", alerts),
        )
        + '<p><a href="/">Open incident inbox and reviewer handoffs</a></p>',
    )
    sections += desk_guidance.section(
        3,
        "sources",
        panel(
            "Economic data",
            "Key configured" if configured("FRED_API_KEY") else "Optional",
            "Read FRED series at a historical vintage using your free key.",
            disclosure("Manage FRED", fred_form),
        )
        + panel(
            "Model questions",
            "On" if ai else "Off",
            "Ask questions about incident evidence. OpenAI bills each submitted question.",
            disclosure("Manage AI", ai_form),
        ),
    )
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Workspace setup · Passport</title><style>{css}</style><main>
    <div class="mast"><b>Passport</b><a href="/">Back to desk</a></div><h1>Workspace setup</h1>
    <p>{escape(account.name)} · Choose only what you need. You can return here anytime.</p>
    {f'<p role="status" class="finding">{escape(notice)}</p>' if notice else ""}{body}
    {desk_guidance.introduction(token)}{sections}<article><h2>Available on demand</h2>
    <p>Each incident includes OpenFIGI instrument search and GLEIF legal entity search.
    Both lookups are keyless and contact the provider only on submission. OpenFIGI returns current
    instrument candidates. GLEIF can return multiple entity candidates. Confirm identity and
    historical applicability.</p>
    <details><summary>Files, research signals and automation</summary>
    <p>Use <code>passport reconcile --help</code> for warehouse CSV checks and
    <code>passport read --help</code> to read saved bundles offline.
    <code>passport pull --help</code> includes the optional Wikimedia pageview signal.
    Run <code>passport watch run --help</code> for scheduled or recurring checks.
    The Python library and optional MCP server use the same project.</p>
    <p><a href="https://github.com/kushagrapandeyy/PassPort/blob/dev/docs/usage.md">
    CLI and Python examples</a>
    · <a href="https://github.com/kushagrapandeyy/PassPort/blob/dev/docs/install-and-mcp.md">
    MCP host setup</a></p></details></article>
    </main></html>"""


def configure(
    action: str,
    account: Path,
    db: sqlite3.Connection,
    fields: dict[str, list[str]],
    *,
    token: str = "",
) -> tuple[str, str]:
    def val(key: str) -> str:
        return fields.get(key, [""])[0].strip()

    if action == "prepare-collection":
        return "Preparation preview · local reads", desk_guidance.collection_step(
            val("project"), val("ticker"), val("cik"), val("concept"), val("start"), val("end")
        )
    if action in desk_guidance.READ_ONLY_ACTIONS and action != "bundle":
        return desk_guidance.guided(action, fields, token)
    if action == "bundle":
        bundle = Path(val("bundle")).expanduser()
        if not bundle.is_absolute():
            bundle = account / bundle
        if val("csv"):
            extract = Path(val("csv")).expanduser()
            report = verify_bundle(extract if extract.is_absolute() else account / extract, bundle)
            if report["run_status"] != "OK":
                return "Snapshot check stopped · zero rows checked", "".join(
                    "<p>" + escape(reason["message"]) + "</p>" for reason in report["findings"]
                )
            counts = report["counts"]
            return (
                f"Snapshot agreement at {report['as_of']} · {report['purpose']}. "
                f"{counts['matched']} of {counts['checked']} rows matched. "
                f"{counts['exceptions']} exceptions. Declaration: {report['declaration_status']}.",
                desk_guidance.details("Snapshot and exceptions", desk_guidance.receipt(report)),
            )
        data = read_bundle(bundle, limit=5)
        rows = "".join(
            f"<li>{escape(r['series_id'])} · {escape(r['period_end'])} · "
            f"{escape(str(r['value']))} {escape(r['unit'])}</li>"
            for r in data["observations"]
        )
        return (
            f"Showing {data['returned_rows']} of {data['matched_rows']} rows "
            f"as of {data['as_of']}. "
            f"Declarations: {data['declaration_status']}.",
            f"<ul>{rows}</ul>",
        )
    if action == "forget-sec":
        save_local(account, {"PASSPORT_USER_AGENT": ""})
        return "Saved SEC contact removed.", ""
    if action == "sec":
        if not val("name") or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", val("email")):
            raise ValueError("Enter a name and contact email.")
        save_local(account, {"PASSPORT_USER_AGENT": f"Passport ({val('name')}, {val('email')})"})
        return "SEC contact saved. You can now bookmark a ticker.", ""
    if action == "bookmark":
        ticker = val("ticker").upper()
        if any(b["ticker"] == ticker and b["concept"] == "revenue" for b in watch.bookmarks(db)):
            raise ValueError("That revenue series is already bookmarked.")
        watch.bookmark(db, ticker, "revenue", None, None)
        return f"Bookmarked {ticker}. Run one check to establish its baseline.", ""
    if action == "scan":
        result = watch.run(db, account, inspection=True)
        warning = ntfy.attempt(account, db)
        failures = [e["error"] for e in result["errors"]]
        return (
            f"Checked {result['bookmarks_checked']} bookmarks. "
            f"{len(result['new_incidents'])} new incidents. " + " ".join(failures) + (warning or "")
        ), ""
    if action == "fred":
        if not re.fullmatch(r"[a-z0-9]{32}", val("key")):
            raise ValueError("Enter the 32-character FRED key.")
        save_local(account, {"FRED_API_KEY": val("key")})
        return "FRED key saved.", ""
    if action == "macro":
        result = fred_observations(
            val("series"),
            project=account,
            as_of=date.fromisoformat(val("date")) if val("date") else None,
            limit=3,
        )
        rows = "".join(
            f"<tr><td>{escape(row['date'])}</td>"
            f"<td>{escape(str(row['value'])) if row['value'] is not None else 'Missing'}</td></tr>"
            for row in result["observations"]
        )
        return f"{result['series_id']} as of {result['as_of']}", (
            "<table><tr><th>Observation date</th><th>Value</th></tr>" + rows + "</table>"
            if rows
            else "<p>No observations for this selection.</p>"
        )
    if action == "forget-fred":
        save_local(account, {"FRED_API_KEY": ""})
        return "FRED key removed.", ""
    if action == "use-ai":
        local = dotenv_values(account / ".env.local", interpolate=False)
        if not all(
            os.getenv(k) or local.get(k) for k in ("OPENAI_API_KEY", "PASSPORT_OPENAI_MODEL")
        ):
            raise ValueError("Configure a key and model first.")
        remember(db, "ai", "on")
        return "Model questions enabled.", ""
    if action == "ai":
        if not val("key") or not val("model"):
            raise ValueError("Enter a model and key.")
        save_local(account, {"OPENAI_API_KEY": val("key"), "PASSPORT_OPENAI_MODEL": val("model")})
        remember(db, "ai", "on")
        return "Model questions enabled. Sending a question is a separate action.", ""
    if action == "forget-ai":
        save_local(
            account,
            {k: "" for k in ("OPENAI_API_KEY", "PASSPORT_OPENAI_MODEL") if not os.getenv(k)},
        )
        remember(db, "ai", "")
        return "Model questions disabled.", ""
    if action == "test-alerts":
        if db.execute("SELECT 1 FROM ntfy_config").fetchone():
            raise ValueError("Disable alerts before changing the destination.")
        url, secret = val("url"), val("secret")
        if url:
            ntfy.validate_url(url)
            if os.getenv("NTFY_TOPIC_URL") or os.getenv("NTFY_TOKEN"):
                raise ValueError(
                    "Leave both fields empty to test your launch environment settings."
                )
        elif secret:
            raise ValueError("Include the destination URL when entering a new token.")
        else:
            url, secret = ntfy.settings(account)
        ntfy.publish(url, secret, "Passport test notification")
        if val("url"):
            save_local(account, {"NTFY_TOPIC_URL": url, "NTFY_TOKEN": secret})
        remember(db, "tested_topic", hashlib.sha256(url.encode()).hexdigest())
        return (
            "Test accepted by ntfy. Confirm receipt under Manage notifications to enable delivery.",
            "",
        )
    if action == "enable-alerts":
        url, _ = ntfy.settings(account)
        if preferences(db).get("tested_topic") != hashlib.sha256(url.encode()).hexdigest():
            raise ValueError("Test this destination and confirm receipt first.")
        ntfy.enable(account, db)
        return "Phone alerts enabled for future incidents and escalations.", ""
    if action == "disable-alerts":
        with db:
            db.execute("DELETE FROM ntfy_config")
            db.execute("DELETE FROM ntfy_pending")
            db.execute("DELETE FROM desk_setting WHERE name='tested_topic'")
        return "Phone alerts disabled.", ""
    raise ValueError("Unknown setup action.")
