"""`data-factory setup`, the command a person's own AI runs: it proves before it saves, writes over
nothing, turns on only a ready AI, and starts no work.
Run: python -m unittest tools.tests.test_setup_command -v
"""

from __future__ import annotations

import contextlib
import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

from tools.factory import __main__ as command_line
from tools.factory import setup_command
from tools.factory.config import enabled_lanes, load_config, settings_file
from tools.factory.projects import recent_projects
from tools.factory.setup import LOCAL_ONLY_REMOTE
from tools.tests.fake_tools import add_tool, path_with_only
from tools.tests.support.projects import WithSettingsFolder, make_project

PASSING = f'"{sys.executable}" -c "print(1)"'
FAILING = f'"{sys.executable}" -c "raise SystemExit(\'the tests are red\')"'
SIGNED_IN = "import sys\nsys.exit(0)\n"
SIGNED_OUT = "import sys\nprint('Not logged in')\nsys.exit(1)\n"


class SetupCommand(WithSettingsFolder):
    def setUp(self) -> None:
        super().setUp()
        self.programs = self.scratch / "programs"
        self.programs.mkdir()
        add_tool(self.programs, "claude", SIGNED_IN)
        environment = {"PATH": path_with_only(self.programs), "HANDOFF_FIXED_PATH": "1"}
        patcher = mock.patch.dict(os.environ, environment)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.project = make_project(self.scratch, "shop", factory_yaml=None)

    def setup(self, *words: str, project: Path | None = None) -> tuple[int, str]:
        arguments = ["data-factory", "setup", "--project", str(project or self.project), *words]
        return self.run_command(arguments)

    def run_command(self, arguments: list[str]) -> tuple[int, str]:
        output = io.StringIO()
        with (
            mock.patch.object(sys, "argv", arguments),
            contextlib.redirect_stdout(output),
            self.assertRaises(SystemExit) as stopped,
        ):
            command_line.main()
        return int(stopped.exception.code or 0), output.getvalue()

    def assert_nothing_saved(self) -> None:
        self.assertIsNone(settings_file(self.project))
        self.assertFalse((self.project / "lanes.local.yaml").exists())
        self.assertEqual(recent_projects(), [])

    def test_sets_up_turns_on_the_ai_and_opens_next(self) -> None:
        code, output = self.setup("--check", PASSING, "--tests", "tests/*", "--use", "claude")
        self.assertEqual(code, 0, output)
        config = load_config(self.project)
        self.assertEqual(list(enabled_lanes(config)), ["claude"])
        self.assertEqual(config["contract"]["tests"], ["tests/*"])
        self.assertEqual(config["remote"], LOCAL_ONLY_REMOTE)
        self.assertEqual(recent_projects(), [self.project])
        self.assertFalse((self.project / "factory.yaml").exists())

    def test_failing_checks_save_nothing_and_show_why(self) -> None:
        code, output = self.setup("--check", FAILING, "--use", "claude")
        self.assertEqual(code, 1)
        self.assertIn("the tests are red", output)
        self.assert_nothing_saved()

    def test_an_ai_that_is_not_ready_saves_nothing(self) -> None:
        add_tool(self.programs, "claude", SIGNED_OUT)
        for name, reason in (("claude", "isn't signed in"), ("codex", "isn't installed"), ("hal", "doesn't know")):
            with self.subTest(name=name):
                code, output = self.setup("--check", PASSING, "--use", name)
                self.assertEqual(code, 1)
                self.assertIn(reason, output)
                self.assert_nothing_saved()

    def test_a_project_without_checks_is_asked_for_one(self) -> None:
        code, output = self.setup("--use", "claude")
        self.assertEqual(code, 1)
        self.assertIn("--check", output)
        self.assert_nothing_saved()

    def test_never_writes_over_a_project_that_is_set_up(self) -> None:
        self.setup("--check", PASSING)
        path = settings_file(self.project)
        assert path is not None
        before = path.read_text(encoding="utf-8")
        for words in (("--check", FAILING), ("--prepare", "x"), ("--tests", "x/*"), ("--protect", "x")):
            with self.subTest(words=words):  # an option that can't be used is refused, not ignored
                code, output = self.setup(*words)
                self.assertEqual(code, 1)
                self.assertIn("already set up", output)
                self.assertEqual(path.read_text(encoding="utf-8"), before)

    def test_running_again_turns_an_ai_on_and_keeps_personal_settings(self) -> None:
        self.setup("--check", PASSING)
        personal = self.project / "lanes.local.yaml"
        personal.write_text('remote: "origin"\n# mine\n', encoding="utf-8")
        code, output = self.setup("--use", "claude")
        self.assertEqual(code, 0, output)
        self.assertIn("# mine", personal.read_text(encoding="utf-8"))
        self.assertEqual(load_config(self.project)["remote"], "origin")
        self.assertEqual(list(enabled_lanes(load_config(self.project))), ["claude"])

    def test_without_a_project_it_only_describes_the_computer(self) -> None:
        code, output = self.run_command(["data-factory", "setup"])
        self.assertEqual(code, 0)
        self.assertIn("claude (Claude Code): ready", output)
        self.assertIn("Codex isn't installed", output)
        self.assert_nothing_saved()

    def test_options_without_a_project_are_refused(self) -> None:
        code, output = self.run_command(["data-factory", "setup", "--use", "claude"])
        self.assertEqual(code, 1)
        self.assertIn("--project", output)

    def test_an_unready_ai_is_described_with_its_reason(self) -> None:
        view = {"name": "x", "label": "X", "is_ready": False, "problem": "", "problem_detail": ""}
        self.assertIn("Test it in the app", setup_command._ai_line(view))


if __name__ == "__main__":
    unittest.main()
