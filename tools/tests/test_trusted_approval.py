"""Trusted approval: a person approves the exact commit and check results Handoff shows them, the
approval is refused once anything it covers changed, and only then does main move, on this computer,
to exactly the checked commit. A throwaway git project and a scripted agent: no network.
Run: python -m unittest tools.tests.test_trusted_approval -v
"""
import json
import unittest

from tools.factory import approval
from tools.factory.app_ui.controller import Controller
from tools.factory.config import load_config
from tools.tests.support.repository import BRANCH, WRITE, SavingWorkCase

FEATURE_TESTS = "  - {key: T-2, summary: Tests, difficulty: medium, kind: tests, covers: T-1, files: [tests/t.txt], status: todo}\n"
DEPENDENT = "  - {key: T-3, summary: Next, difficulty: medium, files: [next.txt], depends_on: [T-1], status: todo}\n"
WRITE_TESTS = "import os; os.makedirs('tests', exist_ok=True); open('tests/t.txt', 'w').close()"
CONTRACT_FILE = """contract:
  checks:
    - name: gate
      run: ["git", "-c", "core.whitespace=cr-at-eol", "diff", "--check", "HEAD^", "HEAD"]
"""


class TrustedApproval(SavingWorkCase):
    def setUp(self):
        super().setUp()
        self.set_identity()

    # ---- helpers
    def controller(self, **config) -> Controller:
        return Controller(self.settings | config)

    def record(self, key: str = "T-1") -> approval.Verification:
        found = approval.load(self.project, key)
        self.assertIsNotNone(found, f"no record of what was checked for {key}")
        return found

    def main(self) -> str:
        return self.git("rev-parse", "main").strip()

    def row(self, key: str = "T-1") -> dict:
        return next(row for row in self.controller().board() if row["key"] == key)

    def add_to_main(self, name: str, text: str = "x\n") -> str:
        (self.project / name).write_text(text)
        self.git("add", name)
        self.git("commit", "-q", "-m", f"add {name}")
        return self.main()

    def add_tickets(self, text: str) -> None:
        path = self.project / "tickets.yaml"
        path.write_text(path.read_text() + text)

    # ---- what is recorded when the checks pass
    def test_passing_work_records_the_commit_main_and_each_check(self):
        main_before = self.main()
        self.assertEqual(self.run_agent(WRITE), "review")
        record = self.record()
        self.assertEqual(record.candidate, self.ticket().ready_commit)
        self.assertEqual(record.candidate, self.git("rev-parse", BRANCH).strip())
        self.assertEqual((record.target, record.target_commit), ("main", main_before))
        self.assertEqual([(c.name, c.is_passed) for c in record.checks], [("gate", True)])
        self.assertEqual(record.contract, approval.contract_fingerprint(self.controller()._current_contract()))
        row = self.row()
        self.assertEqual(row["verification"]["id"], record.id)
        self.assertTrue(row["can_merge"])
        self.assertEqual(row["approval_problem"], "")

    def test_failing_work_has_no_record_and_an_old_one_is_dropped(self):
        self.run_agent(WRITE)
        self.assertIsNotNone(approval.load(self.project, "T-1"))
        self.controller().check_again("T-1")
        self.assertEqual(self.run_agent("pass", check=["python", "-c", "raise SystemExit(1)"]), "needs_human")
        self.assertIsNone(approval.load(self.project, "T-1"))
        self.assertEqual(self.ticket().ready_commit, "")

    def test_an_edited_record_is_not_trusted(self):
        self.run_agent(WRITE)
        path = approval.record_path(self.project, "T-1")
        data = json.loads(path.read_text())
        data["checks"].append({"name": "security", "is_passed": True, "summary": "ok"})
        path.write_text(json.dumps(data))
        self.assertIsNone(approval.load(self.project, "T-1"))
        self.assertEqual(self.row()["approval_problem"], approval.NOT_RECORDED)
        self.assertFalse(self.row()["can_merge"])

    # ---- approving merges exactly the checked commit
    def test_approving_moves_main_to_exactly_the_checked_commit(self):
        self.run_agent(WRITE)
        record = self.record()
        self.assertEqual(self.controller().approve("T-1", record.id), record.candidate)
        self.assertEqual(self.main(), record.candidate)
        self.assertEqual((self.project / "feature.txt").read_text(), "work\n")  # the open folder has it too
        ticket = self.ticket()
        self.assertEqual((ticket.status, ticket.merged, ticket.ready_commit), ("done", record.candidate, ""))
        self.assertIsNone(approval.load(self.project, "T-1"))
        with self.assertRaises(ValueError):  # a second click merges nothing
            self.controller().approve("T-1", record.id)

    def test_approving_works_after_a_restart(self):
        self.run_agent(WRITE)
        checked = self.record().id
        fresh = Controller(self.settings)  # nothing kept in memory from the run
        fresh.approve("T-1", checked)
        self.assertEqual(self.ticket().status, "done")

    def test_an_approval_of_an_older_check_is_refused(self):
        self.run_agent(WRITE)
        before = self.main()
        for shown in ("", "0123456789abcdef"):
            with self.assertRaisesRegex(approval.ApprovalRefused, "older check"):
                self.controller().approve("T-1", shown)
        self.assertEqual(self.main(), before)
        self.assertEqual(self.ticket().status, "review")

    # ---- refused once anything changed
    def test_a_branch_that_moved_after_its_checks_is_refused(self):
        self.run_agent(WRITE)
        checked, before = self.record().id, self.main()
        self.git("branch", "-f", BRANCH, "main")
        with self.assertRaisesRegex(approval.ApprovalRefused, "changed after the checks"):
            self.controller().approve("T-1", checked)
        self.assertEqual(self.main(), before)
        self.assertEqual(self.row()["approval_problem"], approval.BRANCH_MOVED)

    def test_new_commits_on_main_make_the_approval_stale(self):
        self.run_agent(WRITE)
        checked = self.record().id
        moved = self.add_to_main("other.txt")
        with self.assertRaisesRegex(approval.ApprovalRefused, "Main has new commits"):
            self.controller().approve("T-1", checked)
        self.assertEqual(self.main(), moved)
        row = self.row()
        self.assertFalse(row["can_merge"])
        self.assertTrue(row["can_check_again"])

    def test_changed_checks_make_the_approval_stale(self):
        (self.project / "factory.yaml").write_text(CONTRACT_FILE)
        self.run_agent(WRITE, contract=load_config(self.project)["contract"])  # as in a real project
        self.assertEqual(self.row()["approval_problem"], "")
        checked, before = self.record().id, self.main()
        (self.project / "factory.yaml").write_text(CONTRACT_FILE.replace("--check", "--stat"))
        with self.assertRaisesRegex(approval.ApprovalRefused, "checks in factory.yaml changed"):
            self.controller().approve("T-1", checked)
        self.assertEqual(self.main(), before)

    def test_unreadable_checks_block_approval(self):
        (self.project / "factory.yaml").write_text(CONTRACT_FILE)
        self.run_agent(WRITE, contract=load_config(self.project)["contract"])
        (self.project / "factory.yaml").write_text("contract:\n  checks:\n    - name: broken\n")
        self.assertIn("can't be read", self.row()["approval_problem"])

    # ---- checking again and rejecting
    def test_checking_again_rebases_on_the_new_main_without_an_agent(self):
        self.run_agent(WRITE)
        moved = self.add_to_main("other.txt")
        self.controller().check_again("T-1")
        self.assertEqual((self.ticket().status, self.ticket().resume_branch), ("todo", BRANCH))
        self.assertEqual(self.run_agent("raise SystemExit('no agent should run')"), "review")
        self.assertEqual(self.coding_runs(), 0)
        record = self.record()
        self.assertEqual(record.target_commit, moved)
        self.controller().approve("T-1", record.id)
        self.assertIn("feature.txt", self.files_on("main"))
        self.assertIn("other.txt", self.files_on("main"))

    def test_rejecting_keeps_the_work_and_leaves_main_alone(self):
        self.run_agent(WRITE)
        before = self.main()
        self.controller().reject("T-1")
        ticket = self.ticket()
        self.assertEqual((ticket.status, ticket.ready_commit), ("needs_human", ""))
        self.assertIn("You rejected this", ticket.note)
        self.assertEqual(self.main(), before)
        self.assertIsNone(approval.load(self.project, "T-1"))
        self.assertEqual(self.row()["can_merge"], False)
        self.assertIn("feature.txt", self.files_on(BRANCH))  # Put back continues from it

    # ---- the person's own folder
    def test_uncommitted_edits_elsewhere_are_kept(self):
        self.run_agent(WRITE)
        (self.project / "readme.txt").write_text("my own edit\n")
        self.controller().approve("T-1", self.record().id)
        self.assertEqual((self.project / "readme.txt").read_text(), "my own edit\n")
        self.assertEqual(self.ticket().status, "done")

    def test_an_uncommitted_edit_the_work_would_overwrite_stops_the_merge(self):
        self.run_agent(WRITE)
        record, before = self.record(), self.main()
        (self.project / "feature.txt").write_text("mine\n")  # untracked on main, added by the work
        with self.assertRaisesRegex(approval.ApprovalRefused, "Main was not changed"):
            self.controller().approve("T-1", record.id)
        self.assertEqual(self.main(), before)
        self.assertEqual((self.project / "feature.txt").read_text(), "mine\n")
        self.assertEqual(self.ticket().status, "review")

    def test_main_is_moved_when_the_folder_is_on_another_branch(self):
        self.run_agent(WRITE)
        self.git("switch", "-q", "-c", "elsewhere")
        record = self.record()
        self.controller().approve("T-1", record.id)
        self.assertEqual(self.main(), record.candidate)
        self.assertEqual(self.git("branch", "--show-current").strip(), "elsewhere")

    def test_a_merge_finished_before_a_crash_only_needs_its_bookkeeping(self):
        self.run_agent(WRITE)
        record = self.record()
        self.git("merge", "-q", "--ff-only", record.candidate)  # main moved, then Handoff stopped
        self.controller().approve("T-1", record.id)
        self.assertEqual((self.ticket().status, self.main()), ("done", record.candidate))

    # ---- a feature and its tests, and tickets that wait for a merge
    def test_a_feature_and_its_tests_are_merged_together(self):
        self.add_tickets(FEATURE_TESTS)
        self.assertEqual(self.run_agent(WRITE), "built")
        self.assertEqual(self.run_agent(WRITE_TESTS, lane="codex"), "review")
        rows = {row["key"]: row for row in self.controller().board()}
        self.assertEqual(rows["T-1"]["approved_with"], "T-2")
        self.assertFalse(rows["T-1"]["can_merge"])
        self.controller().approve("T-2", self.record("T-2").id)
        self.assertEqual([t.status for t in self.queue.tickets()], ["done", "done"])
        self.assertTrue({"feature.txt", "tests/t.txt"} <= set(self.files_on("main")))

    def test_a_merge_lets_tickets_that_depend_on_it_start(self):
        self.add_tickets(DEPENDENT)
        self.run_agent(WRITE)
        board = {row["key"]: row for row in self.controller().board()}
        self.assertIn("waiting for T-1 to merge", board["T-3"]["blocked"])
        self.controller().approve("T-1", self.record().id)
        board = {row["key"]: row for row in self.controller().board()}
        self.assertEqual(board["T-3"]["blocked"], [])


