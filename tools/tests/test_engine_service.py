"""The engine as a service for the desktop app: the event stream, the origin checks, shutdown and
the handshake. No network beyond 127.0.0.1.
Run: python -m unittest tools.tests.test_engine_service -v
"""

import http.client
import json
import os
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory.app_ui.server import (  # noqa: E402
    DESKTOP_ORIGINS,
    HANDSHAKE_PREFIX,
    make_server,
)
from tools.factory.app_ui.stream import CLOSED, EventHub  # noqa: E402

DESKTOP_ORIGIN = DESKTOP_ORIGINS[0]
OTHER_ORIGIN = "https://evil.example"
WAIT_SECONDS = 5
ENGINE_START_SECONDS = 60
ENGINE_EXIT_SECONDS = 20


class FakeSource:
    """Stands in for the controller: a state and a log that tests change by hand."""

    def __init__(self) -> None:
        self.log_count = 0
        self.is_running = False
        self.is_closed = False
        self.lines: list[str] = []

    def add_line(self, line: str) -> None:
        self.lines.append(line)
        self.log_count += 1

    def state(self) -> dict:
        return {"is_running": self.is_running, "log": list(self.lines)}

    def history(self) -> dict:
        return {}

    def setup(self) -> dict:
        return {}

    def close(self) -> None:
        """The real one stops the factory and cancels any install or sign-in."""
        self.is_closed = True


def drain(subscription) -> list:
    items = []
    while (item := subscription.get(0.01)) is not None:
        items.append(item)
    return items


class Hub(unittest.TestCase):
    def setUp(self):
        self.source = FakeSource()
        self.source.add_line("old line")
        self.hub = EventHub(self.source, watch_interval=3600)  # tests call poll() themselves

    def tearDown(self):
        self.hub.close()

    def test_a_new_subscriber_gets_the_state_with_its_log_first(self):
        first = drain(self.hub.subscribe())[0]
        self.assertEqual(first.kind, "state")
        self.assertEqual(first.data, {"is_running": False, "log": ["old line"]})

    def test_publishes_a_state_only_when_it_changes(self):
        subscription = self.hub.subscribe()
        drain(subscription)
        self.hub.poll()
        self.assertEqual(drain(subscription), [])
        self.source.is_running = True
        self.hub.poll()
        (message,) = drain(subscription)
        self.assertEqual((message.kind, message.data), ("state", {"is_running": True}))

    def test_each_new_log_line_is_one_event(self):
        subscription = self.hub.subscribe()
        drain(subscription)
        self.source.add_line("a")
        self.source.add_line("b")
        self.hub.poll()
        self.assertEqual([m.data["line"] for m in drain(subscription)], ["a", "b"])

    def test_a_reconnecting_subscriber_gets_the_lines_it_missed(self):
        first = self.hub.subscribe()
        drain(first)
        self.source.add_line("a")
        self.hub.poll()
        seen = drain(first)[-1].event_id
        self.source.add_line("b")
        self.hub.poll()
        again = drain(self.hub.subscribe(last_event_id=seen))
        self.assertEqual(again[0].kind, "state")
        self.assertEqual([m.data["line"] for m in again[1:]], ["b"])

    def test_close_ends_every_stream(self):
        subscription = self.hub.subscribe()
        drain(subscription)
        self.hub.close()
        self.assertIs(subscription.get(0.1), CLOSED)
        self.assertIs(self.hub.subscribe().get(0.1), CLOSED)

    def test_sse_frames_are_one_json_line(self):
        message = self.hub.publish("event", {"line": "two\nlines"})
        frame = message.encode().decode()
        self.assertTrue(frame.endswith("\n\n"))
        data_line = next(line for line in frame.splitlines() if line.startswith("data: "))
        self.assertEqual(json.loads(data_line[len("data: ") :]), {"line": "two\nlines"})


