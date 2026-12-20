"""Choosing the project: the folder checks, the remembered list, and the engine opening a project,
showing the "Open a project" page when it has none, and restarting onto another one.
Run: python -m unittest tools.tests.test_projects -v
"""

import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory import projects  # noqa: E402
from tools.factory.app_ui.server import (  # noqa: E402
    HANDSHAKE_PREFIX,
    RESTART_EXIT_CODE,
    NoProject,
    make_server,
)
from tools.factory.projects import (  # noqa: E402
    MAX_RECENT,
    ProjectError,
    ProjectSwitcher,
    check_project,
    choose_at_start,
    clean_path_text,
    recent_projects,
    remember_project,
    settings_folder,
)

FACTORY_YAML = """\
queue: yaml
yaml_queue_path: tickets.yaml
contract:
  checks:
    - name: test
      run: ["python", "-c", "print('ok')"]
lanes: {}
"""
GIT_IDENTITY = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@t",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@t",
}
ENGINE_START_SECONDS = 60
ENGINE_EXIT_SECONDS = 30


def make_project(parent: Path, name: str, factory_yaml: str | None = FACTORY_YAML) -> Path:
    """A Git repository with one commit and, unless told otherwise, a usable factory.yaml."""
    folder = parent / name
    folder.mkdir(parents=True)
    if factory_yaml is not None:
        (folder / "factory.yaml").write_text(factory_yaml, encoding="utf-8")
    (folder / "README.md").write_text("project\n", encoding="utf-8")
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "start"]):
        subprocess.run(["git", *args], cwd=folder, check=True, env=os.environ | GIT_IDENTITY)
    return folder


class WithSettingsFolder(unittest.TestCase):
    """Each test gets its own empty settings folder and a scratch folder for projects."""

    def setUp(self):
        self.scratch = Path(tempfile.mkdtemp(prefix="handoff-projects-")).resolve()
        patcher = mock.patch.dict(os.environ, {projects.HOME_VARIABLE: str(self.scratch / "home")})
        patcher.start()
        self.addCleanup(patcher.stop)


class SettingsFolder(unittest.TestCase):
    def test_follows_each_systems_convention(self):
        cases = [
            ("win32", {"APPDATA": "C:/Users/a/AppData/Roaming"}, ("Roaming", "Handoff")),
            ("darwin", {}, ("Application Support", "Handoff")),
            ("linux", {"XDG_CONFIG_HOME": "/home/a/.config"}, (".config", "handoff")),
        ]
        for platform, environment, ending in cases:
            with (
                self.subTest(platform=platform),
                mock.patch.object(projects.sys, "platform", platform),
                mock.patch.dict(os.environ, environment),
            ):
                os.environ.pop(projects.HOME_VARIABLE, None)
                self.assertEqual(settings_folder().parts[-2:], ending)

    def test_the_override_wins(self):
        with mock.patch.dict(os.environ, {projects.HOME_VARIABLE: "/tmp/elsewhere"}):
            self.assertEqual(settings_folder(), Path("/tmp/elsewhere"))


class PastedPaths(unittest.TestCase):
    def test_drops_the_quotes_windows_adds_and_outer_spaces(self):
        self.assertEqual(clean_path_text('  "C:\\code\\my project"  '), "C:\\code\\my project")
        self.assertEqual(clean_path_text("'/home/a/p'"), "/home/a/p")

    def test_keeps_a_quote_that_is_part_of_the_name(self):
        self.assertEqual(clean_path_text("/home/a/it's"), "/home/a/it's")


class CheckingAFolder(WithSettingsFolder):
    def assert_refused(self, text, *phrases):
        with self.assertRaises(ProjectError) as caught:
            check_project(text)
        for phrase in phrases:
            self.assertIn(phrase, str(caught.exception))

    def test_accepts_a_git_project_with_a_contract(self):
        folder = make_project(self.scratch, "shop")
        self.assertEqual(check_project(f'"{folder}"'), folder)

    def test_refuses_an_empty_answer_and_a_relative_path(self):
        self.assert_refused("   ", "full path")
        self.assert_refused("code/shop", "full path", "code/shop")

    def test_refuses_a_folder_that_is_not_there(self):
        self.assert_refused(str(self.scratch / "missing"), "There is no folder", "missing")

    def test_refuses_a_folder_without_git_and_says_why_git_matters(self):
        folder = self.scratch / "plain"
        folder.mkdir()
        (folder / "factory.yaml").write_text(FACTORY_YAML, encoding="utf-8")
        self.assert_refused(str(folder), "isn't a Git repository", "own branch")

    def test_points_from_a_subfolder_to_the_repository_top(self):
        folder = make_project(self.scratch, "shop")
        (folder / "src").mkdir()
        self.assert_refused(str(folder / "src"), f"Open {folder} instead")

    def test_says_when_git_is_not_installed(self):
        folder = make_project(self.scratch, "shop")
        with mock.patch.object(projects.shutil, "which", return_value=None):
            self.assert_refused(str(folder), "needs Git", projects.GIT_DOWNLOAD)

    def test_refuses_a_project_without_a_contract(self):
        folder = make_project(self.scratch, "shop", factory_yaml=None)
        self.assert_refused(str(folder), "shop has no factory.yaml")

    def test_passes_on_what_is_wrong_with_the_contract(self):
        folder = make_project(self.scratch, "shop", factory_yaml="stack:\n  source_dir: app\n")
        self.assert_refused(str(folder), "can't be used", "`stack:` block")


