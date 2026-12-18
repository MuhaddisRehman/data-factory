"""Learned routing: the counting, the Thompson choice, and the dispatcher using it.
Run: python -m unittest tools.tests.test_routing -v
"""

import json
import random
import shutil
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory.engine import Dispatcher  # noqa: E402
from tools.factory.model import Ticket  # noqa: E402
from tools.factory.routing import (  # noqa: E402
    LaneRecord,
    choose_lane,
    describe,
    expected_cost_per_success,
    lane_costs,
    lane_records,
)

DRAWS = 2000


def run_row(lane, outcome, cost=None, kind="impl", difficulty="medium"):
    return {
        "lane": lane,
        "outcome": outcome,
        "cost_usd": cost,
        "kind": kind,
        "difficulty": difficulty,
    }


def share_won(candidates, records, lane, seed=7):
    rng = random.Random(seed)
    wins = Counter(choose_lane(candidates, records, rng).lane for _ in range(DRAWS))
    return wins[lane] / DRAWS


class LaneRecordsCount(unittest.TestCase):
    def test_counts_passes_failures_and_costs_per_lane(self):
        rows = [
            run_row("claude", "review", 0.5),
            run_row("claude", "needs_human", 0.7),
            run_row("codex", "built", 0.01),
        ]
        records = lane_records(rows, "impl", "medium")
        self.assertEqual((records["claude"].passes, records["claude"].failures), (1, 1))
        self.assertAlmostEqual(records["claude"].mean_cost, 0.6)
        self.assertEqual(records["codex"].runs, 1)

    def test_only_the_same_kind_and_difficulty_count(self):
        rows = [
            run_row("claude", "review", kind="tests"),
            run_row("claude", "review", difficulty="hard"),
        ]
        self.assertEqual(lane_records(rows, "impl", "medium"), {})

    def test_usage_limits_and_errors_are_not_failures(self):
        rows = [run_row("claude", "quota"), run_row("claude", "error"), run_row("claude", "review")]
        record = lane_records(rows, "impl", "medium")["claude"]
        self.assertEqual((record.passes, record.failures), (1, 0))

    def test_a_ticket_that_was_only_checked_again_says_nothing_about_the_lane(self):
        rows = [run_row("claude", "review") | {"attempts": 0}]
        self.assertEqual(lane_records(rows, "impl", "medium"), {})

    def test_posterior_pulls_a_small_sample_toward_half(self):
        self.assertAlmostEqual(LaneRecord(passes=1).posterior_pass_rate, 2 / 3)
        self.assertAlmostEqual(LaneRecord().posterior_pass_rate, 0.5)


class CostsAndExpectations(unittest.TestCase):
    def test_lane_without_known_cost_gets_the_median_of_the_others(self):
        records = {
            "a": LaneRecord(costs=[1.0]),
            "b": LaneRecord(costs=[3.0]),
            "c": LaneRecord(passes=2),
        }
        self.assertEqual(lane_costs(["a", "b", "c"], records)["c"], 2.0)

    def test_no_known_cost_anywhere_means_equal_unit_costs(self):
        self.assertEqual(lane_costs(["a", "b"], {}), {"a": 1.0, "b": 1.0})

    def test_expected_cost_per_success_is_mean_cost_over_posterior(self):
        records = {"codex": LaneRecord(passes=2, costs=[0.002, 0.003])}
        self.assertAlmostEqual(
            expected_cost_per_success(["codex"], records)["codex"], 0.0025 / 0.75
        )

    def test_describe_lists_cheapest_first_with_run_counts(self):
        records = {
            "claude": LaneRecord(passes=6, costs=[0.46] * 6),
            "codex": LaneRecord(passes=2, costs=[0.002] * 2),
        }
        line = describe(["claude", "codex"], records)
        self.assertTrue(line.startswith("codex $0.003/success (2 runs)"), line)
        self.assertIn("claude $0.526/success (6 runs)", line)  # 0.46 / (7 / 8)