class Server(unittest.TestCase):
    def setUp(self):
        self.source = FakeSource()
        self.server = make_server(self.source, allowed_origins=DESKTOP_ORIGINS)
        self.server.hub.watch_interval = 0.05
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.request_shutdown()
        self.thread.join(WAIT_SECONDS)
        self.server.server_close()

    def connect(self):
        return http.client.HTTPConnection("127.0.0.1", self.port, timeout=WAIT_SECONDS)

    def request(self, method, path, headers=None):
        connection = self.connect()
        connection.request(
            method, path, headers={"Host": f"127.0.0.1:{self.port}", **(headers or {})}
        )
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read().decode()

    def authed(self, origin=None):
        headers = {"X-DF-Token": self.server.token}
        return {**headers, "Origin": origin} if origin else headers

    def test_preflight_is_answered_only_for_the_desktop_origins(self):
        status, headers, _ = self.request("OPTIONS", "/api/state", {"Origin": DESKTOP_ORIGIN})
        self.assertEqual(status, 204)
        self.assertEqual(headers["Access-Control-Allow-Origin"], DESKTOP_ORIGIN)
        self.assertIn("X-DF-Token", headers["Access-Control-Allow-Headers"])
        self.assertEqual(self.request("OPTIONS", "/api/state", {"Origin": OTHER_ORIGIN})[0], 403)
        self.assertEqual(self.request("OPTIONS", "/api/state")[0], 403)

    def test_another_origin_is_refused_even_with_the_token(self):
        self.assertEqual(self.request("GET", "/api/state", self.authed(OTHER_ORIGIN))[0], 403)
        self.assertEqual(self.request("POST", "/api/stop", self.authed(OTHER_ORIGIN))[0], 403)

    def test_the_desktop_origin_and_our_own_page_are_accepted(self):
        status, headers, _ = self.request("GET", "/api/state", self.authed(DESKTOP_ORIGIN))
        self.assertEqual(status, 200)
        self.assertEqual(headers["Access-Control-Allow-Origin"], DESKTOP_ORIGIN)
        own_page = f"http://127.0.0.1:{self.port}"
        status, headers, _ = self.request("GET", "/api/state", self.authed(own_page))
        self.assertEqual(status, 200)
        self.assertNotIn("Access-Control-Allow-Origin", headers)

    def test_the_event_stream_needs_the_token(self):
        self.assertEqual(self.request("GET", "/api/events", {"Origin": DESKTOP_ORIGIN})[0], 403)

    def test_the_event_stream_sends_state_then_lines_then_bye_on_shutdown(self):
        connection = self.connect()
        connection.request("GET", "/api/events", headers=self.authed(DESKTOP_ORIGIN))
        response = connection.getresponse()
        self.assertEqual(response.getheader("Content-Type"), "text/event-stream")
        self.source.add_line("claimed DEMO-1")
        kinds = []
        deadline = time.monotonic() + WAIT_SECONDS
        while "event" not in kinds and time.monotonic() < deadline:
            line = response.readline().decode()
            if line.startswith("event: "):
                kinds.append(line.split(": ", 1)[1].strip())
        status, _, _ = self.request("POST", "/api/shutdown", self.authed())
        self.assertEqual(status, 200)
        rest = response.read().decode()  # returns because the server ends the stream
        self.assertEqual(kinds[:2], ["state", "event"])
        self.assertIn("event: bye", rest)
        self.assertTrue(self.source.is_closed)


class Handshake(unittest.TestCase):
    def start_engine(self) -> subprocess.Popen:
        environment = {**os.environ, "PYTHONPATH": str(ROOT)}
        return subprocess.Popen(
            [sys.executable, "-m", "tools.factory", "serve", "--demo"],
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=environment,
            text=True,
        )

    def test_prints_a_handshake_and_exits_when_stdin_closes(self):
        engine = self.start_engine()
        try:
            line = engine.stdout.readline()
            self.assertTrue(line.startswith(HANDSHAKE_PREFIX), line)
            handshake = json.loads(line[len(HANDSHAKE_PREFIX) :])
            self.assertEqual(set(handshake), {"port", "token"})
            engine.stdin.close()  # what happens when the desktop shell dies
            self.assertIsNotNone(engine.wait(ENGINE_EXIT_SECONDS))
        finally:
            if engine.poll() is None:
                engine.kill()
            engine.stdout.close()

    def test_exits_cleanly_when_asked_to_shut_down(self):
        engine = self.start_engine()
        try:
            handshake = json.loads(engine.stdout.readline()[len(HANDSHAKE_PREFIX) :])
            connection = http.client.HTTPConnection("127.0.0.1", handshake["port"], timeout=10)
            connection.request("POST", "/api/shutdown", b"{}", {"X-DF-Token": handshake["token"]})
            self.assertEqual(connection.getresponse().status, 200)
            connection.close()
            self.assertEqual(engine.wait(ENGINE_EXIT_SECONDS), 0)
        finally:
            if engine.poll() is None:
                engine.kill()
            engine.stdin.close()
            engine.stdout.close()


if __name__ == "__main__":
    unittest.main()
