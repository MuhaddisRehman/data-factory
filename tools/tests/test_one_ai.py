"""End to end with only one AI, as a brand-new person has: it writes the project, drafts the first
change, builds it and writes its tests; Handoff checks each step; the person approves it on this
computer and tries it. A fake AI plays the subscription: no network, no tokens.
Run: python -m unittest tools.tests.test_one_ai -v
"""

import subprocess
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory.app_ui.controller import Controller  # noqa: E402
from tools.factory.config import load_config  # noqa: E402
from tools.factory.engine import Dispatcher  # noqa: E402
from tools.factory.new_project import DONE  # noqa: E402
from tools.tests.support.new_project import PYTHON, WithFakeAI  # noqa: E402

WAIT_SECONDS = 60

# The same AI for every later job. A draft request gets a ticket; a ticket gets its files written.
TICKET_AI = '''
import json, pathlib, re
task = pathlib.Path(".factory/task.md").read_text(encoding="utf-8")
if task.startswith("# Write a"):
    pathlib.Path(".factory/ticket.json").write_text(json.dumps({
        "summary": "Say hello", "difficulty": "medium", "files": ["docs/hello.txt"],
        "acceptance": ["docs/hello.txt says hello"], "test_files": ["tests/hello_test.txt"]}))
else:
    for name in re.findall(r"^- (\\S+/\\S+)$", task, re.M):
        path = pathlib.Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("hello\\n")
print("done")
'''


class OneAI(WithFakeAI):
    def wait(self, check, what):
        deadline = time.monotonic() + WAIT_SECONDS
        while time.monotonic() < deadline:
            if value := check():
                return value
            time.sleep(0.05)
        self.fail(f"{what} never happened")

    def test_from_an_idea_to_an_approved_change_with_one_ai(self):
        # 1. The AI writes the project; the person approves its commands and keeps the AI on.
        starts = self.starts()
        start = starts.begin(str(self.scratch), "game", "A number that should be 42", "fake")
        done = starts.act(start["id"], "approve", start["form"])
        self.assertEqual(done["state"], DONE)
        folder = Path(done["folder"])

        # 2. Opening it: the one AI is on and approving stays on this computer.
        config = load_config(folder)
        self.assertTrue(config["lanes"]["fake"]["enabled"])
        script = self.scratch / "ticket_ai.py"
        script.write_text(TICKET_AI, encoding="utf-8")
        config["lanes"]["fake"] = {"enabled": True, "takes": ["easy", "medium", "hard"],
                                   "command": [PYTHON, str(script), "{prompt}"]}
        controller = Controller(config)
        self.addCleanup(controller.close)
        self.assertTrue(controller.state()["try"]["can_try"])

        # 3. The same AI drafts the first change; the person creates it with its tests ticket.
        draft_id = controller.draft_ticket("Feature", "fake", "Say hello")
        draft = self.wait(lambda: controller.draft_status(draft_id)["state"] != "working"
                          and controller.draft_status(draft_id), "the draft")
        self.assertEqual(draft["state"], "done", draft)
        keys = controller.add_ticket(draft["ticket"])
        self.assertEqual(len(keys), 2)  # the change and the tests that check it

        # 4. The same AI builds it, then writes its tests; Handoff's checks pass both.
        dispatcher = Dispatcher(controller.config, controller.queue, log=lambda *_: None,
                                claim_jitter=0)
        self.assertEqual(dispatcher.step("fake"), "built")
        self.assertEqual(dispatcher.step("fake"), "review")
        rows = {row["key"]: row for row in controller.board()}
        impl, tests = keys
        self.assertEqual(rows[impl]["approved_with"], tests)  # approved together with its tests
        self.assertTrue(rows[tests]["can_merge"])
        self.assertFalse(rows[tests]["can_send"])  # nowhere to send it: it stays on this computer

        # 5. Approving adds exactly the checked commit to the project, nothing is sent anywhere.
        checked = next(t for t in controller.queue.tickets() if t.key == tests).ready_commit
        verification = rows[tests]["verification"]["id"]
        self.assertEqual(controller.approve(tests, verification), checked)
        main = subprocess.run(["git", "rev-parse", "main"], cwd=folder, capture_output=True,
                              text=True, check=True).stdout.strip()
        self.assertEqual(main, checked)
        self.assertEqual((folder / "docs" / "hello.txt").read_text(), "hello\n")
        self.assertTrue((folder / "tests" / "hello_test.txt").is_file())
        self.assertEqual({t.status for t in controller.queue.tickets()}, {"done"})

        # 6. Try it runs the approved command on the approved version.
        controller.trial.start()
        trial = self.wait(lambda: not controller.trial.view()["is_active"]
                          and controller.trial.view(), "the try")
        self.assertEqual(trial["exit_code"], 0, trial)
        self.assertIn("42", trial["output"])


if __name__ == "__main__":
    unittest.main()
