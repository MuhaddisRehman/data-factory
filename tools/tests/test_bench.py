"""The experiment pipeline with simulated agents: workspace, conditions, judge, results file.
Run: python -m unittest tools.tests.test_bench -v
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

from tools.factory.bench import goal_prompt, load_tickets, run_condition  # noqa: E402


class Bench(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = Path(tempfile.mkdtemp())
        with contextlib.redirect_stdout(io.StringIO()):
            cls.single = run_condition("A", is_dry_run=True, results_dir=cls.results)
            cls.factory = run_condition("C", is_dry_run=True, results_dir=cls.results)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.results, ignore_errors=True)
        for summary in (cls.single, cls.factory):
            shutil.rmtree(Path(summary["workspace"]).parent, ignore_errors=True)

    def test_factory_retry_reaches_full_marks(self):
        self.assertEqual((self.factory["hidden_passed"], self.factory["hidden_total"]), (9, 9))
        self.assertEqual(self.factory["gate_failures"], 1)

    def test_single_session_keeps_its_first_bug(self):
        self.assertLess(self.single["hidden_passed"], self.single["hidden_total"])

    def test_agents_never_see_the_judge_or_the_answers(self):
        for summary in (self.single, self.factory):
            files = {path.name for path in Path(summary["workspace"]).rglob("*")}
            self.assertNotIn("solutions", files)
            self.assertNotIn("bench", files)

    def test_tokens_are_kept_per_vendor(self):
        self.assertGreater(self.factory["claude_output_tokens"], 0)
        self.assertGreater(self.factory["codex_output_tokens"], 0)
        self.assertEqual(self.factory["runs_without_cost"], 0)  # codex cost estimated from prices
        runs = (self.results / "runs" / f"{self.factory['run_id']}.jsonl").read_text().splitlines()
        sources = {json.loads(row)["lane"]: json.loads(row)["cost_source"] for row in runs}
        self.assertEqual(sources, {"claude": "reported", "codex": "estimated"})

    def test_dry_runs_go_to_their_own_file(self):
        rows = (self.results / "results-dry.jsonl").read_text().splitlines()
        self.assertEqual([json.loads(row)["condition"] for row in rows], ["A", "C"])
        self.assertFalse((self.results / "results.jsonl").exists())

    def test_goal_prompt_holds_every_ticket(self):
        prompt = goal_prompt(load_tickets())
        for ticket in load_tickets():
            self.assertIn(ticket["key"], prompt)
            for item in ticket.get("acceptance", []):
                self.assertIn(item, prompt)


if __name__ == "__main__":
    unittest.main()
