"""The app: draft parsing and validation, the server's token and Host checks, and the controller
driving real worktrees and gates with the demo's simulated lanes. No network.
Run: python -m unittest tools.tests.test_app -v
"""

import http.client
import json
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory.app_ui.controller import Controller, reply_text  # noqa: E402
from tools.factory.app_ui.drafting import (  # noqa: E402
    draft_to_form,
    find_json,
    new_tickets,
    next_key,
    template_named,
)
from tools.factory.app_ui.server import make_server  # noqa: E402
from tools.factory.demo import demo_config, make_workspace  # noqa: E402

FEATURE = template_named("Feature")
RUN_TIMEOUT_SECONDS = 90


class Drafting(unittest.TestCase):
    def test_finds_the_last_fenced_json(self):
        text = 'first ```json\n{"summary": "old"}\n``` then ```json\n{"summary": "new"}\n```'
        self.assertEqual(find_json(text), {"summary": "new"})

    def test_finds_bare_json_with_a_summary(self):
        self.assertEqual(
            find_json('Here: {"summary": "x", "files": []} done'), {"summary": "x", "files": []}
        )
        self.assertIsNone(find_json("no ticket here"))

    def test_draft_is_validated_not_trusted(self):
        form = draft_to_form(
            {
                "summary": "s" * 500,
                "difficulty": "impossible",
                "kind": "tests",
                "files": ["app/a.py", "../../etc/passwd", "/abs.py"],
                "acceptance": "one\n- two",
                "test_files": 7,
            },
            FEATURE,
        )
        self.assertEqual(len(form["summary"]), 120)
        self.assertEqual(form["difficulty"], "medium")  # falls back to the template's
        self.assertEqual(form["kind"], "impl")  # the template decides the kind
        self.assertEqual(form["files"], ["app/a.py"])
        self.assertEqual(form["acceptance"], ["one", "two"])
        self.assertEqual(form["test_files"], [])

    def test_next_key_follows_the_common_prefix(self):
        self.assertEqual(next_key(["DEMO-1", "DEMO-4", "X-9"]), "DEMO-5")
        self.assertEqual(next_key([]), "DF-1")

    def test_new_ticket_brings_a_tests_ticket_that_covers_it(self):
        impl, tests = new_tickets(
            {
                "summary": "Count",
                "kind": "impl",
                "difficulty": "medium",
                "files": ["app/u.py"],
                "acceptance": ["empty gives {}"],
                "with_tests": True,
                "test_files": ["tests/test_u.py"],
            },
            ["DEMO-4"],
        )
        self.assertEqual(
            (impl["key"], tests["key"], tests["covers"]), ("DEMO-5", "DEMO-6", "DEMO-5")
        )
        self.assertEqual((tests["kind"], tests["files"]), ("tests", ["tests/test_u.py"]))

    def test_new_ticket_needs_a_summary_and_files(self):
        with self.assertRaises(ValueError):
            new_tickets({"summary": " ", "files": ["app/u.py"]}, [])
        with self.assertRaises(ValueError):
            new_tickets({"summary": "x", "files": []}, [])
        with self.assertRaises(ValueError):
            new_tickets({"summary": "x", "files": ["app/u.py"], "with_tests": True}, [])

    def test_reply_text_reads_claude_and_codex_output(self):
        claude = json.dumps({"type": "result", "result": "the ticket"})
        codex = json.dumps(
            {"type": "item.completed", "item": {"type": "agent_message", "text": "hi"}}
        )
        self.assertEqual(reply_text(claude), "the ticket")
        self.assertEqual(reply_text(codex), "hi")
        self.assertEqual(reply_text("plain words"), "plain words")

    def test_reply_text_reads_agy_output(self):
        agy = json.dumps({"conversation_id": "c", "status": "SUCCESS", "response": "drafted"})
        self.assertEqual(reply_text(agy), "drafted")


class Workspace(unittest.TestCase):
    """A demo project whose first four tickets are already done, so the app starts at DEMO-5."""

    @classmethod
    def setUpClass(cls):
        cls.parent = Path(tempfile.mkdtemp())
        cls.project = make_workspace(cls.parent)
        queue_path = cls.project / "tickets.yaml"
        data = yaml.safe_load(queue_path.read_text())
        for ticket in data["tickets"]:
            ticket["status"] = "done"
        queue_path.write_text(yaml.safe_dump(data, sort_keys=False))
        cls.controller = Controller(demo_config(cls.project))

    @classmethod
    def tearDownClass(cls):
        cls.controller.stop()
        shutil.rmtree(cls.parent, ignore_errors=True)


