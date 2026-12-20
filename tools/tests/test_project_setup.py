"""Setting up a project in the app: the form's commands, proving the checks on a clean copy, the
settings kept outside the project, the engine's setup step, and the page's setup and Browse calls.
Run: python -m unittest tools.tests.test_project_setup -v
"""

import http.client
import json
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory import folder_dialog, projects  # noqa: E402
from tools.factory.app_ui.server import RESTART_EXIT_CODE, NoProject, make_server  # noqa: E402
from tools.factory.config import (  # noqa: E402
    SHARED_FILE,
    load_config,
    project_contract,
    set_up_settings_file,
    settings_file,
)
from tools.factory.default_lanes import DEFAULT_LANES  # noqa: E402
from tools.factory.engine import Dispatcher  # noqa: E402
from tools.factory.project_setup import (  # noqa: E402
    EXCLUDE_HEADER,
    LOCAL_FILES,
    SetupAnswers,
    build_settings,
    parse_commands,
    parse_patterns,
    set_up_project,
)
from tools.factory.projects import ProjectError, ProjectSwitcher, recent_projects  # noqa: E402
from tools.factory.queues import YamlQueue  # noqa: E402
from tools.tests.support.projects import WithSettingsFolder, make_project  # noqa: E402

PYTHON = sys.executable
# A check that passes only once the setup command has made its file: like tests that need npm ci.
SETUP_LINE = f"\"{PYTHON}\" -c \"open('installed.txt', 'w').write('ok')\""
CHECK_LINE = f"\"{PYTHON}\" -c \"assert open('installed.txt').read() == 'ok'\""
FAILING_LINE = f'"{PYTHON}" -c "raise SystemExit(\'the tests are red\')"'


def git(folder: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=folder, capture_output=True, text=True, check=True
    ).stdout


class Commands(unittest.TestCase):
    def test_one_command_per_line_split_into_words(self):
        self.assertEqual(
            parse_commands('npm test\n\n  npx eslint "src dir"  \n'),
            [["npm", "test"], ["npx", "eslint", "src dir"]],
        )

    def test_refuses_commands_joined_for_a_shell(self):
        for line in ("npm ci && npm test", "npm test | tee out", "npm test; npm run lint"):
            with self.subTest(line=line), self.assertRaisesRegex(ProjectError, "own line"):
                parse_commands(line)

    def test_patterns_by_line_or_comma(self):
        self.assertEqual(
            parse_patterns("tests/*, *.test.ts\nspec/*"), ["tests/*", "*.test.ts", "spec/*"]
        )

    def test_the_settings_name_the_first_check_test_and_switch_every_ai_off(self):
        settings = build_settings(
            Path("/x/shop"),
            SetupAnswers(checks="npm test\nnpm run lint", setup="npm ci", tests="*.test.ts"),
        )
        contract = project_contract(settings)
        self.assertEqual([check["name"] for check in contract["checks"]], ["test", "npm run lint"])
        self.assertEqual(contract["setup"], [["npm", "ci"]])
        self.assertEqual(contract["tests"], ["*.test.ts"])
        self.assertEqual(set(settings["lanes"]), set(DEFAULT_LANES))
        self.assertFalse(any(lane["enabled"] for lane in settings["lanes"].values()))

    def test_needs_at_least_one_check(self):
        with self.assertRaisesRegex(ProjectError, "at least one command"):
            build_settings(Path("/x/shop"), SetupAnswers(checks="  \n"))


class DefaultLanes(unittest.TestCase):
    def test_match_this_repositorys_own_lanes(self):
        shared = yaml.safe_load((ROOT / SHARED_FILE).read_text(encoding="utf-8"))
        self.assertEqual(DEFAULT_LANES, shared["lanes"])


