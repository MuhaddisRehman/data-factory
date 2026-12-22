"""Approving finished work in a project kept on this computer: exactly the commit that passed its
checks becomes the project's main, as a fast-forward, and nothing else.
Run: python -m unittest tools.tests.test_local_approval -v
"""
import unittest

from tools.factory.app_ui.controller import Controller
from tools.tests.support.repository import BRANCH, WRITE, SavingWorkCase

LOCAL = "local-only"
TESTS_TICKET = (
    "  - {key: T-2, summary: Tests, difficulty: medium, kind: tests, covers: T-1,"
    " files: [tests/t.txt], status: todo}\n"
)
WRITE_TESTS = "import os; os.makedirs('tests', exist_ok=True); open('tests/t.txt', 'w').write('t')"


class LocalApproval(SavingWorkCase):
    def setUp(self):
        super().setUp()
        self.set_identity()

    def controller(self) -> Controller:
        return Controller({"root": str(self.project), "queue": "yaml", "lanes": {}, "remote": LOCAL,
                           "main_branch": "main"})

    def head(self, ref: str = "main") -> str:
        return self.git("rev-parse", ref).strip()

    def test_adds_exactly_the_checked_commit_to_main_and_the_folder(self):
        self.assertEqual(self.run_agent(WRITE, remote=LOCAL), "review")
        ready = self.ticket().ready_commit
        result = self.controller().approve("T-1")
        self.assertEqual(result, "Added to main on this computer")
        self.assertEqual(self.head(), ready)
        self.assertEqual((self.project / "feature.txt").read_text(), "work\n")
        self.assertEqual((self.ticket().status, self.ticket().published), ("done", result))
        with self.assertRaises(ValueError):  # a second click does nothing
            self.controller().approve("T-1")

    def test_work_that_changed_after_its_checks_is_not_added(self):
        self.run_agent(WRITE, remote=LOCAL)
        before = self.head()
        self.git("branch", "-f", BRANCH, "main")
        with self.assertRaisesRegex(RuntimeError, "changed after its checks"):
            self.controller().approve("T-1")
        self.assertEqual(self.head(), before)

    def test_work_begun_on_an_older_main_is_redone_instead(self):
        self.run_agent(WRITE, remote=LOCAL)
        (self.project / "other.txt").write_text("other\n")
        self.git("add", "other.txt")
        self.git("commit", "-q", "-m", "someone else")
        moved = self.head()
        with self.assertRaisesRegex(RuntimeError, "changed after this work began"):
            self.controller().approve("T-1")
        self.assertEqual(self.head(), moved)
        self.controller().retry("T-1")
        ticket = self.ticket()
        self.assertEqual(
            (ticket.status, ticket.ready_commit, ticket.resume_branch), ("todo", "", "")
        )

    def test_a_folder_with_unsaved_changes_is_left_alone(self):
        self.run_agent(WRITE, remote=LOCAL)
        before = self.head()
        (self.project / "readme.txt").write_text("edited by hand\n")
        with self.assertRaisesRegex(RuntimeError, "aren't saved in Git"):
            self.controller().approve("T-1")
        self.assertEqual(self.head(), before)
        self.assertEqual((self.project / "readme.txt").read_text(), "edited by hand\n")
        self.assertEqual(self.ticket().status, "review")

    def test_new_files_the_person_made_do_not_block_it(self):
        self.run_agent(WRITE, remote=LOCAL)
        (self.project / "notes.txt").write_text("mine\n")
        self.controller().approve("T-1")
        self.assertEqual(self.head(), self.ticket().ready_commit)
        self.assertEqual((self.project / "notes.txt").read_text(), "mine\n")

    def test_with_another_branch_open_only_main_moves(self):
        self.run_agent(WRITE, remote=LOCAL)
        self.git("switch", "-q", "-c", "mine")
        self.controller().approve("T-1")
        self.assertEqual(self.head(), self.ticket().ready_commit)
        self.assertEqual(self.git("branch", "--show-current").strip(), "mine")
        self.assertFalse((self.project / "feature.txt").exists())

    def test_a_feature_and_its_tests_are_added_together(self):
        path = self.project / "tickets.yaml"
        path.write_text(path.read_text() + TESTS_TICKET)
        self.assertEqual(self.run_agent(WRITE, remote=LOCAL), "built")
        self.assertEqual(self.run_agent(WRITE_TESTS, lane="codex", remote=LOCAL), "review")
        rows = {row["key"]: row["can_approve"] for row in self.controller().board()}
        self.assertEqual(rows, {"T-1": False, "T-2": True})
        self.controller().approve("T-2")
        self.assertTrue((self.project / "feature.txt").is_file())
        self.assertTrue((self.project / "tests" / "t.txt").is_file())
        self.assertEqual([t.status for t in self.queue.tickets()], ["done", "done"])

    def test_redoing_a_tested_feature_puts_both_back(self):
        path = self.project / "tickets.yaml"
        path.write_text(path.read_text() + TESTS_TICKET)
        self.run_agent(WRITE, remote=LOCAL)
        self.run_agent(WRITE_TESTS, lane="codex", remote=LOCAL)
        self.controller().retry("T-2")
        self.assertEqual([t.status for t in self.queue.tickets()], ["todo", "todo"])


if __name__ == "__main__":
    unittest.main()
