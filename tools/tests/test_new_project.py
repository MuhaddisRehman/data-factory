"""Starting a new project inside Handoff: the AI's proposal, the new folder and repository, and a
start going from the idea to a project whose checks pass, with a fake AI and no network.
Run: python -m unittest tools.tests.test_new_project -v
"""

import http.client
import json
import os
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory import new_project, setup  # noqa: E402
from tools.factory.app_ui.server import NoProject, make_server  # noqa: E402
from tools.factory.config import load_config, project_contract, set_up_settings_file  # noqa: E402
from tools.factory.new_project import (  # noqa: E402
    CANCELLED,
    DONE,
    FAILED,
    NEEDS_APPROVAL,
    NEEDS_IDENTITY,
    NOT_WRITTEN,
    PROPOSAL_VERSION,
    NewProjects,
    check_name,
    create_project_folder,
    init_repository,
    join_command,
    parse_proposal,
)
from tools.factory.project_setup import parse_commands  # noqa: E402
from tools.factory.projects import ProjectError, ProjectSwitcher, recent_projects  # noqa: E402
from tools.tests.fake_tools import add_tool  # noqa: E402
from tools.tests.support.projects import GIT_IDENTITY, WithSettingsFolder  # noqa: E402

PYTHON = sys.executable
ANSWER = 42
CHECK_CODE = "import answer, sys; sys.exit(0 if answer.VALUE == 42 else 1)"
MARKER_CODE = "import pathlib; pathlib.Path({marker!r}).write_text('ran'); " + CHECK_CODE
MISSING_PROGRAM = "handoff-test-missing-tool"

# The fake AI. It reads its task like a real one: a start writes the first version, a repair fixes
# it. FIRST and FIXED are the values it writes; CHANGES_COMMANDS makes the repair change a command.
FAKE_AI = """\
import json, pathlib
task = pathlib.Path(".factory/task.md").read_text(encoding="utf-8")
is_repair = task.startswith("# Fix the checks")
pathlib.Path("answer.py").write_text("VALUE = %d\\n" % (FIXED if is_repair else FIRST))
if not is_repair:
    pathlib.Path("AGENTS.md").write_text("Run the check.\\n")
    for name, text in EXTRA_FILES.items():
        pathlib.Path(name).write_text(text)
proposal = json.loads(PROPOSAL)
if is_repair and CHANGES_COMMANDS:
    proposal["checks"].append([PYTHON, "-c", "print('second check')"])
if WRITES_PROPOSAL and (not is_repair or CHANGES_COMMANDS):
    pathlib.Path(".factory/start.json").write_text(json.dumps(proposal))
"""


def proposal(check_code=CHECK_CODE, programs=None):
    return {
        "version": PROPOSAL_VERSION,
        "summary": "A number that should be 42",
        "setup": [],
        "checks": [[PYTHON, "-c", check_code]],
        "try": [PYTHON, "-c", "import answer; print(answer.VALUE)"],
        "tests": ["tests/**"],
        "check_settings": ["setup.cfg"],
        "programs": programs or [],
    }


class Proposals(unittest.TestCase):
    def test_accepts_a_good_proposal(self):
        checked = parse_proposal(proposal())
        self.assertEqual(checked["checks"], [[PYTHON, "-c", CHECK_CODE]])
        self.assertEqual(checked["tests"], ["tests/**"])

    def test_refuses_a_command_joined_with_a_shell_operator(self):
        for words in (["npm", "ci", "&&", "npm", "test"], ["npm", "test", "|", "tee"], ["a;"]):
            with self.subTest(words=words), self.assertRaises(ProjectError):
                parse_proposal(proposal() | {"checks": [words]})

    def test_refuses_a_command_written_as_one_string(self):
        with self.assertRaises(ProjectError):
            parse_proposal(proposal() | {"checks": ["npm test"]})

    def test_refuses_no_checks_and_the_wrong_version(self):
        for broken in ({"checks": []}, {"version": 2}, {"version": None}):
            with self.subTest(broken=broken), self.assertRaises(ProjectError):
                parse_proposal(proposal() | broken)

    def test_refuses_a_pattern_outside_the_project(self):
        for pattern in ("../secrets", "/etc/passwd", "C:/Windows"):
            with self.subTest(pattern=pattern), self.assertRaises(ProjectError):
                parse_proposal(proposal() | {"tests": [pattern]})

    def test_keeps_only_https_links(self):
        programs = [
            {"name": "A", "program": "a", "url": "http://example.com"},
            {"name": "B", "program": "b", "url": "javascript:alert(1)"},
            {"name": "C", "program": "c", "url": "https://example.com/download"},
        ]
        checked = parse_proposal(proposal(programs=programs))["programs"]
        self.assertEqual(
            [item["url"] for item in checked], ["", "", "https://example.com/download"]
        )

    def test_refuses_a_program_that_is_not_one_word(self):
        with self.assertRaises(ProjectError):
            parse_proposal(proposal(programs=[{"name": "X", "program": "rm -rf /"}]))

    def test_the_form_reads_back_as_the_same_commands(self):
        words = [PYTHON, "-c", "print('a b')", "C:\\Program Files\\Tool\\tool.exe"]
        self.assertEqual(parse_commands(join_command(words)), [words])

    def test_the_form_reads_back_the_same_on_windows(self):
        words = ["C:\\Program Files\\Godot\\godot.exe", "--path", "C:\\my game", "-s", "t.gd"]
        with mock.patch.object(os, "name", "nt"):
            self.assertEqual(parse_commands(join_command(words)), [words])


