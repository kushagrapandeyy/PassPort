"""Single-account incident desk, served on loopback."""

import re
import secrets
import sqlite3
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs
from xml.etree.ElementTree import ParseError

import duckdb
import yaml

from passport import desk_guidance, ntfy, onboarding, watch
from passport.connectors.gleif import lookup as entity_lookup
from passport.connectors.openfigi import lookup
from passport.investigate import investigate
from passport.questions import answer
from passport.review import review_page


def make_desk(account: Path, port: int = 0, *, ai: bool = False) -> HTTPServer:
    token = secrets.token_urlsafe(32)

    setup_lock = Lock()
    feedback: dict[str, tuple[str, str]] = {}
    practice_account = account / ".passport" / "practice"

    class Handler(BaseHTTPRequestHandler):
        server: HTTPServer

        def valid_host(self) -> bool:
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def do_GET(self) -> None:
            if not self.valid_host():
                self.send_error(403)
                return
            practice = self.path.startswith("/example/")
            path = self.path.removeprefix("/example") if practice else self.path
            root = practice_account if practice else account
            brief = re.fullmatch(r"/brief/(\d+)", path)
            setup = (
                re.fullmatch(r"/setup(?:\?result=([a-zA-Z0-9_-]+))?", path)
                if not practice
                else None
            )
            if path != "/" and not brief and not setup:
                self.send_error(404)
                return
            try:
                with watch.store(root, preview=True) as db:
                    if setup:
                        with setup_lock:
                            notice, body = feedback.get(setup[1], ("", ""))
                        page = onboarding.page(
                            root, db, token, notice=notice, body=body, session_ai=ai
                        )
                    else:
                        page = review_page(
                            root,
                            db,
                            "" if brief else token,
                            int(brief[1]) if brief else None,
                            ai=not practice
                            and (ai or onboarding.preferences(db).get("ai") == "on"),
                            practice=practice,
                        )
            except ValueError:
                self.send_error(404, "Incident unavailable")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
                "frame-ancestors 'none'; base-uri 'none'",
            )
            if brief:
                self.send_header(
                    "Content-Disposition", f'attachment; filename="incident-{brief[1]}.html"'
                )
            self.end_headers()
            self.wfile.write(page.encode())

        def do_POST(self) -> None:
            if (
                not self.valid_host()
                or self.headers.get("Origin") != f"http://127.0.0.1:{self.server.server_port}"
            ):
                self.send_error(403)
                return
            practice = self.path.startswith("/example/")
            path = self.path.removeprefix("/example") if practice else self.path
            root = practice_account if practice else account
            setup = re.fullmatch(r"/setup/([a-z-]+)", path) if not practice else None
            route = re.fullmatch(
                r"/incident/(\d+)/(investigate|update|ask|instruments|entities)", path
            )
            if not route and not setup:
                self.send_error(404)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 32_768:
                    self.send_error(413)
                    return
                form = parse_qs(
                    self.rfile.read(size).decode(), keep_blank_values=True, max_num_fields=8
                )
                if form.get("token") != [token]:
                    self.send_error(403)
                    return
                if setup:
                    with setup_lock:
                        if setup[1] == "example":
                            onboarding.seed_example(practice_account)
                            location = "/example/"
                        else:
                            preview = (
                                setup[1] in desk_guidance.READ_ONLY_ACTIONS
                                or setup[1] == "prepare-collection"
                            )
                            with watch.store(account, preview=preview) as db:
                                try:
                                    notice, body = onboarding.configure(
                                        setup[1], account, db, form, token=token
                                    )
                                except (
                                    ValueError,
                                    OSError,
                                    KeyError,
                                    duckdb.Error,
                                    yaml.YAMLError,
                                ) as exc:
                                    notice, body = f"Setup: {exc}", ""
                            tag = secrets.token_urlsafe(12)
                            if len(feedback) >= 16:
                                feedback.pop(next(iter(feedback)))
                            feedback[tag] = (notice, body)
                            location = "/setup?result=" + tag
                    self.redirect(location)
                    return
                assert route is not None
                if practice and route[2] not in {"investigate", "update"}:
                    self.send_error(403, "Practice mode is offline")
                    return
                ident = int(route[1])
                with watch.store(root) as db:
                    if route[2] == "investigate":
                        investigate(root, db, ident)
                    elif route[2] == "entities":
                        entity_lookup(root, db, ident, form["name"][0])
                    elif route[2] == "instruments":
                        lookup(root, db, ident, form["exchange"][0])
                    elif route[2] == "ask":
                        if practice or not (ai or onboarding.preferences(db).get("ai") == "on"):
                            self.send_error(403)
                            return
                        answer(db, ident, form["question"][0], account=root)
                    else:
                        action = form["action"][0]
                        if action not in {"take", "escalate", "resolve"}:
                            raise ValueError("Unknown incident action")
                        db.execute("BEGIN IMMEDIATE")
                        case = watch.details(db, ident)
                        if int(form["revision"][0]) != len(case["history"]):
                            self.send_error(
                                409,
                                "This incident changed. Reload the desk and review the handoff.",
                            )
                            return
                        watch.handoff(db, ident, action, form["owner"][0], form["note"][0])
                        if action == "escalate":
                            ntfy.attempt(root, db)
            except (
                ValueError,
                KeyError,
                OSError,
                ParseError,
                sqlite3.Error,
                duckdb.Error,
                yaml.YAMLError,
            ) as exc:
                self.send_error(400, explain=str(exc))
                return
            self.redirect(("/example" if practice else "") + f"/#case-{ident}")

        def redirect(self, location: str) -> None:
            self.send_response(HTTPStatus.SEE_OTHER)
            self.send_header("Location", location)
            self.end_headers()

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