class RecentProjects(WithSettingsFolder):
    def test_newest_first_without_repeats(self):
        first, second = self.scratch / "first", self.scratch / "second"
        for folder in (first, second, first):
            folder.mkdir(exist_ok=True)
            remember_project(folder)
        self.assertEqual(recent_projects(), [first, second])

    def test_keeps_only_the_latest_few(self):
        for index in range(MAX_RECENT + 3):
            folder = self.scratch / f"p{index}"
            folder.mkdir()
            remember_project(folder)
        self.assertEqual(len(recent_projects()), MAX_RECENT)
        self.assertEqual(recent_projects()[0].name, f"p{MAX_RECENT + 2}")

    def test_a_damaged_list_counts_as_empty(self):
        settings_folder().mkdir(parents=True)
        for text in ("{not json", '{"recent": "oops"}', "[]"):
            with self.subTest(text=text):
                (settings_folder() / projects.RECENT_FILE).write_text(text, encoding="utf-8")
                self.assertEqual(recent_projects(), [])


class OpeningAtStart(WithSettingsFolder):
    def test_a_given_folder_wins(self):
        remember_project(make_project(self.scratch, "old"))
        given = make_project(self.scratch, "given")
        self.assertEqual(choose_at_start(given).project, given)

    def test_a_given_relative_folder_is_read_from_the_current_folder(self):
        given = make_project(self.scratch, "given")
        previous = Path.cwd()
        os.chdir(self.scratch)
        self.addCleanup(os.chdir, previous)
        self.assertEqual(choose_at_start(Path("given")).project, given)

    def test_a_given_folder_that_cannot_open_is_an_error(self):
        with self.assertRaises(ProjectError):
            choose_at_start(self.scratch / "missing")

    def test_reopens_the_last_project(self):
        last = make_project(self.scratch, "last")
        remember_project(last)
        self.assertEqual(choose_at_start(None, fallback=ROOT).project, last)

    def test_asks_instead_of_opening_an_older_one_when_the_last_has_gone(self):
        remember_project(make_project(self.scratch, "older"))
        gone = self.scratch / "gone"
        gone.mkdir()
        remember_project(gone)
        choice = choose_at_start(None, fallback=ROOT)
        self.assertIsNone(choice.project)
        self.assertIn("Couldn't reopen gone", choice.notice)

    def test_a_checkout_falls_back_to_itself_and_the_installed_app_asks(self):
        self.assertEqual(choose_at_start(None, fallback=ROOT).project, ROOT)
        self.assertEqual(choose_at_start(None, fallback=None), projects.OpeningChoice(None))


class Switching(WithSettingsFolder):
    def test_opens_and_remembers_another_project(self):
        current, other = make_project(self.scratch, "a"), make_project(self.scratch, "b")
        result = ProjectSwitcher(current).open(str(other))
        self.assertEqual(result, {"path": str(other), "name": "b"})
        self.assertEqual(recent_projects()[0], other)

    def test_refuses_while_agents_work(self):
        other = make_project(self.scratch, "b")
        with self.assertRaisesRegex(ProjectError, "Stop the agents"):
            ProjectSwitcher(None, is_busy=lambda: True).open(str(other))
        self.assertEqual(recent_projects(), [])

    def test_refuses_the_project_already_open(self):
        current = make_project(self.scratch, "a")
        with self.assertRaisesRegex(ProjectError, "already open"):
            ProjectSwitcher(current).open(str(current))

    def test_the_view_lists_other_recent_projects_and_the_notice(self):
        current, other = make_project(self.scratch, "a"), make_project(self.scratch, "b")
        remember_project(other)
        remember_project(current)
        view = ProjectSwitcher(current, "a note").view()
        self.assertEqual([entry["name"] for entry in view["recent"]], ["b"])
        self.assertEqual(
            (view["current_name"], view["notice"], view["can_switch"]), ("a", "a note", True)
        )


