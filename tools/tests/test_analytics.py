"""The analysis behind the dashboard, on small hand-made data.
Run: python -m unittest tools.tests.test_analytics -v
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from analytics.stats import (  # noqa: E402
    condition_summary,
    lane_summary,
    load_results,
    load_ticket_runs,
    posterior_pass_rate,
    recommendation,
    vendor_of,
)


def run(lane, outcome, cost, output_tokens=100, gate_failures=0):
    return {"lane": lane, "ticket": "T", "outcome": outcome, "cost_usd": cost,
            "output_tokens": output_tokens, "input_tokens": 10, "gate_failures": gate_failures}


class PassRate(unittest.TestCase):
    def test_no_evidence_means_even_odds(self):
        self.assertEqual(posterior_pass_rate(0, 0), 0.5)

    def test_one_pass_is_not_treated_as_certain(self):
        self.assertAlmostEqual(posterior_pass_rate(1, 1), 2 / 3)

    def test_many_passes_approach_the_raw_rate(self):
        self.assertAlmostEqual(posterior_pass_rate(98, 100), 99 / 102)


class Lanes(unittest.TestCase):
    def test_vendor_comes_from_the_lane_name(self):
        self.assertEqual([vendor_of(n) for n in ("claude", "claude-2", "codex")], ["claude", "claude", "codex"])

    def test_cheaper_lane_per_success_ranks_first(self):
        runs = pd.DataFrame([run("claude", "review", 0.50), run("claude-2", "review", 0.50),
                             run("codex", "review", 0.02), run("codex", "needs_human", 0.02)])
        lanes = lane_summary(runs)
        self.assertEqual(list(lanes["vendor"]), ["codex", "claude"])
        codex = lanes.iloc[0]
        self.assertEqual((codex["runs"], codex["passes"]), (2, 1))
        self.assertAlmostEqual(codex["cost_per_success_usd"], 0.02 / 0.5)

    def test_usage_limit_runs_do_not_count_against_a_lane(self):
        runs = pd.DataFrame([run("claude", "review", 0.5), run("claude", "quota", None)])
        self.assertEqual(lane_summary(runs).iloc[0]["runs"], 1)

    def test_lane_without_cost_ranks_last_and_is_not_recommended(self):
        runs = pd.DataFrame([run("codex", "review", None), run("claude", "review", 0.4)])
        lanes = lane_summary(runs)
        self.assertEqual(list(lanes["vendor"]), ["claude", "codex"])
        self.assertIn("claude", recommendation(lanes))

    def test_recommendation_says_when_there_is_nothing_to_go_on(self):
        self.assertIn("No lane", recommendation(pd.DataFrame()))


class Conditions(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        (self.folder / "runs").mkdir()

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def write(self, name, rows):
        (self.folder / name).write_text("".join(json.dumps(r) + "\n" for r in rows))

    def result(self, condition, passed, cost, claude_out=0, codex_out=0):
        return {"condition": condition, "hidden_passed": passed, "hidden_total": 4, "cost_usd": cost,
                "seconds": 60, "gate_failures": 1, "attempts": 5,
                "claude_output_tokens": claude_out, "codex_output_tokens": codex_out}

    def test_scores_and_costs_are_averaged_per_condition(self):
        self.write("results.jsonl", [self.result("A", 2, 1.0), self.result("A", 4, 3.0), self.result("C", 4, 0.5)])
        summary = condition_summary(load_results(self.folder)).set_index("condition")
        self.assertEqual(summary.loc["A", "runs"], 2)
        self.assertAlmostEqual(summary.loc["A", "hidden_score"], 0.75)
        self.assertAlmostEqual(summary.loc["A", "cost_usd"], 2.0)

    def test_tokens_stay_separate_per_vendor(self):
        self.write("results.jsonl", [self.result("C", 4, 0.5, claude_out=300, codex_out=700)])
        row = condition_summary(load_results(self.folder)).iloc[0]
        self.assertEqual((row["claude_tokens"], row["codex_tokens"]), (300, 700))

    def test_dry_runs_are_left_out_unless_asked_for(self):
        self.write("results.jsonl", [self.result("A", 4, 1.0)])
        self.write("results-dry.jsonl", [self.result("B", 4, 1.0)])
        self.assertEqual(list(load_results(self.folder)["condition"]), ["A"])
        self.assertEqual(sorted(load_results(self.folder, include_dry_runs=True)["condition"]), ["A", "B"])

    def test_ticket_runs_are_tagged_with_their_condition(self):
        self.write("runs/20261212-101500-C.jsonl", [run("codex", "review", 0.02)])
        self.write("runs/20261212-101500-B-dry.jsonl", [run("claude", "review", 0.5)])
        runs = load_ticket_runs(self.folder)
        self.assertEqual((list(runs["condition"]), list(runs["lane"])), (["C"], ["codex"]))

    def test_no_results_gives_an_empty_frame(self):
        self.assertTrue(load_results(self.folder).empty)


if __name__ == "__main__":
    unittest.main()
