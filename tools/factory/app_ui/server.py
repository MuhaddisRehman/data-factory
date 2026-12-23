"""Local HTTP server for the app. Listens on 127.0.0.1 only. Ported from Game Factory's app.

Every API call must carry the session token that is written into the page when it is served.
A web page on another site cannot read that page, so it cannot get the token: this stops other
sites from driving the factory (which runs commands) through your browser. The Host header is
checked too, against DNS rebinding (a hostile name that resolves to 127.0.0.1).

The desktop app talks to the same server from its own web view (`data-factory serve`). That page has
a different origin (`tauri://localhost`, or `http://tauri.localhost` on Windows), so the server
answers the CORS preflight for exactly the origins it was given and refuses any other `Origin`.
The token reaches the desktop page through Tauri, never through HTML. Live updates come from
`GET /api/events` (Server-Sent Events, see stream.py).

In the desktop app the engine also chooses the project (see projects.py). With none open yet, it
serves the "Open a project" page instead of the control room. Opening another project ends the
engine with RESTART_EXIT_CODE, and the desktop shell starts it again at once on the new project.
"""

from __future__ import annotations

import json
import os
import secrets
import sys
import threading
import urllib.request
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, TextIO
from urllib.parse import urlparse

from ..engine import stop_commands
from ..new_project import ai_choices
from ..projects import NeedsSetup, ProjectError, ProjectSwitcher
from ..setup import SetupJobs, first_run_config
from .controller import Controller
from .stream import CLOSED, EventHub

WEB = Path(__file__).resolve().parent / "web"
TOKEN_HEADER = "X-DF-Token"
TOKEN_BYTES = 24
ALLOWED_HOSTS = ("127.0.0.1", "localhost")
# Where the Tauri web view runs: macOS and Linux, then Windows (http, and https if it is turned on).
DESKTOP_ORIGINS = ("tauri://localhost", "http://tauri.localhost", "https://tauri.localhost")
HANDSHAKE_PREFIX = "WORKSHOP-ENGINE "  # the desktop shell looks for this line on stdout
RESTART_EXIT_CODE = 75  # "start me again": another project was opened (engine.rs knows it too)
OPEN_PROJECT_PAGE = "open.html"
NEW_PROJECT_ROUTE = "/api/projects/new"
STREAM_WAIT_SECONDS = 1.0  # how long a stream waits for news before checking again
KEEPALIVE_SECONDS = 15.0
SHUTDOWN_WAIT_SECONDS = 10.0  # how long the factory may take to stop before the engine exits
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
}
# Inline style attributes carry the lane colours; scripts may only come from this server.
SECURITY_POLICY = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self'"
)


FIRST_RUN_POSTS = (  # the only actions there are before a project is open: setting up the AIs
    "/api/setup/install",
    "/api/setup/sign-in",
    "/api/setup/code",
    "/api/setup/cancel",
    "/api/setup/test",
)


class NoProject:
    """Stands in for the controller until a project is open. Nothing runs, but the AIs can be
    installed, signed in and tested, so a new person can get ready before they have a project."""

    is_running = False
    thread = None

    def __init__(self) -> None:
        self._setup_jobs: SetupJobs | None = None

    @property
    def setup_jobs(self) -> SetupJobs:
        if self._setup_jobs is None:
            self._setup_jobs = SetupJobs(first_run_config())
        return self._setup_jobs

    def state(self) -> dict[str, Any]:
        jobs = self._setup_jobs.view() if self._setup_jobs else {}
        return {"needs_project": True, "is_running": False, "log": [], "setup_jobs": jobs}

    def setup(self) -> dict[str, Any]:
        return {"tools": ai_choices()}

    def history(self) -> dict[str, Any]:
        return {"lanes": [], "scorecard": [], "runs": []}

    def close(self) -> None:
        """Ends everything Handoff started, such as an AI writing a new project: it must not keep
        working, or spending, without Handoff."""
        if self._setup_jobs:
            self._setup_jobs.close()
        stop_commands()


