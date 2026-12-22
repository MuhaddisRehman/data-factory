"""A new person getting ready with no project open: the engine's routes before a project exists,
finding programs installed while Handoff runs, the AIs' own installers, checking the AIs without one
slow tool holding up the rest, and the AI that wrote a project staying on for its changes.
Run: python -m unittest tools.tests.test_onboarding -v
"""

import http.client
import json
import os
import shutil
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory import engine, new_project, paths, setup  # noqa: E402
from tools.factory.app_ui.server import NoProject, make_server  # noqa: E402
from tools.factory.config import load_config, settings_folder  # noqa: E402
from tools.factory.new_project import DONE, NewProjects  # noqa: E402
from tools.factory.projects import ProjectError, ProjectSwitcher  # noqa: E402
from tools.tests.fake_tools import add_tool  # noqa: E402
from tools.tests.support.new_projects import WithFakeAI  # noqa: E402
from tools.tests.support.projects import WithSettingsFolder, make_project  # noqa: E402


class FreshPath(WithSettingsFolder):
    def test_adds_the_users_bin_folders_that_exist_after_the_current_ones(self):
        home = self.scratch / "person"
        (home / ".local" / "bin").mkdir(parents=True)
        fresh = paths.fresh_path("/usr/bin:/bin", home, is_windows=False)
        # compared whole: on Windows the scratch folder's own path holds a colon (C:\\...)
        self.assertEqual(fresh, f"/usr/bin:/bin:{home / '.local' / 'bin'}")

    def test_adds_the_registry_path_on_windows_once(self):
        home = self.scratch / "person"
        home.mkdir()
        registry = lambda: ["C:\\Program Files\\Git\\cmd", "C:\\Windows", "C:\\Windows\\"]  # noqa: E731
        fresh = paths.fresh_path("C:\\Windows", home, is_windows=True, registry=registry)
        self.assertEqual(fresh.split(";"), ["C:\\Windows", "C:\\Program Files\\Git\\cmd"])

    def test_a_program_installed_after_start_is_found(self):
        later = self.scratch / "person" / ".local" / "bin"
        later.mkdir(parents=True)
        add_tool(later, "handoff-installed-later", "print('hi')")
        with (
            mock.patch.dict(os.environ, {"PATH": os.environ["PATH"]}),
            mock.patch.object(paths.Path, "home", return_value=self.scratch / "person"),
        ):
            os.environ.pop(paths.FIXED_PATH_VARIABLE, None)
            import shutil

            self.assertIsNone(shutil.which("handoff-installed-later"))
            paths.refresh_path()
            self.assertIsNotNone(shutil.which("handoff-installed-later"))

    def test_the_tests_keep_their_own_path(self):
        with mock.patch.dict(os.environ, {"PATH": "only-this", paths.FIXED_PATH_VARIABLE: "1"}):
            paths.refresh_path()
            self.assertEqual(os.environ["PATH"], "only-this")


class Installers(WithSettingsFolder):
    def bin_with(self, *programs):
        folder = self.scratch / "bin"
        folder.mkdir(exist_ok=True)
        for program in programs:
            add_tool(folder, program, "")
        return str(folder)

    def test_prefers_the_vendors_own_installer(self):
        with (
            mock.patch.dict(os.environ, {"PATH": self.bin_with("bash", "curl", "npm")}),
            mock.patch.object(setup, "system_key", return_value="posix"),
        ):
            command = setup.installer_command(setup.CATALOG["claude"])
        self.assertTrue(command[0].lower().endswith(("bash", "bash.cmd")))
        self.assertEqual(command[-1], "curl -fsSL https://claude.ai/install.sh | bash")

    @unittest.skipUnless(shutil.which("bash") and shutil.which("curl"), "needs bash and curl")
    def test_a_download_that_fails_is_a_failed_install(self):
        command = setup._posix_installer("http://127.0.0.1:9/install.sh")  # nothing listens there
        self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)

    def test_uses_powershell_on_windows(self):
        with (
            mock.patch.dict(os.environ, {"PATH": self.bin_with("powershell")}),
            mock.patch.object(setup, "system_key", return_value="windows"),
        ):
            command = setup.installer_command(setup.CATALOG["codex"])
        self.assertEqual(command[-1], "irm https://chatgpt.com/codex/install.ps1 | iex")
        self.assertIn("-NoProfile", command)

    def test_falls_back_to_npm_then_to_nothing(self):
        with (
            mock.patch.dict(os.environ, {"PATH": self.bin_with("npm")}),
            mock.patch.object(setup, "system_key", return_value="posix"),
        ):
            command = setup.installer_command(setup.CATALOG["claude"])
            self.assertEqual(command[1:], ["install", "-g", "@anthropic-ai/claude-code"])
            self.assertEqual(setup.installer_command(setup.CATALOG["local"]), [])
        with mock.patch.dict(os.environ, {"PATH": str(self.scratch / "empty")}):
            self.assertEqual(setup.installer_command(setup.CATALOG["gemini"]), [])

    def test_no_installer_asks_for_administrator_rights(self):
        for tool in setup.CATALOG.values():
            for command in tool.installers.values():
                with self.subTest(command=command):
                    self.assertFalse({"sudo", "runas", "-Verb"} & set(" ".join(command).split()))
                    self.assertTrue(all("https://" in word for word in command[-1:]))

    def test_a_status_that_exits_one_means_signed_out(self):
        tool = setup.CATALOG["antigravity"]
        with mock.patch.object(setup, "run_cmd", return_value=(1, "")):
            self.assertEqual(setup.sign_in_state(tool, self.scratch), "no")
        with mock.patch.object(setup, "run_cmd", return_value=(124, "timed out")):
            self.assertEqual(setup.sign_in_state(tool, self.scratch), "unknown")
        claude = setup.CATALOG["claude"]
        with mock.patch.object(setup, "run_cmd", return_value=(1, "")):
            self.assertEqual(setup.sign_in_state(claude, self.scratch), "unknown")


