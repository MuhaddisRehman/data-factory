"""Local HTTP server for the app. Listens on 127.0.0.1 only. Ported from Game Factory's app.

Every API call must carry the session token that is written into the page when it is served.
A web page on another site cannot read that page, so it cannot get the token: this stops other
sites from driving the factory (which runs commands) through your browser. The Host header is
checked too, against DNS rebinding (a hostile name that resolves to 127.0.0.1).
"""

from __future__ import annotations

import json
import secrets
import threading
import urllib.request
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .controller import Controller

WEB = Path(__file__).resolve().parent / "web"
TOKEN_HEADER = "X-DF-Token"
TOKEN_BYTES = 24
ALLOWED_HOSTS = ("127.0.0.1", "localhost")
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
}
# Inline style attributes carry the lane colours; scripts may only come from this server.
SECURITY_POLICY = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self'"
)


def make_server(controller: Controller, port: int = 0) -> ThreadingHTTPServer:
    token = secrets.token_urlsafe(TOKEN_BYTES)

    class Handler(BaseHTTPRequestHandler):
        server_version = "Handoff"

        def log_message(self, *args: Any) -> None:  # keep the terminal quiet
            pass

        def _is_host_ok(self) -> bool:
            return (self.headers.get("Host") or "").split(":")[0] in ALLOWED_HOSTS

        def _is_authed(self) -> bool:
            return secrets.compare_digest(self.headers.get(TOKEN_HEADER) or "", token)

        def _json(self, data: Any, status: int = HTTPStatus.OK) -> None:
            body = json.dumps(data, default=str).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(length) or b"{}") if length else {}
            if not isinstance(data, dict):
                raise ValueError("expected a JSON object")
            return data

        def _static(self, relative: str) -> None:
            path = (WEB / relative).resolve()
            if WEB not in path.parents or not path.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            data = path.read_bytes()
            if path.name == "index.html":
                data = data.replace(b"{{TOKEN}}", token.encode())
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", TYPES.get(path.suffix, "application/octet-stream"))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", SECURITY_POLICY)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            if not self._is_host_ok():
                self.send_error(HTTPStatus.FORBIDDEN)
                return
            route = urlparse(self.path).path
            if not route.startswith("/api/"):
                self._static("index.html" if route in ("/", "") else route.lstrip("/"))
                return
            if not self._is_authed():
                self._json({"error": "bad token"}, HTTPStatus.FORBIDDEN)
                return
            views = {
                "/api/state": controller.state,
                "/api/history": controller.history,
                "/api/setup": controller.setup,
            }
            if route not in views:
                self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
                return
            try:
                self._json(views[route]())
            except Exception as exc:
                self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)

        def do_POST(self) -> None:  # noqa: N802
            if not (self._is_host_ok() and self._is_authed()):
                self._json({"error": "forbidden"}, HTTPStatus.FORBIDDEN)
                return
            route = urlparse(self.path).path
            if route == "/api/quit":
                self._json({"ok": True})
                controller.close()
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            try:
                body = self._body()
                jobs = controller.setup_jobs
                actions = {
                    "/api/start": lambda: controller.start(),
                    "/api/stop": lambda: controller.stop(),
                    "/api/lanes/enabled": lambda: controller.set_lane_enabled(
                        str(body["name"]), bool(body["is_enabled"])
                    ),
                    "/api/setup/install": lambda: jobs.install(str(body["name"])),
                    "/api/setup/sign-in": lambda: jobs.sign_in(str(body["name"])),
                    "/api/setup/code": lambda: jobs.submit_code(
                        str(body["name"]), str(body["code"])
                    ),
                    "/api/setup/cancel": lambda: jobs.cancel(str(body["name"])),
                    "/api/setup/test": lambda: jobs.test(str(body["name"])),
                    "/api/setup/publishing": lambda: controller.set_publishing(
                        bool(body["is_pushing"])
                    ),
                    "/api/setup/shortcut": lambda: controller.add_shortcut(),
                    "/api/tickets/add": lambda: controller.add_ticket(body),
                    "/api/tickets/retry": lambda: controller.retry(str(body["key"])),
                    "/api/tickets/draft": lambda: controller.draft_ticket(
                        str(body["template"]), str(body["lane"]), str(body.get("idea", ""))
                    ),
                    "/api/tickets/draft/status": lambda: controller.draft_status(str(body["id"])),
                }
                if route not in actions:
                    self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
                    return
                self._json({"ok": True, "result": actions[route]()})
            except Exception as exc:  # every error reaches the page as a readable message
                self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server


def open_browser_quietly(url: str) -> None:
    """Opens the page without letting the browser print into this terminal. Chrome logs harmless
    errors (e.g. "zygote ... Broken pipe") when it hands the address to a window already open,
    because the browser it starts inherits our stdout and stderr."""
    import os
    import webbrowser

    saved = [os.dup(1), os.dup(2)]
    devnull = os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(devnull, 1)
        os.dup2(devnull, 2)
        webbrowser.open(url)
    finally:
        os.dup2(saved[0], 1)
        os.dup2(saved[1], 2)
        for descriptor in (*saved, devnull):
            os.close(descriptor)


def is_handoff_at(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=3) as response:  # noqa: S310 (our own address)
            return (response.headers.get("Server") or "").startswith("Handoff")
    except OSError:
        return False


def serve(controller: Controller, port: int, should_open_browser: bool = True) -> None:
    """Runs the app until Ctrl+C."""
    try:
        server = make_server(controller, port)
    except OSError:  # opened twice from the applications menu: show the one already running
        url = f"http://127.0.0.1:{port}/"
        if not is_handoff_at(url):
            raise
        print(f"Handoff is already open: {url}", flush=True)
        if should_open_browser:
            open_browser_quietly(url)
        return
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Handoff app: {url}  (Ctrl+C to quit)", flush=True)
    if should_open_browser:
        open_browser_quietly(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        controller.close()
        server.server_close()
