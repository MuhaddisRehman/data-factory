"""A new person with one AI, all the way: Handoff starts a project with it, the same AI drafts the
first change, builds it and writes its tests, and approving adds both to the project on this
computer. A fake AI plays the subscription; no network.
Run: python -m unittest tools.tests.test_one_ai -v
"""

import subprocess
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory.app_ui import drafting  # noqa: E402
from tools.factory.app_ui.controller import Controller  # noqa: E402
from tools.factory.config import load_config  # noqa: E402
from tools.factory.engine import Dispatcher  # noqa: E402
from tools.factory.new_project import DONE  # noqa: E402
from tools.tests.support.new_projects import PYTHON, WithFakeAI  # noqa: E402

# The same AI after the project exists: it drafts a ticket, builds it, then writes its tests.
WORKING_AI = """\
import json, pathlib
task = pathlib.Path(".factory/task.md").read_text(encoding="utf-8")
if task.startswith("# Write a"):
    ticket = {"summary": "Add double()", "difficulty": "medium", "files": ["answer.py"],
              "acceptance": ["double() returns 84"], "test_files": ["tests/test_double.py"]}
    pathlib.Path(".factory/ticket.json").write_text(json.dumps(ticket))
elif "Kind: tests" in task:
    pathlib.Path("tests").mkdir(exist_ok=True)
    test = "import answer\\nassert answer.double() == 84\\n"
    pathlib.Path("tests/test_double.py").write_text(test)
else:
    pathlib.Path("answer.py").write_text("VALUE = 42\\n\\ndef double():\\n    return VALUE * 2\\n")
"""


def wait_for(condition, seconds=30.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return False


class DraftingKnowsNoStack(unittest.TestCase):
    def test_no_template_or_example_assumes_a_language(self):
        for template in drafting.TEMPLATES:
            prompt = drafting.draft_prompt(template, "make the score show", [])
            with self.subTest(template=template["name"]):
                for word in ("pandas", "DataFrame", "app/profiling", "count_missing", "tests/"):
                    self.assertNotIn(word, prompt)
                self.assertIn("AGENTS.md", prompt)


class OneAIAllTheWay(WithFakeAI):
    def test_start_draft_build_test_and_approve_with_one_ai(self):
        starts = self.starts()
        start = starts.begin(str(self.scratch), "game", "a number that should be 42", "fake")
        done = starts.act(start["id"], "approve", start["form"])
        self.assertEqual(done["state"], DONE)
        folder = Path(done["folder"])

        script = self.scratch / "working_ai.py"
        script.write_text(WORKING_AI, encoding="utf-8")
        config = load_config(folder)
        enabled = [name for name, lane in config["lanes"].items() if lane.get("enabled")]
        self.assertEqual(enabled, ["fake"])
        config["lanes"]["fake"] |= {
            "command": [PYTHON, str(script), "{prompt}"],
            "takes": ["easy", "medium", "hard"],
        }
        controller = Controller(config)
        controller.tools["fake"] = {"problem": "", "problem_detail": ""}  # a real one is checked

        draft_id = controller.draft_ticket("Feature", "fake", "add a double of the number")
        self.assertTrue(wait_for(lambda: controller.drafts[draft_id]["state"] != "working"))
        draft = controller.draft_status(draft_id)
        self.assertEqual(draft["state"], "done", draft)
        keys = controller.add_ticket(draft["ticket"])
        self.assertEqual(len(keys), 2)  # the change and its tests

        dispatcher = Dispatcher(config, controller.queue, log=lambda line: None, claim_jitter=0)
        self.assertEqual(dispatcher.step("fake"), "built")
        dispatcher = Dispatcher(config, controller.queue, log=lambda line: None, claim_jitter=0)
        self.assertEqual(dispatcher.step("fake"), "review")  # no other AI: the same one tests it

        rows = {row["key"]: row for row in controller.board()}
        impl_key, tests_key = keys
        self.assertEqual(rows[impl_key]["approved_with"], tests_key)  # approved with its tests
        self.assertTrue(rows[tests_key]["can_merge"])
        self.assertFalse(rows[tests_key]["can_send"])  # nowhere to send it: it stays here
        checked = next(t for t in controller.queue.tickets() if t.key == tests_key).ready_commit
        verification = rows[tests_key]["verification"]["id"]
        self.assertEqual(controller.approve(tests_key, verification), checked)
        self.assertIn("double", (folder / "answer.py").read_text())
        self.assertTrue((folder / "tests" / "test_double.py").is_file())
        self.assertEqual({t.status for t in controller.queue.tickets()}, {"done"})
        status = subprocess.run(
            ["git", "status", "--porcelain"], cwd=folder, capture_output=True, text=True
        )
        self.assertEqual(status.stdout, "")  # Handoff's own files never show as changes


if __name__ == "__main__":
    unittest.main()