class SettingUp(WithSettingsFolder):
    def test_proves_the_checks_then_keeps_the_settings_outside_the_project(self):
        folder = make_project(self.scratch, "shop", factory_yaml=None)
        set_up_project(str(folder), SetupAnswers(checks=CHECK_LINE, setup=SETUP_LINE))
        kept = set_up_settings_file(folder)
        self.assertEqual(settings_file(folder), kept)
        self.assertNotIn(self.scratch / "shop", kept.parents)
        self.assertFalse((folder / SHARED_FILE).exists())
        self.assertFalse((folder / "installed.txt").exists(), "the checks ran on a copy")
        self.assertEqual(load_config(folder)["contract"]["checks"][0]["name"], "test")
        self.assertEqual(projects.check_project(str(folder)), folder)

    def test_hides_handoffs_working_files_from_git_without_committing_anything(self):
        folder = make_project(self.scratch, "shop", factory_yaml=None)
        set_up_project(str(folder), SetupAnswers(checks=CHECK_LINE, setup=SETUP_LINE))
        exclude = (folder / ".git" / "info" / "exclude").read_text(encoding="utf-8")
        self.assertIn(EXCLUDE_HEADER, exclude)
        for name in LOCAL_FILES:
            self.assertIn(name, exclude.splitlines())
        (folder / "tickets.yaml").write_text("tickets: []\n", encoding="utf-8")
        status = git(folder, "status", "--porcelain")
        self.assertEqual(status, "")

    def test_failing_checks_save_nothing_and_say_why(self):
        folder = make_project(self.scratch, "shop", factory_yaml=None)
        with self.assertRaisesRegex(ProjectError, "(?s)before any AI.*the tests are red"):
            set_up_project(str(folder), SetupAnswers(checks=FAILING_LINE))
        self.assertIsNone(settings_file(folder))

    def test_a_failing_setup_command_saves_nothing(self):
        folder = make_project(self.scratch, "shop", factory_yaml=None)
        with self.assertRaisesRegex(ProjectError, "setup command"):
            set_up_project(str(folder), SetupAnswers(checks=CHECK_LINE, setup=FAILING_LINE))
        self.assertIsNone(settings_file(folder))

    def test_refuses_a_project_that_is_already_set_up(self):
        folder = make_project(self.scratch, "shop")
        with self.assertRaisesRegex(ProjectError, "already set up"):
            set_up_project(str(folder), SetupAnswers(checks=CHECK_LINE))

    def test_the_switcher_sets_up_and_remembers(self):
        folder = make_project(self.scratch, "shop", factory_yaml=None)
        form = {"checks": CHECK_LINE, "setup": SETUP_LINE}
        self.assertEqual(ProjectSwitcher(None).set_up(str(folder), form)["name"], "shop")
        self.assertEqual(recent_projects(), [folder])


class EngineSetupStep(WithSettingsFolder):
    """The engine runs the project's setup commands in the clean copy before its checks."""

    def dispatcher(self, folder):
        set_up_project(str(folder), SetupAnswers(checks=CHECK_LINE, setup=SETUP_LINE))
        config = load_config(folder)
        return Dispatcher(config, YamlQueue(folder / "tickets.yaml"), log=lambda line: None)

    def test_checks_pass_once_setup_has_run_in_the_copy(self):
        folder = make_project(self.scratch, "shop", factory_yaml=None)
        dispatcher = self.dispatcher(folder)
        head = git(folder, "rev-parse", "HEAD").strip()
        code, report = dispatcher._run_checks_on(head, folder / "agent-copy")
        self.assertEqual(code, 0, report)

    def test_a_failing_setup_fails_the_check_and_says_so(self):
        folder = make_project(self.scratch, "shop", factory_yaml=None)
        dispatcher = self.dispatcher(folder)
        dispatcher.contract["setup"] = [[PYTHON, "-c", "raise SystemExit(3)"]]
        head = git(folder, "rev-parse", "HEAD").strip()
        code, report = dispatcher._run_checks_on(head, folder / "agent-copy")
        self.assertNotEqual(code, 0)
        self.assertIn("[setup] FAILED", report)


class Pages(WithSettingsFolder):
    def setUp(self):
        super().setUp()
        self.server = make_server(NoProject(), 0, (), ProjectSwitcher(None))
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def post(self, path, body):
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_address[1], timeout=60
        )
        headers = {"X-DF-Token": self.server.token, "Content-Type": "application/json"}
        connection.request("POST", path, json.dumps(body), headers)
        response = connection.getresponse()
        data = json.loads(response.read())
        connection.close()
        return response.status, data

    def test_opening_a_project_with_no_settings_asks_for_setup(self):
        folder = make_project(self.scratch, "shop", factory_yaml=None)
        status, data = self.post("/api/projects/open", {"path": str(folder)})
        self.assertEqual((status, data["needs_setup"], data["path"]), (400, True, str(folder)))
        self.assertEqual(self.server.exit_code, 0)

    def test_setting_up_answers_then_restarts_onto_the_project(self):
        folder = make_project(self.scratch, "shop", factory_yaml=None)
        body = {"path": str(folder), "checks": CHECK_LINE, "setup": SETUP_LINE}
        status, data = self.post("/api/projects/setup", body)
        self.assertEqual((status, data["result"]["name"]), (200, "shop"))
        self.assertEqual(self.server.exit_code, RESTART_EXIT_CODE)

    def test_failed_setup_keeps_the_engine_running(self):
        folder = make_project(self.scratch, "shop", factory_yaml=None)
        status, data = self.post(
            "/api/projects/setup", {"path": str(folder), "checks": FAILING_LINE}
        )
        self.assertEqual(status, 400)
        self.assertIn("the tests are red", data["error"])
        self.assertEqual(self.server.exit_code, 0)

    def test_browse_returns_the_folder_picked_in_the_dialog(self):
        with mock.patch.object(folder_dialog, "ask_for_folder", return_value="/home/a/shop"):
            self.assertEqual(
                self.post("/api/projects/browse", {}), (200, {"ok": True, "result": "/home/a/shop"})
            )

    def test_browse_says_when_no_dialog_can_be_shown(self):
        with mock.patch.object(folder_dialog.sys, "platform", "darwin"):
            status, data = self.post("/api/projects/browse", {})
        self.assertEqual(status, 400)
        self.assertIn("Paste the folder's path", data["error"])


if __name__ == "__main__":
    unittest.main()
