"""Single-account incident desk, served on loopback."""

import re
import secrets
import sqlite3
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs
from xml.etree.ElementTree import ParseError

import duckdb
import yaml

from passport import ntfy, watch
from passport.connectors.gleif import lookup as entity_lookup
from passport.connectors.openfigi import lookup
from passport.investigate import investigate
from passport.questions import answer
from passport.review import review_page


def make_desk(account: Path, port: int = 0, *, ai: bool = False) -> HTTPServer:
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        server: HTTPServer

        def valid_host(self) -> bool:
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def do_GET(self) -> None:
            if not self.valid_host():
                self.send_error(403)
                return
            brief = re.fullmatch(r"/brief/(\d+)", self.path)
            if self.path != "/" and not brief:
                self.send_error(404)
                return
            try:
                with watch.store(account) as db:
                    page = review_page(
                        account, db, "" if brief else token, int(brief[1]) if brief else None, ai=ai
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
            route = re.fullmatch(
                r"/incident/(\d+)/(investigate|update|ask|instruments|entities)", self.path
            )
            if not route:
                self.send_error(404)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 32_768:
                    self.send_error(413)
                    return
                form = parse_qs(
                    self.rfile.read(size).decode(), keep_blank_values=True, max_num_fields=6
                )
                if form.get("token") != [token]:
                    self.send_error(403)
                    return
                ident = int(route[1])
                with watch.store(account) as db:
                    if route[2] == "investigate":
                        investigate(account, db, ident)
                    elif route[2] == "entities":
                        entity_lookup(account, db, ident, form["name"][0])
                    elif route[2] == "instruments":
                        lookup(account, db, ident, form["exchange"][0])
                    elif route[2] == "ask":
                        if not ai:
                            self.send_error(403)
                            return
                        answer(db, ident, form["question"][0])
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
                            ntfy.attempt(account, db)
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
            self.send_response(HTTPStatus.SEE_OTHER)
            self.send_header("Location", f"/#case-{ident}")
            self.end_headers()

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