class Names(WithSettingsFolder):
    def test_accepts_ordinary_names(self):
        for name in ("my game", "obby-1", "Shop.v2"):
            self.assertEqual(check_name(f"  {name} "), name)

    def test_refuses_names_that_are_not_one_folder_on_every_system(self):
        for name in (
            "",
            "a/b",
            "a\\b",
            "..",
            ".",
            "CON",
            "con.txt",
            "Lpt1",
            "ends.",
            "a" * 81,
            "x:y",
        ):
            with self.subTest(name=name), self.assertRaises(ProjectError):
                check_name(name)

    def test_creates_the_folder_inside_the_chosen_one(self):
        self.assertEqual(create_project_folder(str(self.scratch), "game"), self.scratch / "game")

    def test_refuses_a_folder_that_is_already_there(self):
        (self.scratch / "game").mkdir()
        with self.assertRaises(ProjectError) as caught:
            create_project_folder(str(self.scratch), "game")
        self.assertIn("already something called game", str(caught.exception))

    @unittest.skipIf(os.name == "nt", "making links needs extra rights on Windows")
    def test_refuses_a_link_even_one_that_leads_nowhere(self):
        (self.scratch / "game").symlink_to(self.scratch / "nowhere")
        with self.assertRaises(ProjectError):
            create_project_folder(str(self.scratch), "game")

    def test_refuses_a_parent_that_is_missing_or_relative(self):
        for parent in (str(self.scratch / "missing"), "relative/folder", ""):
            with self.subTest(parent=parent), self.assertRaises(ProjectError):
                create_project_folder(parent, "game")

    def test_the_repository_hides_handoffs_files_before_anything_is_written(self):
        folder = create_project_folder(str(self.scratch), "game")
        init_repository(folder)
        exclude = (folder / ".git" / "info" / "exclude").read_text(encoding="utf-8")
        self.assertIn(".factory/", exclude.splitlines())
        branch = subprocess.run(
            ["git", "symbolic-ref", "--short", "HEAD"], cwd=folder, capture_output=True, text=True
        )
        self.assertEqual(branch.stdout.strip(), "main")


