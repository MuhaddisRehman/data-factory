"""Token and cost parsing from lane CLI output. The fixtures are raw output from real runs
(claude 2.1.345, codex-cli 0.174.0) of the same one-line bug fix, captured on 2026-12-11, and of
agy 1.5.3 writing a one-function file, captured on 2026-12-13.
Run: python -m unittest tools.tests.test_usage -v
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory.usage import (  # noqa: E402
    Usage,
    estimate_cost,
    lane_usage,
    limit_text,
    parse_agy,
    parse_claude,
    parse_codex,
)

FIXTURES = Path(__file__).parent / "fixtures"
CLAUDE_OUTPUT = (FIXTURES / "claude-print-json.json").read_text(encoding="utf-8")
CODEX_OUTPUT = (FIXTURES / "codex-exec-json.jsonl").read_text(encoding="utf-8")
AGY_OUTPUT = (FIXTURES / "agy-print-json.json").read_text(encoding="utf-8")
CODEX_STDERR = "Reading additional input from stdin...\nWARNING: This thread is configured to ask a human\n"


class ClaudeOutput(unittest.TestCase):
    def test_reads_each_token_kind_from_real_output(self):
        usage = parse_claude(CLAUDE_OUTPUT)
        self.assertTrue(usage.found)
        self.assertEqual(usage.input_tokens, 6)
        self.assertEqual(usage.cached_tokens, 95863)
        self.assertEqual(usage.cache_write_tokens, 38440)
        self.assertEqual(usage.output_tokens, 253)

    def test_cost_is_reported_by_the_cli(self):
        usage = parse_claude(CLAUDE_OUTPUT)
        self.assertAlmostEqual(usage.cost_usd, 0.3317766)
        self.assertEqual(usage.cost_source, "reported")
        self.assertEqual(usage.model, "claude-opus-5-5")

    def test_text_without_a_result_object_has_no_usage(self):
        usage = parse_claude("Error: usage limit reached\n{not json")
        self.assertFalse(usage.found)
        self.assertIsNone(usage.cost_usd)


class CodexOutput(unittest.TestCase):
    def test_cached_input_is_split_out_of_input(self):
        usage = parse_codex(CODEX_OUTPUT)  # codex counts 41074 input, of which 34688 cached
        self.assertTrue(usage.found)
        self.assertEqual(usage.input_tokens, 41074 - 34688)
        self.assertEqual(usage.cached_tokens, 34688)
        self.assertEqual(usage.output_tokens, 185)

    def test_no_cost_or_model_is_printed(self):
        usage = parse_codex(CODEX_OUTPUT)
        self.assertIsNone(usage.cost_usd)
        self.assertIsNone(usage.model)

    def test_stderr_lines_mixed_into_the_output_are_ignored(self):
        self.assertEqual(parse_codex(CODEX_STDERR + CODEX_OUTPUT), parse_codex(CODEX_OUTPUT))

    def test_turns_are_summed(self):
        turn = '{"type":"turn.completed","usage":{"input_tokens":100,"cached_input_tokens":40,"output_tokens":5}}'
        usage = parse_codex(turn + "\n" + turn)
        self.assertEqual((usage.input_tokens, usage.cached_tokens, usage.output_tokens), (120, 80, 10))


class CostEstimate(unittest.TestCase):
    PRICES = {"input": 2.0, "cached_input": 0.5, "cache_write": 0.0, "output": 10.0}

    def test_estimates_from_prices_per_million_tokens(self):
        usage = estimate_cost(Usage(input_tokens=1_000_000, cached_tokens=2_000_000, output_tokens=100_000,
                                    found=True), self.PRICES)
        self.assertAlmostEqual(usage.cost_usd, 2.0 + 1.0 + 1.0)
        self.assertEqual(usage.cost_source, "estimated")

    def test_reported_cost_is_not_overwritten(self):
        usage = estimate_cost(parse_claude(CLAUDE_OUTPUT), self.PRICES)
        self.assertEqual(usage.cost_source, "reported")

    def test_missing_price_leaves_cost_unknown(self):
        usage = estimate_cost(Usage(input_tokens=10, output_tokens=5, found=True), {"input": 2.0})
        self.assertIsNone(usage.cost_usd)


class Totals(unittest.TestCase):
    def test_attempts_add_up(self):
        first = Usage(input_tokens=5, output_tokens=1, cost_usd=0.1, cost_source="reported", found=True)
        total = first + first
        self.assertEqual((total.input_tokens, total.output_tokens), (10, 2))
        self.assertAlmostEqual(total.cost_usd, 0.2)

    def test_an_attempt_without_cost_makes_the_total_unknown(self):
        known = Usage(cost_usd=0.1, cost_source="reported", found=True)
        self.assertIsNone((known + Usage(found=True)).cost_usd)

    def test_partly_estimated_total_is_marked_estimated(self):
        reported = Usage(cost_usd=0.1, cost_source="reported", found=True)
        estimated = Usage(cost_usd=0.2, cost_source="estimated", found=True)
        self.assertEqual((reported + estimated).cost_source, "estimated")


class AgyOutput(unittest.TestCase):
    def test_cached_input_is_split_out_of_input(self):
        usage = parse_agy(AGY_OUTPUT)
        self.assertTrue(usage.found)
        self.assertEqual(usage.input_tokens, 9546 - 4837)
        self.assertEqual(usage.cached_tokens, 4837)
        self.assertEqual(usage.output_tokens, 261)
        self.assertEqual(usage.reasoning_tokens, 133)

    def test_no_cost_is_printed(self):
        self.assertIsNone(parse_agy(AGY_OUTPUT).cost_usd)

    def test_text_without_a_usage_block_has_no_usage(self):
        self.assertFalse(parse_agy("jetski: no output produced").found)

    def test_lane_prices_fill_in_agy_cost(self):
        lane = {"usage_format": "agy-json", "prices": CostEstimate.PRICES}
        self.assertEqual(lane_usage(AGY_OUTPUT, lane).cost_source, "estimated")


class LimitText(unittest.TestCase):
    def test_codex_command_output_mentioning_a_limit_is_ignored(self):
        event = ('{"type":"item.completed","item":{"type":"command_execution",'
                 '"aggregated_output":"test_rate_limit PASSED: usage limit reached"}}')
        self.assertNotIn("limit", limit_text(event, "codex-jsonl"))

    def test_codex_error_events_and_stderr_are_kept(self):
        output = 'Error: usage limit reached\n{"type":"turn.failed","error":{"message":"rate limit"}}'
        text = limit_text(output, "codex-jsonl")
        self.assertIn("usage limit reached", text)
        self.assertIn("rate limit", text)

    def test_claude_result_text_counts_only_when_it_is_an_error(self):
        ok = '{"type":"result","is_error":false,"result":"Handled the rate limit case."}'
        failed = '{"type":"result","is_error":true,"result":"Claude usage limit reached"}'
        self.assertNotIn("limit", limit_text(ok, "claude-json"))
        self.assertIn("usage limit reached", limit_text(failed, "claude-json"))

    def test_agy_response_mentioning_a_limit_is_ignored_when_it_succeeded(self):
        ok = '{"conversation_id":"c","status":"SUCCESS","response":"Handled the rate limit case."}'
        self.assertNotIn("limit", limit_text(ok, "agy-json"))

    def test_agy_failed_status_and_stderr_are_kept(self):
        failed = (
            'quota exceeded\n'
            '{"conversation_id":"c","status":"ERROR","error":"RESOURCE_EXHAUSTED"}'
        )
        text = limit_text(failed, "agy-json")
        self.assertIn("quota exceeded", text)
        self.assertIn("RESOURCE_EXHAUSTED", text)

    def test_lane_without_json_output_is_searched_whole(self):
        self.assertEqual(limit_text("anything rate limit", None), "anything rate limit")

    def test_real_successful_runs_show_no_limit_text(self):
        self.assertEqual(limit_text(CLAUDE_OUTPUT, "claude-json").strip(), "")
        self.assertEqual(limit_text(CODEX_OUTPUT, "codex-jsonl").strip(), "")
        self.assertEqual(limit_text(AGY_OUTPUT, "agy-json").strip(), "")


class LaneConfig(unittest.TestCase):
    def test_lane_without_usage_format_logs_nothing(self):
        self.assertFalse(lane_usage(CLAUDE_OUTPUT, {"command": ["claude"]}).found)

    def test_lane_prices_fill_in_codex_cost(self):
        lane = {"usage_format": "codex-jsonl", "prices": CostEstimate.PRICES}
        usage = lane_usage(CODEX_OUTPUT, lane)
        self.assertEqual(usage.cost_source, "estimated")
        self.assertGreater(usage.cost_usd, 0)


if __name__ == "__main__":
    unittest.main()
