"""Nothing leaves the computer before a person approves it. A local bare repository plays GitHub and a
small script plays `gh`: no network, no subscription.
Run: python -m unittest tools.tests.test_approval -v
"""
import os
import unittest
from unittest import mock

from tools.factory import approval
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
        return Controller(self.settings | config)

    def sent(self) -> dict[str, str]:
        """Branch -> commit on the pretend GitHub."""
        rows = [line.split() for line in self.git("ls-remote", "--heads", "origin").splitlines()]
        return {name.removeprefix("refs/heads/"): commit for commit, name in rows}

    def commit_of(self, branch: str) -> str:
        return self.git("rev-parse", branch).strip()

    def checked(self, key: str = "T-1") -> str:
        """The id of the check the page shows for `key`; approving names it."""
        return approval.load(self.project, key).id

    def test_finished_work_waits_for_approval(self):
        self.assertEqual(self.run_agent(WRITE), "review")
        self.assertEqual(list(self.sent()), ["main"])
        self.assertFalse(self.gh_calls.exists())
        self.assertIn("approve it to merge it into main", self.ticket().note)
        self.assertTrue(self.controller().board()[0]["can_send"])

    def test_approving_sends_the_checked_commit_and_opens_a_pull_request(self):
        self.run_agent(WRITE)
        checked = self.checked()
        self.assertEqual(self.controller().send("T-1", checked), PULL_REQUEST)
        self.assertEqual(self.sent()[BRANCH], self.ticket().ready_commit)
        self.assertIn("pr create", self.gh_calls.read_text())
        self.assertEqual(self.ticket().published, PULL_REQUEST)
        self.assertFalse(self.controller().board()[0]["can_send"])
        with self.assertRaises(ValueError):  # a second click does nothing
            self.controller().send("T-1", checked)

    def test_work_that_changed_after_its_checks_is_not_sent(self):
        self.run_agent(WRITE)
        checked = self.checked()
        self.git("branch", "-f", BRANCH, "main")
        with self.assertRaisesRegex(ValueError, "changed after the checks"):
            self.controller().send("T-1", checked)
        self.assertNotIn(BRANCH, self.sent())

    def test_a_failed_push_is_reported_and_can_be_tried_again(self):
        self.run_agent(WRITE)
        remote = self.temporary / "remote.git"
        remote.rename(self.temporary / "gone.git")
        with self.assertRaisesRegex(RuntimeError, "git push failed"):
            self.controller().send("T-1", self.checked())
        (self.temporary / "gone.git").rename(remote)
        self.assertEqual(self.controller().send("T-1", self.checked()), PULL_REQUEST)

    def test_a_ticket_without_finished_work_cannot_be_approved(self):
        self.run_agent("pass")
        with self.assertRaises(ValueError):
            self.controller().send("T-1")

    def test_a_project_kept_on_this_computer_offers_merging_but_no_sending(self):
        self.run_agent(WRITE, remote="local-only")
        row = self.controller(remote="local-only").board()[0]
        self.assertFalse(row["can_send"])
        self.assertTrue(row["can_merge"])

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
        rows = {row["key"]: row["can_send"] for row in self.controller().board()}
        self.assertEqual(rows, {"T-1": False, "T-2": True})
        self.controller().send("T-2", self.checked("T-2"))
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


if __name__ == "__main__":
    unittest.main()