class FirstRunServer(WithSettingsFolder):
    def setUp(self):
        super().setUp()
        self.server = make_server(NoProject(), 0, (), ProjectSwitcher(None))
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def call(self, method, path, body=None):
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_address[1], timeout=60
        )
        headers = {"Content-Type": "application/json", "X-DF-Token": self.server.token}
        connection.request(method, path, json.dumps(body) if body is not None else None, headers)
        response = connection.getresponse()
        data = json.loads(response.read())
        connection.close()
        return response.status, data

    def test_the_state_and_history_answer_without_a_project(self):
        status, state = self.call("GET", "/api/state")
        self.assertEqual((status, state["needs_project"], state["setup_jobs"]), (200, True, {}))
        self.assertEqual(self.call("GET", "/api/history")[1]["runs"], [])

    def test_the_ais_can_be_set_up_without_a_project(self):
        with mock.patch.dict(os.environ, {"PATH": str(self.scratch / "empty")}):
            status, data = self.call("GET", "/api/setup")
        self.assertEqual(status, 200)
        claude = next(tool for tool in data["tools"] if tool["name"] == "claude")
        self.assertEqual((claude["plan"], claude["is_installed"]), ("Uses your Claude plan", False))
        status, data = self.call("POST", "/api/setup/sign-in", {"name": "nobody"})
        self.assertEqual(status, 400)  # the route is open; the AI is unknown

    def test_project_actions_wait_for_a_project(self):
        routes = ("/api/start", "/api/tickets/add", "/api/lanes/enabled", "/api/setup/publishing")
        for route in routes:
            with self.subTest(route=route):
                status, data = self.call("POST", route, {})
                self.assertEqual((status, data["error"]), (409, "Open a project first."))

    def test_testing_an_ai_writes_only_in_handoffs_own_folder(self):
        tools = self.scratch / "bin"
        tools.mkdir()
        add_tool(tools, "claude", "print('no')")
        home = self.scratch / "person"
        home.mkdir()
        with (
            mock.patch.dict(os.environ, {"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"}),
            mock.patch.object(Path, "home", return_value=home),
        ):
            jobs = self.server.controller.setup_jobs  # type: ignore[attr-defined]
            jobs.config["lanes"]["claude"]["command"] = ["claude", "{prompt}"]
            with mock.patch.object(setup, "test_lane", return_value=(False, "no")):
                jobs.test("claude")
                for _ in range(100):
                    if jobs.jobs["claude"].state != "working":
                        break
                    threading.Event().wait(0.05)
        self.assertEqual(list(home.iterdir()), [])
        saved = settings_folder() / setup.FIRST_RUN_FOLDER / setup.TESTS_FILE
        self.assertFalse(json.loads(saved.read_text())["claude"]["is_passed"])


