"""Nothing leaves the computer before a person approves it. A local bare repository plays GitHub and a
small script plays `gh`: no network, no subscription.
Run: python -m unittest tools.tests.test_approval -v
"""
import os
import unittest
from unittest import mock

from tools.factory.engine import LOCAL_APPROVAL_PREFIX

from tools.factory.app_ui.controller import Controller
from tools.tests.fake_tools import add_tool
from tools.tests.support.repository import BRANCH, LIMIT, WRITE, SavingWorkCase

PULL_REQUEST = "https://example.com/pull/1"
TESTS_TICKET = "  - {key: T-2, summary: Tests, difficulty: medium, kind: tests, covers: T-1, files: [tests/t.txt], status: todo}\n"


class Approval(SavingWorkCase):
    def setUp(self):
        super().setUp()
        self.set_identity()
        self.add_remote()
        tools = self.temporary / "bin"
        tools.mkdir()
        self.gh_calls = self.temporary / "gh-calls.txt"
        add_tool(tools, "gh", f"import sys; open({str(self.gh_calls)!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
                              f"print({PULL_REQUEST!r})")
        patcher = mock.patch.dict(os.environ, {"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def controller(self, **config) -> Controller:
        return Controller({"root": str(self.project), "queue": "yaml", "lanes": {}} | config)

    def sent(self) -> dict[str, str]:
        """Branch -> commit on the pretend GitHub."""
        rows = [line.split() for line in self.git("ls-remote", "--heads", "origin").splitlines()]
        return {name.removeprefix("refs/heads/"): commit for commit, name in rows}

    def commit_of(self, branch: str) -> str:
        return self.git("rev-parse", branch).strip()

    def test_finished_work_waits_for_approval(self):
        self.assertEqual(self.run_agent(WRITE), "review")
        self.assertEqual(list(self.sent()), ["main"])
        self.assertFalse(self.gh_calls.exists())
        self.assertIn("approve it to send it", self.ticket().note)
        self.assertTrue(self.controller().board()[0]["can_approve"])

    def test_approving_sends_the_checked_commit_and_opens_a_pull_request(self):
        self.run_agent(WRITE)
        self.assertEqual(self.controller().approve("T-1"), PULL_REQUEST)
        self.assertEqual(self.sent()[BRANCH], self.ticket().ready_commit)
        self.assertIn("pr create", self.gh_calls.read_text())
        self.assertEqual(self.ticket().published, PULL_REQUEST)
        self.assertFalse(self.controller().board()[0]["can_approve"])
        with self.assertRaises(ValueError):  # a second click does nothing
            self.controller().approve("T-1")

    def test_work_that_changed_after_its_checks_is_not_sent(self):
        self.run_agent(WRITE)
        self.git("branch", "-f", BRANCH, "main")
        with self.assertRaisesRegex(RuntimeError, "changed after its checks"):
            self.controller().approve("T-1")
        self.assertNotIn(BRANCH, self.sent())

    def test_a_failed_push_is_reported_and_can_be_tried_again(self):
        self.run_agent(WRITE)
        remote = self.temporary / "remote.git"
        remote.rename(self.temporary / "gone.git")
        with self.assertRaisesRegex(RuntimeError, "git push failed"):
            self.controller().approve("T-1")
        (self.temporary / "gone.git").rename(remote)
        self.assertEqual(self.controller().approve("T-1"), PULL_REQUEST)

    def test_a_ticket_without_finished_work_cannot_be_approved(self):
        self.run_agent("pass")
        with self.assertRaises(ValueError):
            self.controller().approve("T-1")

    def test_a_project_kept_on_this_computer_sends_nothing_when_approved(self):
        self.run_agent(WRITE, remote="local-only")
        row = self.controller(remote="local-only").board()[0]
        self.assertTrue(row["can_approve"])
        self.assertTrue(row["approves_locally"])
        before = self.sent()
        self.controller(remote="local-only").approve("T-1")
        self.assertEqual(self.sent(), before)  # GitHub still has only the old main
        self.assertFalse(self.gh_calls.exists())
        self.assertEqual(self.commit_of("main"), self.ticket().ready_commit)

    def test_a_project_with_a_remote_still_sends_instead(self):
        self.run_agent(WRITE)
        self.assertFalse(self.controller().board()[0]["approves_locally"])

    def test_unfinished_work_after_a_limit_is_not_sent(self):
        self.assertEqual(self.run_agent(f"{WRITE}; {LIMIT}"), "quota")
        self.assertEqual(list(self.sent()), ["main"])
        self.assertEqual(self.run_agent("open('more.txt', 'w').close()", lane="codex"), "review")
        self.assertIn("feature.txt", self.files_on("agent/codex/T-1-impl"))

    def test_a_feature_and_its_tests_are_built_locally_and_sent_together(self):
        path = self.project / "tickets.yaml"
        path.write_text(path.read_text() + TESTS_TICKET)
        self.assertEqual(self.run_agent(WRITE), "built")
        self.assertEqual(self.run_agent("import os; os.makedirs('tests', exist_ok=True); open('tests/t.txt', 'w').close()", lane="codex"), "review")
        self.assertEqual(list(self.sent()), ["main"])
        rows = {row["key"]: row["can_approve"] for row in self.controller().board()}
        self.assertEqual(rows, {"T-1": False, "T-2": True})
        self.controller().approve("T-2")
        self.assertEqual(self.sent()["agent/codex/T-2-tests"], self.commit_of("agent/codex/T-2-tests"))
        self.assertEqual([t.published for t in self.queue.tickets()], [PULL_REQUEST] * 2)

    def test_an_agent_cannot_push_by_itself(self):
        script = (f"{WRITE}; import subprocess, sys; r = subprocess.run(['git', 'push', 'origin', 'HEAD:sneaky']); "
                  "open('pushed.txt' if r.returncode == 0 else 'blocked.txt', 'w').close()")
        self.assertEqual(self.run_agent(script), "review")
        self.assertEqual(list(self.sent()), ["main"])
        self.assertIn("blocked.txt", self.files_on(BRANCH))

    def test_a_team_can_choose_to_send_work_early(self):
        self.assertEqual(self.run_agent(WRITE, push_before_approval=True), "review")
        self.assertEqual(self.sent()[BRANCH], self.commit_of(BRANCH))
        self.assertEqual(self.ticket().published, PULL_REQUEST)

    def test_work_waiting_for_approval_counts_towards_the_brake(self):
        path = self.project / "tickets.yaml"
        path.write_text(path.read_text() + "  - {key: T-3, summary: More, difficulty: medium, files: [c.txt], status: todo}\n")
        with mock.patch("tools.factory.engine.Dispatcher.open_agent_prs", return_value=0):
            self.assertEqual(self.run_agent(WRITE, max_open_agent_prs=1), "review")
            self.assertEqual(self.run_agent(WRITE, max_open_agent_prs=1), "pr-cap")


class LocalApproval(SavingWorkCase):
    """A project kept on this computer: approving adds exactly the checked commit to main, as a
    fast-forward, and nothing else."""

    def setUp(self):
        super().setUp()
        self.set_identity()
        tools = self.temporary / "bin"
        tools.mkdir()
        self.gh_calls = self.temporary / "gh-calls.txt"
        add_tool(tools, "gh", f"open({str(self.gh_calls)!r}, 'a').write('called')")
        patcher = mock.patch.dict(os.environ, {"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.start = self.git("rev-parse", "main").strip()

    def controller(self) -> Controller:
        return Controller({"root": str(self.project), "queue": "yaml", "lanes": {}, "remote": "local-only"})

    def finish(self, script: str = WRITE) -> str:
        self.assertEqual(self.run_agent(script, remote="local-only"), "review")
        self.assertIn("Approve it to add it to your project", self.ticket().note)
        return self.ticket().ready_commit

    def main(self) -> str:
        return self.git("rev-parse", "main").strip()

    def test_approving_adds_the_checked_commit_to_main_and_the_folder(self):
        checked = self.finish()
        row = self.controller().board()[0]
        self.assertTrue(row["can_approve"] and row["approves_locally"])
        result = self.controller().approve("T-1")
        self.assertTrue(result.startswith(LOCAL_APPROVAL_PREFIX))
        self.assertEqual(self.main(), checked)
        self.assertTrue((self.project / "feature.txt").is_file())  # the person sees it in their folder
        self.assertEqual(self.ticket().status, "done")
        row = self.controller().board()[0]
        self.assertFalse(row["can_approve"])
        self.assertTrue(row["is_added_locally"])
        self.assertFalse(self.gh_calls.exists())
        with self.assertRaises(ValueError):
            self.controller().approve("T-1")

    def test_a_folder_with_unsaved_changes_is_left_alone(self):
        self.finish()
        (self.project / "readme.txt").write_text("edited by the person\n")
        with self.assertRaisesRegex(RuntimeError, "changes that aren't saved"):
            self.controller().approve("T-1")
        self.assertEqual(self.main(), self.start)
        self.assertEqual((self.project / "readme.txt").read_text(), "edited by the person\n")
        self.assertTrue(self.controller().board()[0]["can_approve"])  # it can be approved later

    def test_new_files_the_person_made_do_not_block_it(self):
        checked = self.finish()
        (self.project / "notes.txt").write_text("mine\n")
        self.controller().approve("T-1")
        self.assertEqual(self.main(), checked)
        self.assertEqual((self.project / "notes.txt").read_text(), "mine\n")

    def test_main_that_moved_since_the_work_began_is_refused(self):
        self.finish()
        (self.project / "other.txt").write_text("x\n")
        self.git("add", "other.txt")
        self.git("commit", "-q", "-m", "the person's own change")
        moved = self.main()
        with self.assertRaisesRegex(RuntimeError, "changed after this work began"):
            self.controller().approve("T-1")
        self.assertEqual(self.main(), moved)

    def test_a_branch_that_moved_after_its_checks_is_refused(self):
        self.finish()
        self.git("branch", "-f", BRANCH, "main")
        with self.assertRaisesRegex(RuntimeError, "changed after its checks"):
            self.controller().approve("T-1")
        self.assertEqual(self.main(), self.start)

    def test_with_another_branch_open_only_main_moves(self):
        checked = self.finish()
        self.git("switch", "-q", "-c", "my-experiment", self.start)
        self.controller().approve("T-1")
        self.assertEqual(self.main(), checked)
        self.assertEqual(self.git("branch", "--show-current").strip(), "my-experiment")
        self.assertFalse((self.project / "feature.txt").exists())  # their open branch is untouched

    def test_it_waits_while_the_factory_runs(self):
        self.finish()
        with mock.patch.object(Controller, "is_running", new_callable=mock.PropertyMock, return_value=True):
            with self.assertRaisesRegex(ValueError, "Press Stop first"):
                self.controller().approve("T-1")
        self.assertEqual(self.main(), self.start)

    def test_approving_the_tests_adds_the_feature_they_cover_too(self):
        path = self.project / "tickets.yaml"
        path.write_text(path.read_text() + TESTS_TICKET)
        self.assertEqual(self.run_agent(WRITE, remote="local-only"), "built")
        tests = "import os; os.makedirs('tests', exist_ok=True); open('tests/t.txt', 'w').close()"
        self.assertEqual(self.run_agent(tests, lane="codex", remote="local-only"), "review")
        rows = {row["key"]: row["can_approve"] for row in self.controller().board()}
        self.assertEqual(rows, {"T-1": False, "T-2": True})
        self.controller().approve("T-2")
        self.assertEqual(self.main(), self.commit_of_branch("agent/codex/T-2-tests"))
        self.assertTrue((self.project / "feature.txt").is_file())
        self.assertTrue((self.project / "tests" / "t.txt").is_file())
        self.assertEqual([t.status for t in self.queue.tickets()], ["done", "done"])

    def commit_of_branch(self, branch: str) -> str:
        return self.git("rev-parse", branch).strip()


if __name__ == "__main__":
    unittest.main()