class ServerWithoutAProject(WithSettingsFolder):
    """The engine with nothing open: it serves the picker and restarts onto the chosen folder."""

    def setUp(self):
        super().setUp()
        self.server = make_server(NoProject(), 0, (), ProjectSwitcher(None))
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, has_token=True):
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_address[1], timeout=10
        )
        headers = {"X-DF-Token": self.server.token} if has_token else {}
        payload = json.dumps(body) if body is not None else None
        if payload:
            headers["Content-Type"] = "application/json"
        connection.request(method, path, payload, headers)
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, data

    def test_serves_the_open_a_project_page_with_its_token(self):
        status, page = self.request("GET", "/", has_token=False)
        self.assertEqual(status, 200)
        self.assertIn(b"Open a project", page)
        self.assertIn(self.server.token.encode(), page)

    def test_the_project_list_needs_the_token(self):
        self.assertEqual(self.request("GET", "/api/projects", has_token=False)[0], 403)
        status, data = self.request("GET", "/api/projects")
        self.assertEqual((status, json.loads(data)["can_switch"]), (200, True))

    def test_a_folder_it_cannot_open_keeps_the_engine_running(self):
        status, data = self.request(
            "POST", "/api/projects/open", {"path": str(self.scratch / "nope")}
        )
        self.assertEqual(status, 400)
        self.assertIn("There is no folder", json.loads(data)["error"])
        self.assertEqual(self.server.exit_code, 0)

    def test_a_good_folder_answers_then_asks_for_a_restart(self):
        folder = make_project(self.scratch, "shop")
        status, data = self.request("POST", "/api/projects/open", {"path": str(folder)})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["result"]["name"], "shop")
        self.assertEqual(self.server.exit_code, RESTART_EXIT_CODE)
        self.assertEqual(recent_projects(), [folder])


class ServerInTheBrowser(unittest.TestCase):
    def test_the_browser_app_cannot_switch_projects(self):
        server = make_server(NoProject())
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
        connection.request("GET", "/api/projects", headers={"X-DF-Token": server.token})
        self.assertEqual(json.loads(connection.getresponse().read()), {"can_switch": False})
        connection.close()


class EngineProcess(WithSettingsFolder):
    """`data-factory serve` as the desktop shell runs it: open, switch, then reopen the new one."""

    def start_engine(self, *args):
        process = subprocess.Popen(
            [sys.executable, "-m", "tools.factory", "serve", *args],
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        self.addCleanup(self.stop, process)
        line = process.stdout.readline()
        self.assertTrue(line.startswith(HANDSHAKE_PREFIX), line)
        return process, json.loads(line[len(HANDSHAKE_PREFIX) :])

    @staticmethod
    def stop(process):
        if process.poll() is None:
            process.stdin.close()
            process.wait(ENGINE_EXIT_SECONDS)
        process.stdout.close()

    @staticmethod
    def call(address, method, path, body=None):
        connection = http.client.HTTPConnection(
            "127.0.0.1", address["port"], timeout=ENGINE_START_SECONDS
        )
        headers = {"X-DF-Token": address["token"], "Content-Type": "application/json"}
        connection.request(method, path, json.dumps(body) if body is not None else None, headers)
        data = json.loads(connection.getresponse().read())
        connection.close()
        return data

    def test_switching_restarts_onto_the_new_project_and_it_is_reopened_next_time(self):
        first, second = make_project(self.scratch, "first"), make_project(self.scratch, "second")
        process, address = self.start_engine("--project", str(first))
        self.assertEqual(self.call(address, "GET", "/api/state")["project"], "first")
        answer = self.call(address, "POST", "/api/projects/open", {"path": str(second)})
        self.assertEqual(answer["result"]["name"], "second")
        self.assertEqual(process.wait(ENGINE_EXIT_SECONDS), RESTART_EXIT_CODE)

        _, address = self.start_engine()
        self.assertEqual(self.call(address, "GET", "/api/state")["project"], "second")
        self.assertEqual(self.call(address, "GET", "/api/projects")["recent"][0]["name"], "first")

    def test_a_given_folder_that_cannot_open_stops_with_the_reason(self):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "tools.factory",
                "serve",
                "--project",
                str(self.scratch / "nope"),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=ENGINE_START_SECONDS,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("There is no folder", result.stderr)


if __name__ == "__main__":
    unittest.main()