class EngineServer(ThreadingHTTPServer):
    """The HTTP server plus what its handlers share: the token and the event hub."""

    daemon_threads = True
    token: str
    hub: EventHub
    controller: Controller
    projects: ProjectSwitcher | None
    exit_code: int = 0

    def request_shutdown(self) -> None:
        """Stops claiming, cancels any install or sign-in, ends every event stream, then stops
        serving. Safe to call twice."""
        if getattr(self, "_is_shutting_down", False):
            return
        self._is_shutting_down = True
        self.controller.close()
        self.hub.close()
        threading.Thread(target=self.shutdown, daemon=True, name="shutdown").start()


def make_server(
    controller: Controller | NoProject,
    port: int = 0,
    allowed_origins: tuple[str, ...] = (),
    projects: ProjectSwitcher | None = None,
) -> EngineServer:
    token = secrets.token_urlsafe(TOKEN_BYTES)
    hub = EventHub(controller)

    class Handler(BaseHTTPRequestHandler):
        server_version = "Handoff"

        def log_message(self, *args: Any) -> None:  # keep the terminal quiet
            pass

        def _is_host_ok(self) -> bool:
            return (self.headers.get("Host") or "").split(":")[0] in ALLOWED_HOSTS

        def _is_authed(self) -> bool:
            return secrets.compare_digest(self.headers.get(TOKEN_HEADER) or "", token)

        def _own_origins(self) -> tuple[str, ...]:
            port_number = self.server.server_address[1]
            return tuple(f"http://{host}:{port_number}" for host in ALLOWED_HOSTS)

        def _cross_origin(self) -> str | None:
            """The request's Origin when it is an allowed other origin (the desktop web view)."""
            origin = self.headers.get("Origin")
            return origin if origin in allowed_origins else None

        def _is_origin_ok(self) -> bool:
            """No Origin (same-origin GET), our own page, or one of the allowed origins."""
            origin = self.headers.get("Origin")
            return origin is None or origin in self._own_origins() or origin in allowed_origins

        def _cors_headers(self) -> None:
            origin = self._cross_origin()
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")

        def _json(self, data: Any, status: int = HTTPStatus.OK) -> None:
            body = json.dumps(data, default=str).encode()
            self.send_response(status)
            self._cors_headers()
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
            if path.suffix == ".html":
                data = data.replace(b"{{TOKEN}}", token.encode())
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", TYPES.get(path.suffix, "application/octet-stream"))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", SECURITY_POLICY)
            self.end_headers()
            self.wfile.write(data)

        def do_OPTIONS(self) -> None:  # noqa: N802
            """The CORS preflight. It carries no token, so it only says what may be sent."""
            if not (self._is_host_ok() and self._cross_origin()):
                self.send_error(HTTPStatus.FORBIDDEN)
                return
            self.send_response(HTTPStatus.NO_CONTENT)
            self._cors_headers()
            self.send_header("Access-Control-Allow-Methods", "GET, POST")
            allowed_headers = f"{TOKEN_HEADER}, Content-Type, Last-Event-ID"
            self.send_header("Access-Control-Allow-Headers", allowed_headers)
            self.send_header("Access-Control-Max-Age", "600")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _events(self) -> None:
            """The SSE stream. Ends with a `bye` event when the server shuts down."""
            last_id_text = self.headers.get("Last-Event-ID") or ""
            last_id = int(last_id_text) if last_id_text.isdigit() else None
            subscription = hub.subscribe(last_id)
            self.send_response(HTTPStatus.OK)
            self._cors_headers()
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            quiet_seconds = 0.0
            try:
                self.wfile.write(b"retry: 1000\n\n")
                while not subscription.is_overflowed:
                    item = subscription.get(STREAM_WAIT_SECONDS)
                    if item is CLOSED:
                        self.wfile.write(b"event: bye\ndata: {}\n\n")
                        break
                    if item is None:
                        quiet_seconds += STREAM_WAIT_SECONDS
                        if quiet_seconds >= KEEPALIVE_SECONDS:
                            self.wfile.write(b": keepalive\n\n")
                            quiet_seconds = 0.0
                        else:
                            continue
                    else:
                        self.wfile.write(item.encode())
                        quiet_seconds = 0.0
                    self.wfile.flush()
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass  # the page went away
            finally:
                hub.unsubscribe(subscription)
                self.close_connection = True

        def do_GET(self) -> None:  # noqa: N802
            if not self._is_host_ok():
                self.send_error(HTTPStatus.FORBIDDEN)
                return
            route = urlparse(self.path).path
            if not route.startswith("/api/"):
                needs_project = projects is not None and projects.current is None
                home = OPEN_PROJECT_PAGE if needs_project else "index.html"
                self._static(home if route in ("/", "") else route.lstrip("/"))
                return
            if not (self._is_origin_ok() and self._is_authed()):
                self._json({"error": "forbidden"}, HTTPStatus.FORBIDDEN)
                return
            if route == "/api/events":
                self._events()
                return
            if route == "/api/projects":
                self._json(projects.view() if projects else {"can_switch": False})
                return
            if route == NEW_PROJECT_ROUTE:
                self._new_project("choices")
                return
            views = {"/api/state": "state", "/api/history": "history", "/api/setup": "setup"}
            if route not in views:
                self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
                return
            try:  # looked up only now: a stand-in has only some of them
                self._json(getattr(controller, views[route])())
            except Exception as exc:
                self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)

        def do_POST(self) -> None:  # noqa: N802
            if not (self._is_host_ok() and self._is_origin_ok() and self._is_authed()):
                self._json({"error": "forbidden"}, HTTPStatus.FORBIDDEN)
                return
            route = urlparse(self.path).path
            if route == "/api/shutdown":
                self._json({"ok": True})
                self.server.request_shutdown()  # type: ignore[attr-defined]
                return
            if route in ("/api/projects/open", "/api/projects/setup"):
                self._open_project(is_setup=route.endswith("/setup"))
                return
            if route == "/api/projects/browse":
                self._browse()
                return
            if route.startswith(NEW_PROJECT_ROUTE + "/"):
                self._new_project(route.removeprefix(NEW_PROJECT_ROUTE + "/"))
                return
            if isinstance(controller, NoProject) and route not in FIRST_RUN_POSTS:
                self._json({"error": "Open a project first."}, HTTPStatus.CONFLICT)
                return
            try:
                body = self._body()
                jobs = controller.setup_jobs
                actions = {
                    "/api/start": lambda: controller.start(),
                    "/api/stop": lambda: controller.stop(),
                    "/api/stop-now": lambda: controller.stop_now(),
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
                    "/api/try/start": lambda: controller.try_runner.start(),
                    "/api/try/stop": lambda: controller.try_runner.stop(),
                    "/api/tickets/add": lambda: controller.add_ticket(body),
                    "/api/tickets/retry": lambda: controller.retry(str(body["key"])),
                    "/api/tickets/approve": lambda: controller.approve(
                        str(body["key"]), str(body.get("verification", ""))
                    ),
                    "/api/tickets/send": lambda: controller.send(
                        str(body["key"]), str(body.get("verification", ""))
                    ),
                    "/api/tickets/reject": lambda: controller.reject(str(body["key"])),
                    "/api/tickets/check-again": lambda: controller.check_again(str(body["key"])),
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

        def _open_project(self, is_setup: bool) -> None:
            """Checks and remembers the folder (setting it up first, if asked), answers, and only
            then restarts onto it, so the page always hears whether it worked."""
            if projects is None:
                self._json({"error": "This window can't switch projects."}, HTTPStatus.NOT_FOUND)
                return
            try:
                body = self._body()
                path = str(body.get("path", ""))
                result = projects.set_up(path, body) if is_setup else projects.open(path)
            except NeedsSetup as needs:
                answer = {"error": str(needs), "needs_setup": True, "path": str(needs.folder)}
                self._json(answer, HTTPStatus.BAD_REQUEST)
                return
            except (ProjectError, ValueError) as error:
                self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
                return
            self.server.exit_code = RESTART_EXIT_CODE  # type: ignore[attr-defined]
            self._json({"ok": True, "result": result})
            self.server.request_shutdown()  # type: ignore[attr-defined]

        def _new_project(self, step: str) -> None:
            """Starting a new project (see new_project.py). Opening it afterwards goes through
            /api/projects/open like any other project, so the busy check stays in one place."""
            if projects is None:
                self._json({"error": "This window can't start projects."}, HTTPStatus.NOT_FOUND)
                return
            try:
                body = self._body() if step != "choices" else {}
                starts = projects.new_projects
                steps = {
                    "choices": starts.choices,
                    "browse": projects.browse_parent,
                    "refresh": starts.refresh,
                    "start": lambda: starts.begin(
                        str(body.get("parent", "")),
                        str(body.get("name", "")),
                        str(body.get("idea", "")),
                        str(body.get("ai", "")),
                        body.get("should_use_ai", True) is not False,
                    ),
                    "status": lambda: starts.view(str(body.get("id", ""))),
                    "act": lambda: starts.act(
                        str(body.get("id", "")), str(body.get("action", "")), body
                    ),
                }
                if step not in steps:
                    self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
                    return
                self._json({"ok": True, "result": steps[step]()})
            except (ProjectError, ValueError) as error:
                self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)

        def _browse(self) -> None:
            if projects is None:
                self._json({"error": "This window can't switch projects."}, HTTPStatus.NOT_FOUND)
                return
            try:
                self._json({"ok": True, "result": projects.browse()})
            except ProjectError as error:
                self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)

    server = EngineServer(("127.0.0.1", port), Handler)
    server.projects = projects
    server.token = token
    server.hub = hub
    server.controller = controller
    return server