class Records(unittest.TestCase):
    def test_check_results_are_read_from_the_report(self):
        report = "[lint] ok  All checks passed!\n[test] ok  3 passed in 0.1s\nGATES PASSED"
        found = approval.check_results(report)
        self.assertEqual([(c.name, c.is_passed, c.summary) for c in found],
                         [("lint", True, "All checks passed!"), ("test", True, "3 passed in 0.1s")])

    def test_the_fingerprint_changes_with_the_checks(self):
        contract = {"checks": [{"name": "test", "run": ["pytest"]}], "setup": [], "tests": ["tests/*"],
                    "check_settings": [], "error_markers": []}
        changed = {**contract, "checks": [{"name": "test", "run": ["pytest", "-k", "nothing"]}]}
        self.assertNotEqual(approval.contract_fingerprint(contract), approval.contract_fingerprint(changed))

    def test_the_id_covers_everything_shown(self):
        record = approval.Verification(ticket="T-1", branch="b", candidate="c" * 40, target="main",
                                       target_commit="a" * 40, contract="f",
                                       checks=[approval.CheckResult("test", True, "ok")])
        other = approval.Verification(**{**record.to_dict(), "id": "",
                                         "checks": [approval.CheckResult("test", False, "failed")]})
        self.assertNotEqual(record.id, other.id)


if __name__ == "__main__":
    unittest.main()
