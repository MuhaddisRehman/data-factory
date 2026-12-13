"""`data-factory demo` end to end: real git, real gates, simulated lanes. Takes a few seconds.
Run: python -m unittest tools.tests.test_demo -v
"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory.demo import run_demo  # noqa: E402
from tools.factory.queues import YamlQueue  # noqa: E402


class Demo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parent = Path(tempfile.mkdtemp())
        cls.root_before = cls.root_state()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            cls.project = run_demo(cls.parent / "demo")
        cls.output = output.getvalue()
        lines = (cls.project / ".factory" / "runs.jsonl").read_text().splitlines()
        cls.runs = {row["ticket"]: row for row in map(json.loads, lines)}  # last run per ticket
        cls.all_runs = {}
        for row in map(json.loads, lines):
            cls.all_runs.setdefault(row["ticket"], []).append(row)

    @staticmethod
    def root_state():
        """What the demo must never change in this repository: its queue and its run log."""
        paths = [ROOT / "tickets.yaml", ROOT / ".factory" / "runs.jsonl"]
        return {str(path): path.read_bytes() if path.exists() else None for path in paths}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.parent, ignore_errors=True)

    def test_every_ticket_reaches_review(self):
        statuses = {t.key: t.status for t in YamlQueue(self.project / "tickets.yaml").tickets()}
        keys = ["DEMO-1", "DEMO-2", "DEMO-3", "DEMO-4", "DEMO-5", "DEMO-6"]
        self.assertEqual(statuses, dict.fromkeys(keys, "review"))

    def test_gate_catches_the_buggy_first_try_and_the_retry_passes(self):
        row = self.runs["DEMO-3"]
        self.assertEqual((row["attempts"], row["gate_failures"], row["outcome"]), (2, 1, "built"))

    def test_tests_are_written_by_the_other_lane(self):
        self.assertNotEqual(self.runs["DEMO-1"]["lane"], self.runs["DEMO-2"]["lane"])
        self.assertNotEqual(self.runs["DEMO-3"]["lane"], self.runs["DEMO-4"]["lane"])
        self.assertNotEqual(self.runs["DEMO-5"]["lane"], self.runs["DEMO-6"]["lane"])

    def test_learned_routing_gives_the_unassigned_ticket_to_the_cheaper_lane(self):
        # part 1 logged sim-codex as cheaper per finished impl ticket (simulated prices)
        self.assertEqual(self.all_runs["DEMO-5"][0]["lane"], "sim-codex")
        self.assertIn("routed DEMO-5", self.output)

    def test_lane_that_hits_its_limit_hands_its_unfinished_file_to_the_other(self):
        first, last = self.all_runs["DEMO-5"]
        self.assertEqual((first["lane"], first["outcome"]), ("sim-codex", "quota"))
        self.assertEqual((last["lane"], last["outcome"], last["resumed_from"]), ("sim-claude", "built", "sim-codex"))
        self.assertIn("[sim-codex] hit its usage limit", self.output)
        self.assertIn("DEMO-5 continues the unfinished work of sim-codex", self.output)
        self.assertEqual(self.runs["DEMO-6"]["lane"], "sim-codex")  # back from its rest, it writes the tests

    def test_usage_is_parsed_from_both_output_formats(self):
        self.assertEqual(self.runs["DEMO-1"]["cost_source"], "reported")   # claude-style output
        self.assertEqual(self.runs["DEMO-3"]["cost_source"], "estimated")  # codex-style: from prices
        self.assertTrue(all(row["output_tokens"] > 0 for row in self.runs.values()))

    def test_this_repository_is_left_untouched(self):
        self.assertEqual(self.root_state(), self.root_before)


if __name__ == "__main__":
    unittest.main()