class ThompsonChoice(unittest.TestCase):
    def test_a_cheap_reliable_lane_wins_almost_always(self):
        records = {
            "claude": LaneRecord(passes=6, costs=[0.46] * 6),
            "codex": LaneRecord(passes=6, costs=[0.003] * 6),
        }
        self.assertGreater(share_won(["claude", "codex"], records, "codex"), 0.95)

    def test_a_failing_lane_loses_to_a_reliable_one_at_the_same_cost(self):
        records = {
            "good": LaneRecord(passes=8, costs=[1.0] * 8),
            "bad": LaneRecord(failures=8, costs=[1.0] * 8),
        }
        self.assertGreater(share_won(["good", "bad"], records, "good"), 0.95)

    def test_an_untried_lane_still_gets_tried(self):
        records = {"known": LaneRecord(passes=3, failures=1, costs=[1.0] * 4)}
        share = share_won(["known", "new"], records, "new")
        self.assertGreater(share, 0.05)
        self.assertLess(share, 0.6)

    def test_one_candidate_always_wins(self):
        self.assertEqual(choose_lane(["only"], {}, random.Random(1)).lane, "only")

    def test_no_candidates_is_an_error(self):
        with self.assertRaises(ValueError):
            choose_lane([], {}, random.Random(1))

    def test_same_seed_gives_the_same_choice(self):
        records = {"a": LaneRecord(passes=1), "b": LaneRecord(passes=1)}
        first = [choose_lane(["a", "b"], records, random.Random(42)).lane for _ in range(5)]
        second = [choose_lane(["a", "b"], records, random.Random(42)).lane for _ in range(5)]
        self.assertEqual(first, second)


class EmptyQueue:
    def tickets(self):
        return []


class DispatcherRouting(unittest.TestCase):
    """The dispatcher's routing rule, without git or agents: no lane is ever started here."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / ".factory").mkdir()
        history = [run_row("claude", "review", 0.46) for _ in range(6)] + [
            run_row("codex", "review", 0.003) for _ in range(6)
        ]
        (self.root / ".factory" / "runs.jsonl").write_text(
            "\n".join(json.dumps(r) for r in history) + "\n"
        )

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def dispatcher(self, routing="learned"):
        lane = {"enabled": True, "takes": ["medium"], "command": ["true"]}
        config = {
            "root": str(self.root),
            "routing": routing,
            "lanes": {"claude": dict(lane), "codex": dict(lane)},
        }
        return Dispatcher(
            config,
            EmptyQueue(),
            log=lambda message: None,
            runner=lambda *args, **kwargs: (1, ""),
            rng=random.Random(3),
        )

    def test_the_cheaper_lane_gets_the_ticket(self):
        dispatcher = self.dispatcher()
        ticket = Ticket(key="T-1", summary="s")
        self.assertTrue(dispatcher._is_routed_here(ticket, "codex", [ticket]))
        self.assertFalse(dispatcher._is_routed_here(ticket, "claude", [ticket]))

    def test_the_choice_is_kept_for_the_ticket(self):
        dispatcher = self.dispatcher()
        ticket = Ticket(key="T-1", summary="s")
        dispatcher._is_routed_here(ticket, "claude", [ticket])
        self.assertEqual(dispatcher.routes, {"T-1": "codex"})

    def test_a_busy_lane_is_passed_over(self):
        dispatcher = self.dispatcher()
        dispatcher.busy["codex"] = dispatcher.sessions["codex"]  # every codex session at work
        ticket = Ticket(key="T-1", summary="s")
        self.assertTrue(dispatcher._is_routed_here(ticket, "claude", [ticket]))

    def test_a_resting_lane_is_passed_over(self):
        dispatcher = self.dispatcher()
        dispatcher.cooldown_until["codex"] = float("inf")
        ticket = Ticket(key="T-1", summary="s")
        self.assertTrue(dispatcher._is_routed_here(ticket, "claude", [ticket]))

    def test_a_pinned_ticket_skips_routing(self):
        dispatcher = self.dispatcher()
        ticket = Ticket(key="T-1", summary="s", lane="claude")
        self.assertTrue(dispatcher._is_routed_here(ticket, "claude", [ticket]))

    def test_first_free_routing_lets_any_lane_take_it(self):
        dispatcher = self.dispatcher(routing="first-free")
        ticket = Ticket(key="T-1", summary="s")
        self.assertTrue(dispatcher._is_routed_here(ticket, "claude", [ticket]))


if __name__ == "__main__":
    unittest.main()