class WithFakeAI(WithSettingsFolder):
    """A Git identity, and a fake AI that writes the first version and fixes it."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, GIT_IDENTITY)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.pending = []

    def lanes(
        self,
        first=ANSWER,
        fixed=ANSWER,
        changes_commands=False,
        writes_proposal=True,
        plan=None,
        extra_files=None,
    ):
        script = self.scratch / "fake_ai.py"
        values = {
            "FIRST": first,
            "FIXED": fixed,
            "CHANGES_COMMANDS": changes_commands,
            "WRITES_PROPOSAL": writes_proposal,
            "PYTHON": PYTHON,
            "PROPOSAL": json.dumps(plan or proposal()),
            "EXTRA_FILES": extra_files or {},
        }
        header = "".join(f"{name} = {value!r}\n" for name, value in values.items())
        script.write_text(header + FAKE_AI, encoding="utf-8")
        command = [PYTHON, str(script), "{prompt}"]
        # The fake can't say whether it is signed in, so, like a real AI of that kind, it must have
        # passed Handoff's test before it may write a project.
        setup.save_test(Path(setup.first_run_config()["root"]), "fake", True, command)
        return {"fake": {"command": command}}

    def starts(self, is_waiting=False, **ai):
        """NewProjects with the fake AI. Work runs at once, or waits in self.pending."""
        spawn = self.pending.append if is_waiting else (lambda work: work())
        return NewProjects(lanes=self.lanes(**ai), spawn=spawn)

    def begin(self, starts, name="game"):
        return starts.begin(str(self.scratch), name, "A number that should be 42", "fake")

    def committed_files(self, folder):
        result = subprocess.run(
            ["git", "ls-tree", "-r", "--name-only", "HEAD"],
            cwd=folder,
            capture_output=True,
            text=True,
        )
        return result.stdout.split()

    def commit_count(self, folder):
        result = subprocess.run(
            ["git", "rev-list", "--count", "HEAD"], cwd=folder, capture_output=True, text=True
        )
        return int(result.stdout.strip() or 0)


class Starting(WithFakeAI):
    def test_the_ai_writes_a_proposal_and_nothing_runs_before_approval(self):
        marker = self.scratch / "ran.txt"
        starts = self.starts(plan=proposal(MARKER_CODE.format(marker=str(marker))))
        start = self.begin(starts)
        self.assertEqual(start["state"], NEEDS_APPROVAL)
        self.assertIn("checks", start["form"])
        self.assertFalse(marker.exists())
        self.assertEqual(self.commit_count(Path(start["folder"])), 0)

    def test_approving_commits_proves_saves_and_remembers_the_project(self):
        starts = self.starts()
        start = self.begin(starts)
        done = starts.act(start["id"], "approve", start["form"])
        folder = Path(start["folder"])
        self.assertEqual(done["state"], DONE)
        self.assertTrue(set_up_settings_file(folder).is_file())
        self.assertEqual(recent_projects(), [folder])
        contract = project_contract(load_config(folder))
        self.assertEqual(contract["try"], [PYTHON, "-c", "import answer; print(answer.VALUE)"])
        self.assertEqual(sorted(self.committed_files(folder)), ["AGENTS.md", "answer.py"])

    def test_a_failed_proof_leaves_no_settings_and_offers_one_repair(self):
        starts = self.starts(first=41)
        start = self.begin(starts)
        failed = starts.act(start["id"], "approve", start["form"])
        folder = Path(start["folder"])
        self.assertEqual((failed["state"], failed["can_repair"]), (FAILED, True))
        self.assertTrue(failed["output"])
        self.assertFalse(set_up_settings_file(folder).exists())
        self.assertEqual(recent_projects(), [])

    def test_one_repair_is_committed_and_proved(self):
        starts = self.starts(first=41, fixed=ANSWER)
        start = self.begin(starts)
        starts.act(start["id"], "approve", start["form"])
        done = starts.act(start["id"], "repair", {})
        self.assertEqual(done["state"], DONE)
        self.assertEqual(self.commit_count(Path(start["folder"])), 2)

    def test_there_is_no_second_repair(self):
        starts = self.starts(first=41, fixed=40)
        start = self.begin(starts)
        starts.act(start["id"], "approve", start["form"])
        failed = starts.act(start["id"], "repair", {})
        self.assertEqual((failed["state"], failed["can_repair"]), (FAILED, False))
        with self.assertRaises(ProjectError):
            starts.act(start["id"], "repair", {})

    def test_a_repair_that_changes_the_commands_needs_approval_again(self):
        starts = self.starts(first=41, fixed=ANSWER, changes_commands=True)
        start = self.begin(starts)
        starts.act(start["id"], "approve", start["form"])
        repaired = starts.act(start["id"], "repair", {})
        self.assertEqual(repaired["state"], NEEDS_APPROVAL)
        self.assertIn("second check", repaired["form"]["checks"])
        self.assertEqual(starts.act(start["id"], "approve", repaired["form"])["state"], DONE)

    def test_editing_only_the_commands_checks_the_same_commit_again(self):
        starts = self.starts()
        start = self.begin(starts)
        broken = dict(start["form"], checks=join_command([PYTHON, "-c", "raise SystemExit(1)"]))
        self.assertEqual(starts.act(start["id"], "approve", broken)["state"], FAILED)
        self.assertEqual(starts.act(start["id"], "approve", start["form"])["state"], DONE)
        self.assertEqual(self.commit_count(Path(start["folder"])), 1)

    def test_a_second_click_on_approve_is_refused(self):
        starts = self.starts(is_waiting=True)
        start = self.begin(starts)
        self.pending.pop()()  # the AI writes
        start = starts.view(start["id"])
        starts.act(start["id"], "approve", start["form"])
        with self.assertRaises(ProjectError):
            starts.act(start["id"], "approve", start["form"])
        self.pending.pop()()  # the check runs once
        self.assertEqual(starts.view(start["id"])["state"], DONE)
        self.assertEqual(self.commit_count(Path(start["folder"])), 1)

    def test_bad_commands_are_refused_before_anything_runs(self):
        starts = self.starts()
        start = self.begin(starts)
        with self.assertRaises(ProjectError):
            starts.act(start["id"], "approve", dict(start["form"], checks="npm ci && npm test"))
        self.assertEqual(starts.view(start["id"])["state"], NEEDS_APPROVAL)

    def test_a_missing_program_blocks_approval_until_it_is_found(self):
        tools = self.scratch / "tools"
        tools.mkdir()
        program = {
            "name": "Missing tool",
            "program": MISSING_PROGRAM,
            "needed_for": "checks",
            "url": "https://example.com",
        }
        starts = self.starts(plan=proposal(programs=[program]))
        start = self.begin(starts)
        self.assertFalse(start["programs"][0]["is_found"])
        with self.assertRaises(ProjectError) as caught:
            starts.act(start["id"], "approve", start["form"])
        self.assertIn("Missing tool", str(caught.exception))
        add_tool(tools, MISSING_PROGRAM, "print('here')")
        with mock.patch.dict(os.environ, {"PATH": str(tools) + os.pathsep + os.environ["PATH"]}):
            self.assertTrue(starts.act(start["id"], "recheck", {})["programs"][0]["is_found"])
            self.assertEqual(starts.act(start["id"], "approve", start["form"])["state"], DONE)

    def test_no_proposal_lets_the_person_ask_again(self):
        starts = self.starts(writes_proposal=False)
        start = self.begin(starts)
        self.assertEqual(start["state"], NOT_WRITTEN)
        self.assertEqual(starts.act(start["id"], "generate", {})["state"], NOT_WRITTEN)

    def test_cancelling_keeps_the_files_and_forgets_the_start(self):
        starts = self.starts()
        start = self.begin(starts)
        cancelled = starts.act(start["id"], "cancel", {})
        self.assertEqual(cancelled["state"], CANCELLED)
        self.assertTrue((Path(start["folder"]) / "answer.py").is_file())
        self.assertEqual(NewProjects(lanes={}).choices()["starts"], [])

    def test_a_start_cut_off_by_closing_handoff_waits_for_the_person(self):
        start = self.begin(self.starts(is_waiting=True))
        reopened = NewProjects(lanes=self.lanes(), spawn=lambda work: work())
        self.assertEqual(reopened.view(start["id"])["state"], NOT_WRITTEN)
        self.assertEqual(reopened.act(start["id"], "generate", {})["state"], NEEDS_APPROVAL)

    def test_refuses_a_name_already_taken_without_touching_it(self):
        (self.scratch / "game").mkdir()
        (self.scratch / "game" / "mine.txt").write_text("keep", encoding="utf-8")
        with self.assertRaises(ProjectError):
            self.begin(self.starts())
        self.assertEqual((self.scratch / "game" / "mine.txt").read_text(encoding="utf-8"), "keep")
        self.assertFalse((self.scratch / "game" / ".git").exists())

    def test_cancelling_while_it_is_checked_commits_saves_and_remembers_nothing(self):
        starts = self.starts(is_waiting=True)
        start = self.begin(starts)
        self.pending.pop()()  # the AI writes
        start = starts.view(start["id"])
        starts.act(start["id"], "approve", start["form"])
        starts.act(start["id"], "cancel", {})
        self.pending.pop()()  # the check that was already queued
        folder = Path(start["folder"])
        self.assertEqual(starts.view(start["id"])["state"], CANCELLED)
        self.assertEqual(self.commit_count(folder), 0)
        self.assertFalse(set_up_settings_file(folder).exists())
        self.assertEqual(recent_projects(), [])

    def test_cancelling_during_the_proof_saves_and_remembers_nothing(self):
        starts = self.starts()
        start = self.begin(starts)
        real_proof = new_project.prove_checks

        def cancel_midway(folder, contract):
            real_proof(folder, contract)
            starts.act(start["id"], "cancel", {})

        with mock.patch.object(new_project, "prove_checks", cancel_midway):
            finished = starts.act(start["id"], "approve", start["form"])
        self.assertEqual(finished["state"], CANCELLED)
        self.assertFalse(set_up_settings_file(Path(start["folder"])).exists())
        self.assertEqual(recent_projects(), [])

    def test_a_settings_file_written_by_the_ai_is_refused(self):
        for name in ("factory.yaml", "lanes.local.yaml"):
            with self.subTest(name=name):
                starts = self.starts(extra_files={name: "contract:\n  checks: []\nlanes: {}\n"})
                start = self.begin(starts, name=f"game-{name.split('.')[0]}")
                failed = starts.act(start["id"], "approve", start["form"])
                self.assertEqual(failed["state"], FAILED)
                self.assertIn(name, failed["output"])
                self.assertFalse(set_up_settings_file(Path(start["folder"])).exists())

    def test_the_saved_settings_keep_the_programs_and_protect_handoffs_files(self):
        program = {"name": "Python", "program": Path(PYTHON).name, "needed_for": "checks"}
        starts = self.starts(plan=proposal(programs=[program]))
        start = self.begin(starts)
        starts.act(start["id"], "approve", start["form"])
        config = load_config(Path(start["folder"]))
        self.assertEqual([item["name"] for item in config["programs"]], ["Python"])
        protected = project_contract(config)["check_settings"]
        self.assertIn("factory.yaml", protected)
        self.assertIn("lanes.local.yaml", protected)

    def test_a_cancelled_start_is_no_longer_offered(self):
        starts = self.starts()
        start = self.begin(starts)
        starts.act(start["id"], "cancel", {})
        self.assertEqual(starts.choices()["starts"], [])

    def test_an_ai_that_cannot_work_is_refused_before_the_folder_is_made(self):
        signed_out = {"problem": "Not signed in", "problem_detail": "Claude Code isn't signed in."}
        starts = self.starts()
        with (
            mock.patch.object(setup, "tool_view", return_value=signed_out),
            self.assertRaises(ProjectError) as caught,
        ):
            self.begin(starts)
        self.assertIn("isn't signed in", str(caught.exception))
        self.assertFalse((self.scratch / "game").exists())


class GitIdentity(WithFakeAI):
    def setUp(self):
        super().setUp()
        self.global_config = self.scratch / "global.gitconfig"
        self.global_config.write_text("", encoding="utf-8")
        without = {name: "" for name in GIT_IDENTITY}
        isolated = {"GIT_CONFIG_GLOBAL": str(self.global_config), "GIT_CONFIG_NOSYSTEM": "1"}
        patcher = mock.patch.dict(os.environ, without | isolated)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in GIT_IDENTITY:
            os.environ.pop(name)

    def test_asks_for_a_name_and_email_and_keeps_them_in_the_project(self):
        starts = self.starts()
        start = self.begin(starts)
        asked = starts.act(start["id"], "approve", start["form"])
        self.assertEqual(asked["state"], NEEDS_IDENTITY)
        with self.assertRaises(ProjectError):
            starts.act(start["id"], "identity", {"name": "Sam", "email": "not an email"})
        done = starts.act(start["id"], "identity", {"name": "Sam", "email": "sam@example.com"})
        self.assertEqual(done["state"], DONE)
        self.assertEqual(self.global_config.read_text(encoding="utf-8"), "")
        local = subprocess.run(
            ["git", "config", "--local", "user.email"],
            cwd=start["folder"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(local.stdout.strip(), "sam@example.com")


class Pages(WithFakeAI):
    def setUp(self):
        super().setUp()
        switcher = ProjectSwitcher(None)
        switcher._new_projects = NewProjects(lanes=self.lanes(), spawn=lambda work: work())
        self.server = make_server(NoProject(), 0, (), switcher)
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def call(self, method, path, body=None, has_token=True):
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_address[1], timeout=60
        )
        headers = {"Content-Type": "application/json"}
        if has_token:
            headers["X-DF-Token"] = self.server.token
        connection.request(method, path, json.dumps(body) if body is not None else None, headers)
        response = connection.getresponse()
        data = json.loads(response.read())
        connection.close()
        return response.status, data

    def test_the_choices_need_the_token(self):
        self.assertEqual(self.call("GET", "/api/projects/new", has_token=False)[0], 403)
        status, data = self.call("GET", "/api/projects/new")
        self.assertEqual((status, [ai["name"] for ai in data["result"]["ais"]]), (200, ["fake"]))

    def test_a_bad_name_is_answered_with_the_reason(self):
        body = {"parent": str(self.scratch), "name": "CON", "idea": "x", "ai": "fake"}
        status, data = self.call("POST", "/api/projects/new/start", body)
        self.assertEqual(status, 400)
        self.assertIn("Windows keeps the name", data["error"])

    def test_a_start_goes_from_the_idea_to_approval_through_the_page(self):
        body = {"parent": str(self.scratch), "name": "game", "idea": "a number", "ai": "fake"}
        status, data = self.call("POST", "/api/projects/new/start", body)
        self.assertEqual((status, data["result"]["state"]), (200, NEEDS_APPROVAL))
        start = data["result"]
        action = {"id": start["id"], "action": "approve", **start["form"]}
        status, data = self.call("POST", "/api/projects/new/act", action)
        self.assertEqual((status, data["result"]["state"]), (200, DONE))
        self.assertEqual(self.server.exit_code, 0)  # opening it is the page's next step


if __name__ == "__main__":
    unittest.main()