class Server(Workspace):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.server = make_server(cls.controller)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        status, page = cls.request("GET", "/")
        cls.token = re.search(r'name="df-token" content="([^"]+)"', page).group(1)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        super().tearDownClass()

    @classmethod
    def request(cls, method, path, headers=None, body=None):
        connection = http.client.HTTPConnection("127.0.0.1", cls.port, timeout=10)
        connection.request(
            method, path, body=body, headers={"Host": f"127.0.0.1:{cls.port}", **(headers or {})}
        )
        response = connection.getresponse()
        return response.status, response.read().decode()

    def test_page_carries_a_token_and_the_api_needs_it(self):
        self.assertEqual(self.request("GET", "/api/state")[0], 403)
        self.assertEqual(self.request("GET", "/api/state", {"X-DF-Token": "wrong"})[0], 403)
        status, body = self.request("GET", "/api/state", {"X-DF-Token": self.token})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["project"], "project")

    def test_post_without_token_cannot_start_the_factory(self):
        self.assertEqual(self.request("POST", "/api/start", body="{}")[0], 403)
        self.assertFalse(self.controller.is_running)

    def test_foreign_host_is_refused(self):  # DNS rebinding: evil.example resolving to 127.0.0.1
        status, _ = self.request(
            "GET", "/api/state", {"Host": "evil.example", "X-DF-Token": self.token}
        )
        self.assertEqual(status, 403)
        self.assertEqual(self.request("GET", "/", {"Host": "evil.example"})[0], 403)

    def test_files_outside_the_web_folder_are_not_served(self):
        self.assertEqual(self.request("GET", "/../controller.py")[0], 404)
        self.assertEqual(self.request("GET", "/%2e%2e/controller.py")[0], 404)


class DraftCreateRun(Workspace):
    def test_draft_create_and_run_with_a_handoff(self):
        controller = self.controller
        draft_id = controller.draft_ticket(
            "Feature", "sim-claude", "count the distinct values in each column"
        )
        deadline = time.monotonic() + RUN_TIMEOUT_SECONDS
        while (
            controller.draft_status(draft_id)["state"] == "working" and time.monotonic() < deadline
        ):
            time.sleep(0.2)
        draft = controller.draft_status(draft_id)
        self.assertEqual(draft["state"], "done", draft.get("message"))
        self.assertEqual(draft["ticket"]["files"], ["app/uniques.py"])
        self.assertFalse(
            any(path.name.startswith("draft-") for path in (self.parent / "worktrees").glob("*"))
        )

        self.assertEqual(controller.add_ticket(draft["ticket"]), ["DEMO-5", "DEMO-6"])
        controller.start()
        self.assertTrue(controller.is_running)
        while time.monotonic() < deadline:
            statuses = {row["key"]: row["status"] for row in controller.board()}
            if statuses["DEMO-5"] == statuses["DEMO-6"] == "review":
                break
            time.sleep(0.3)
        controller.stop()
        # The board shows review before the run is written to history (the worktree is removed first,
        # which is slow on Windows), so wait for the run to end before reading the history.
        controller.thread.join(max(0.0, deadline - time.monotonic()))
        self.assertFalse(controller.is_running)
        self.assertEqual((statuses["DEMO-5"], statuses["DEMO-6"]), ("review", "review"))
        log = "\n".join(controller.log_lines)
        self.assertIn("hit its usage limit", log)
        self.assertIn("continues the unfinished work", log)
        history = controller.history()
        self.assertEqual(
            [run["outcome"] for run in reversed(history["runs"])], ["quota", "built", "review"]
        )
        self.assertTrue(
            any(row["lane"] == "sim-claude" and row["passes"] for row in history["scorecard"])
        )

    def test_unknown_lane_is_refused(self):
        with self.assertRaises(ValueError):
            self.controller.set_lane_enabled("nobody", True)


if __name__ == "__main__":
    unittest.main()
