"""Engine log lines read back as events for the workshop scene.
Run: python -m unittest tools.tests.test_events -v
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory.app_ui.events import parse_event, split_label  # noqa: E402


def line(who: str, message: str) -> str:
    return f"[12:01:02] [{who}] {message}"


class ParseEvent(unittest.TestCase):
    def test_reads_who_and_when(self):
        event = parse_event(line("claude#2", "claimed DEMO-5: Count distinct values"))
        self.assertEqual(event["kind"], "claimed")
        self.assertEqual((event["who"], event["lane"], event["slot"]), ("claude#2", "claude", 2))
        self.assertEqual(event["time"], "12:01:02")
        self.assertEqual(event["ticket"], "DEMO-5")
        self.assertEqual(event["summary"], "Count distinct values")

    def test_a_lane_with_one_session_is_slot_one(self):
        self.assertEqual(split_label("codex"), ("codex", 1))
        self.assertEqual(split_label("sim-claude#3"), ("sim-claude", 3))

    def test_reads_each_step_of_an_attempt(self):
        steps = {
            "DEMO-5 attempt 1: coding": "coding",
            "DEMO-5 attempt 1: running gates": "gates",
            "DEMO-5 attempt 1: gates failed: test": "failed",
            "DEMO-5 attempt 2: no changes": "no_changes",
            "DEMO-5 attempt 2: gates passed": "passed",
        }
        for message, kind in steps.items():
            event = parse_event(line("claude", message))
            self.assertEqual(event["kind"], kind, message)
            self.assertEqual(event["ticket"], "DEMO-5")
        failed = parse_event(line("claude", "DEMO-5 attempt 1: gates failed: test"))
        self.assertEqual((failed["attempt"], failed["why"]), (1, "test"))

    def test_reads_where_a_ticket_went(self):
        outcomes = {
            "DEMO-5 -> review (branch agent/DEMO-5 ready; open the PR manually)": "review",
            "DEMO-5 built; waiting for its tests ticket": "built",
            "DEMO-5 -> needs_human": "needs_human",
        }
        for message, kind in outcomes.items():
            self.assertEqual(parse_event(line("gemini", message))["kind"], kind, message)

    def test_reads_a_usage_limit_and_the_handover(self):
        limit = parse_event(line("codex", "hit its usage limit; cooling down 60 min"))
        self.assertEqual(limit["kind"], "limit")
        message = "DEMO-8: saved its unfinished work on agent/DEMO-8-codex for the next lane"
        saved = parse_event(line("codex", message))
        self.assertEqual((saved["kind"], saved["branch"]), ("saved", "agent/DEMO-8-codex"))
        resumed = parse_event(line("gemini", "DEMO-8 continues the unfinished work of codex"))
        self.assertEqual((resumed["kind"], resumed["source"]), ("resumed", "codex"))
        stopping = parse_event(line("opus#2", "DEMO-9: stopping, claude is resting"))
        self.assertEqual((stopping["kind"], stopping["account"]), ("stopping", "claude"))

    def test_reads_the_shop_itself(self):
        self.assertEqual(parse_event(line("app", "started"))["kind"], "shop_open")
        closing = parse_event(line("app", "stopping after the current work finishes"))
        self.assertEqual(closing["kind"], "shop_closing")
        created = parse_event(line("app", "created DEMO-12 and DEMO-13"))
        self.assertEqual(created["tickets"], ["DEMO-12", "DEMO-13"])
        self.assertEqual((created["lane"], created["slot"]), ("", 0))

    def test_an_unknown_line_is_a_note_with_its_text(self):
        event = parse_event(line("claude", "something new"))
        self.assertEqual((event["kind"], event["text"]), ("note", "something new"))
        self.assertEqual(parse_event("no brackets at all")["kind"], "note")


if __name__ == "__main__":
    unittest.main()
