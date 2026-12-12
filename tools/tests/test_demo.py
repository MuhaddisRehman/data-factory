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
        with contextlib.redirect_stdout(io.StringIO()):
            cls.project = run_demo(cls.parent / "demo")
        lines = (cls.project / ".factory" / "runs.jsonl").read_text().splitlines()
        cls.runs = {row["ticket"]: row for row in map(json.loads, lines)}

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
        self.assertEqual(statuses, dict.fromkeys(["DEMO-1", "DEMO-2", "DEMO-3", "DEMO-4"], "review"))

    def test_gate_catches_the_buggy_first_try_and_the_retry_passes(self):
        row = self.runs["DEMO-3"]
        self.assertEqual((row["attempts"], row["gate_failures"], row["outcome"]), (2, 1, "built"))

    def test_tests_are_written_by_the_other_lane(self):
        self.assertNotEqual(self.runs["DEMO-1"]["lane"], self.runs["DEMO-2"]["lane"])
        self.assertNotEqual(self.runs["DEMO-3"]["lane"], self.runs["DEMO-4"]["lane"])

    def test_usage_is_parsed_from_both_output_formats(self):
        self.assertEqual(self.runs["DEMO-1"]["cost_source"], "reported")  # claude-style output
        self.assertIsNone(self.runs["DEMO-3"]["cost_usd"])                # codex-style: no cost
        self.assertTrue(all(row["output_tokens"] > 0 for row in self.runs.values()))

    def test_this_repository_is_left_untouched(self):
        self.assertEqual(self.root_state(), self.root_before)


if __name__ == "__main__":
    unittest.main()