class CheckingTheAIs(WithFakeAI):
    def test_one_slow_ai_does_not_hold_up_the_others(self):
        starts = NewProjects(lanes=self.lanes() | {"slow": {"command": ["slow"]}},
                             spawn=self.pending.append)
        first = starts.choices()
        self.assertTrue(first["is_checking"])
        self.assertTrue(all(ai["is_checking"] for ai in first["ais"]))
        self.pending.pop(0)()  # only the fake has answered
        ais = {ai["name"]: ai for ai in starts.choices()["ais"]}
        self.assertTrue(ais["fake"]["is_ready"] and not ais["fake"]["is_checking"])
        self.assertTrue(ais["slow"]["is_checking"])

    def test_an_ai_that_cannot_say_whether_it_is_signed_in_must_pass_the_test(self):
        lanes = {"untested": {"command": [sys.executable, "-c", "pass", "{prompt}"]}}
        starts = NewProjects(lanes=lanes, spawn=lambda work: work())
        with self.assertRaisesRegex(ProjectError, "Press Test it first"):
            starts.begin(str(self.scratch), "game", "x", "untested")
        self.assertFalse((self.scratch / "game").exists())

    def test_git_and_the_default_folder_are_reported(self):
        choices = self.starts().choices()
        self.assertTrue(choices["git"]["is_found"])
        self.assertTrue(choices["default_parent"].endswith("Handoff Projects"))

    def test_the_default_folder_is_made_on_first_use(self):
        parent = self.scratch / "Handoff Projects"
        with mock.patch.object(new_project, "default_parent", return_value=parent):
            folder = new_project.create_project_folder(str(parent), "game")
        self.assertTrue(folder.is_dir())
        with self.assertRaises(ProjectError):  # any other missing folder is still refused
            new_project.create_project_folder(str(self.scratch / "elsewhere"), "game")


    def test_a_test_passed_in_the_open_project_counts_on_the_opening_page(self):
        command = [sys.executable, "-c", "pass", "{prompt}"]
        project = self.scratch / "open-project"
        project.mkdir()
        setup.save_test(project, "untested", True, command)
        starts = NewProjects(lanes={"untested": {"command": command}}, spawn=lambda work: work())
        self.assertTrue(starts.choices()["ais"][0]["is_ready"])

    def test_a_test_passed_before_any_project_counts_in_a_project_for_the_same_command(self):
        command = ["claude", "-p", "{prompt}"]
        setup.save_test(Path(setup.first_run_config()["root"]), "claude", True, command)
        result = setup.read_tests(self.scratch / "a-project")["claude"]
        self.assertTrue(setup.is_tested_command({"command": command}, result))
        self.assertFalse(setup.is_tested_command({"command": ["other"]}, result))

    def test_a_test_of_another_command_elsewhere_leaves_a_projects_own_result(self):
        project = self.scratch / "a-project"
        with mock.patch.object(setup.time, "strftime", return_value="2026-12-01 10:00:00"):
            setup.save_test(project, "claude", True, ["claude"])
        with mock.patch.object(setup.time, "strftime", return_value="2026-12-02 10:00:00"):
            setup.save_test(self.scratch / "other", "claude", False, ["claude", "--other"])
        self.assertTrue(setup.read_tests(project)["claude"]["is_passed"])

    def test_the_newest_test_result_counts(self):
        project = self.scratch / "a-project"
        with mock.patch.object(setup.time, "strftime", return_value="2026-12-01 10:00:00"):
            setup.save_test(project, "claude", True, ["claude"])
        with mock.patch.object(setup.time, "strftime", return_value="2026-12-02 10:00:00"):
            setup.save_test(Path(setup.first_run_config()["root"]), "claude", False, ["claude"])
        self.assertFalse(setup.read_tests(project)["claude"]["is_passed"])


class LeavingWhileAnAIWrites(WithFakeAI):
    def test_opening_another_project_waits_for_it(self):
        starts = self.starts(is_waiting=True)
        self.begin(starts)
        other = make_project(self.scratch, "other")
        switcher = ProjectSwitcher(None)
        switcher._new_projects = starts
        with self.assertRaisesRegex(ProjectError, "still working on game"):
            switcher.open(str(other))
        self.pending.pop()()
        self.assertEqual(switcher.open(str(other))["name"], "other")

    def test_closing_handoff_without_a_project_ends_the_ai(self):
        done = []
        command = [sys.executable, "-c", "import time; time.sleep(60)"]
        worker = threading.Thread(
            target=lambda: done.append(engine.run_cmd(command, self.scratch)), daemon=True
        )
        worker.start()
        while not engine._running:
            threading.Event().wait(0.02)
        self.addCleanup(engine.stop_commands)
        NoProject().close()
        worker.join(10)
        self.assertTrue(done)


class KeepingTheAI(WithFakeAI):
    def finish(self, should_use_ai):
        starts = self.starts()
        start = starts.begin(str(self.scratch), "game", "a number", "fake", should_use_ai)
        done = starts.act(start["id"], "approve", start["form"])
        self.assertEqual(done["state"], DONE)
        return Path(done["folder"])

    def test_the_ai_that_wrote_it_is_on_and_nothing_starts(self):
        folder = self.finish(should_use_ai=True)
        config = load_config(folder)
        self.assertTrue(config["lanes"]["fake"]["enabled"])
        self.assertEqual(config["remote"], "local-only")
        self.assertFalse((folder / ".factory" / "runs.jsonl").exists())
        ignored = subprocess.run(
            ["git", "status", "--porcelain"], cwd=folder, capture_output=True, text=True
        )
        self.assertEqual(ignored.stdout, "")  # the personal settings are never a change

    def test_unticking_the_box_leaves_every_ai_off(self):
        config = load_config(self.finish(should_use_ai=False))
        self.assertFalse(config["lanes"].get("fake", {}).get("enabled"))
        self.assertFalse(any(lane.get("enabled") for lane in config["lanes"].values()))


if __name__ == "__main__":
    unittest.main()