def open_browser_quietly(url: str) -> None:
    """Opens the page without letting the browser print into this terminal. Chrome logs harmless
    errors (e.g. "zygote ... Broken pipe") when it hands the address to a window already open,
    because the browser it starts inherits our stdout and stderr."""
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


def _exit_when_stdin_closes(server: EngineServer) -> None:
    """The desktop shell holds our stdin open. When it closes, even because the shell was killed,
    the engine shuts down instead of running on without a window."""
    try:
        # os.read, not sys.stdin: a thread waiting inside sys.stdin holds its lock, and Python
        # aborts if it exits while that lock is held (after POST /api/shutdown).
        while os.read(sys.stdin.fileno(), 1024):
            pass
    except (OSError, ValueError):
        pass
    server.request_shutdown()


def serve_headless(
    controller: Controller | NoProject,
    port: int = 0,
    extra_origins: tuple[str, ...] = (),
    should_watch_stdin: bool = True,
    handshake_out: TextIO | None = None,
    projects: ProjectSwitcher | None = None,
) -> int:
    """The engine for the desktop app. Prints one handshake line on stdout, then serves until
    `POST /api/shutdown`, until stdin closes, or until another project is opened. Returns the exit
    code: RESTART_EXIT_CODE after opening another project, else 0."""
    server = make_server(controller, port, DESKTOP_ORIGINS + extra_origins, projects)
    handshake = {"port": server.server_address[1], "token": server.token}
    print(HANDSHAKE_PREFIX + json.dumps(handshake), file=handshake_out or sys.stdout, flush=True)
    if should_watch_stdin:
        threading.Thread(target=_exit_when_stdin_closes, args=(server,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.request_shutdown()
    finally:
        controller.close()
        if controller.thread:
            controller.thread.join(SHUTDOWN_WAIT_SECONDS)
        server.server_close()
    return server.exit_code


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
