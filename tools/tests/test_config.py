"""Saving a lane's on/off switch into lanes.local.yaml: only that line changes, comments stay.
Run: python -m unittest tools.tests.test_config -v
"""
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory.config import LOCAL_FILE, save_lane_enabled  # noqa: E402

LOCAL_TEXT = """# my settings
worker: "me"
lanes:
  claude:
    enabled: false
    # a note about codex below
  codex:
    takes: [easy]
    enabled: true
  agy:
    enabled: false
    command: ["agy", "-p", "{prompt}",
              "--mode", "accept-edits"]
"""


class SaveLaneEnabled(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        self.path = self.root / LOCAL_FILE

    def tearDown(self):
        self.dir.cleanup()

    def lanes(self):
        return yaml.safe_load(self.path.read_text(encoding="utf-8"))["lanes"]

    def test_switches_one_lane_and_keeps_comments_and_other_settings(self):
        self.path.write_text(LOCAL_TEXT, encoding="utf-8")
        save_lane_enabled(self.root, "codex", False)
        lanes = self.lanes()
        self.assertEqual(
            (lanes["claude"]["enabled"], lanes["codex"]["enabled"], lanes["agy"]["enabled"]),
            (False, False, False),
        )
        self.assertEqual(lanes["codex"]["takes"], ["easy"])
        text = self.path.read_text(encoding="utf-8")
        self.assertIn("# my settings", text)
        self.assertIn("# a note about codex below", text)

    def test_a_lane_after_a_multiline_command_is_found(self):
        self.path.write_text(LOCAL_TEXT, encoding="utf-8")
        save_lane_enabled(self.root, "agy", True)
        self.assertTrue(self.lanes()["agy"]["enabled"])
        self.assertEqual(self.lanes()["agy"]["command"][-1], "accept-edits")

    def test_a_lane_missing_from_the_file_is_added(self):
        self.path.write_text(LOCAL_TEXT, encoding="utf-8")
        save_lane_enabled(self.root, "gemini", True)
        self.assertTrue(self.lanes()["gemini"]["enabled"])
        self.assertFalse(self.lanes()["claude"]["enabled"])

    def test_a_lane_without_an_enabled_line_gets_one(self):
        self.path.write_text("lanes:\n  codex:\n    takes: [easy]\n", encoding="utf-8")
        save_lane_enabled(self.root, "codex", True)
        self.assertEqual(self.lanes()["codex"], {"enabled": True, "takes": ["easy"]})

    def test_a_file_that_does_not_exist_is_created(self):
        save_lane_enabled(self.root, "claude", True)
        self.assertEqual(self.lanes(), {"claude": {"enabled": True}})


if __name__ == "__main__":
    unittest.main()
