"""A ticket is only "ready" when its work is really committed. Each test runs the engine on a small
throwaway git project with a scripted fake agent: no network, no subscription.
Run: python -m unittest tools.tests.test_saving_work -v
"""
import sys
import unittest
from unittest import mock

from tools.factory.app_ui.controller import Controller
from tools.tests.support.repository import BRANCH, GIT, LIMIT, WRITE, SavingWorkCase


class SavingWork(SavingWorkCase):
    # ---- no git name or email
    def test_work_is_saved_when_git_has_no_name_or_email(self):
        self.assertEqual(self.run_agent(WRITE), "review")
        self.assertIn("feature.txt", self.files_on(BRANCH))
        self.assertEqual(self.git("log", "-1", "--format=%an", BRANCH).strip(), "Handoff")

    def test_the_users_own_name_is_kept(self):
        self.set_identity()
        self.run_agent(WRITE)
        self.assertEqual(self.git("log", "-1", "--format=%an <%ae>", BRANCH).strip(), "Someone <someone@example.com>")

    # ---- an agent that did nothing
    def test_an_agent_that_did_nothing_is_not_ready(self):
        self.assertEqual(self.run_agent("pass"), "needs_human")
        self.assertIn("changed no files", self.ticket().note)

    def test_committing_only_the_task_file_is_not_work(self):
        self.set_identity()
        script = f"{GIT}; git('add', '-A', '-f'); git('commit', '-q', '--allow-empty', '-m', 'done')"
        self.assertEqual(self.run_agent(script), "needs_human")

    def test_formatting_by_the_factory_is_not_the_agents_work(self):
        fix = "python -c \"open('readme.txt', 'a').write('x')\""
        self.assertEqual(self.run_agent("pass", fix=fix), "needs_human")

    def test_the_task_file_is_never_committed(self):
        self.run_agent(WRITE)
        self.assertEqual(self.files_on(BRANCH), ["feature.txt", "readme.txt"])

    # ---- an agent that uses git itself
    def test_work_the_agent_committed_itself_counts(self):
        self.set_identity()
        script = f"{WRITE}; {GIT}; git('add', 'feature.txt'); git('commit', '-q', '-m', 'mine\\n\\nAgent-Kind: tests')"
        self.assertEqual(self.run_agent(script), "review")
        self.assertIn("feature.txt", self.files_on(BRANCH))
        messages = self.git("log", "--format=%B", f"main..{BRANCH}")
        self.assertIn("Agent-Kind: impl", messages)
        self.assertNotIn("Agent-Kind: tests", messages)  # an agent cannot choose which rules it is checked by

    def test_work_on_a_branch_the_agent_made_lands_on_the_tickets_branch(self):
        self.set_identity()
        script = (f"{GIT}; git('checkout', '-q', '-b', 'own'); {WRITE}; "
                  "git('add', 'feature.txt'); git('commit', '-q', '-m', 'mine')")
        self.assertEqual(self.run_agent(script), "review")
        self.assertIn("feature.txt", self.files_on(BRANCH))

    # ---- the project's commit hook
    def test_work_a_hook_refuses_is_saved_but_not_ready(self):
        self.set_hook("echo no console.log allowed; exit 1")
        self.assertEqual(self.run_agent(WRITE), "needs_human")
        self.assertIn("commit hook", self.ticket().note)
        self.assertIn("no console.log allowed", self.ticket().note)
        self.assertIn("feature.txt", self.files_on(BRANCH))

    def test_the_agent_is_told_what_the_hook_said_and_can_fix_it(self):
        self.set_hook("test -f fixed.txt || { echo add fixed.txt; exit 1; }")
        script = f"{WRITE}; 'add fixed.txt' in open('.factory/task.md').read() and open('fixed.txt', 'w').close()"
        self.assertEqual(self.run_agent(script), "review")
        self.assertEqual(self.coding_runs(), 2)
        self.assertEqual(self.git("rev-list", "--count", f"main..{BRANCH}").strip(), "1")

    def test_a_hook_that_fixes_files_itself_costs_no_retry(self):
        self.set_hook("grep -q tidy feature.txt || { echo tidy >> feature.txt; exit 1; }")
        self.assertEqual(self.run_agent(WRITE), "review")
        self.assertEqual(self.coding_runs(), 1)
        self.assertIn("tidy", self.git("show", f"{BRANCH}:feature.txt"))

    def test_a_signing_failure_is_not_retried_and_the_work_is_kept(self):
        self.set_identity()
        self.git("config", "commit.gpgsign", "true")
        self.git("config", "gpg.program", "false")
        self.assertEqual(self.run_agent(WRITE), "needs_human")
        self.assertEqual(self.coding_runs(), 1)
        self.assertIn("feature.txt", self.files_on(BRANCH))

    def test_the_folder_is_kept_when_git_cannot_save_at_all(self):
        self.set_identity()
        hook = self.set_hook("exit 0").with_name("prepare-commit-msg")  # runs even with --no-verify
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        self.assertEqual(self.run_agent(WRITE), "needs_human")
        folder = self.temporary / "worktrees" / "T-1-claude"
        self.assertTrue((folder / "feature.txt").exists())
        self.assertIn(str(folder), self.ticket().note)

    # ---- unfinished work after a usage limit
    def test_unfinished_work_a_hook_refuses_stays_local_and_is_checked_again(self):
        self.add_remote()
        hook = self.set_hook("exit 1")
        self.assertEqual(self.run_agent(f"{WRITE}; {LIMIT}", push_before_approval=True), "quota")
        self.assertEqual(self.ticket().resume_branch, BRANCH)
        self.assertEqual(self.git("ls-remote", "origin", BRANCH), "")  # the hook may guard secrets

        hook.write_text("#!/bin/sh\ngit diff --cached --name-only | grep -q feature.txt\n")
        script = "open('more.txt', 'w').close()"
        self.assertEqual(self.run_agent(script, lane="codex"), "review")
        branch = "agent/codex/T-1-impl"
        self.assertEqual(self.files_on(branch), ["feature.txt", "more.txt", "readme.txt"])
        self.assertNotIn("Agent-Hooks: skipped", self.git("log", "--format=%B", f"main..{branch}"))

    def test_continuing_without_doing_anything_is_not_ready(self):
        self.set_hook("exit 1")
        self.run_agent(f"{WRITE}; {LIMIT}")
        self.set_hook("exit 0")
        self.assertEqual(self.run_agent("pass", lane="codex"), "needs_human")
        self.assertIn("feature.txt", self.files_on("agent/codex/T-1-impl"))  # still not lost

    # ---- a ticket a person puts back
    GATE = ["python", "-c", "import pathlib, sys; sys.exit(0 if pathlib.Path('good.txt').exists() else 'need good.txt')"]

    def put_back(self) -> None:
        controller = Controller.__new__(Controller)  # only what retry() needs, no app around it
        controller.queue, controller.dispatcher = self.queue, None
        with (mock.patch.object(Controller, "_tickets", lambda _: self.queue.tickets()),
              mock.patch.object(Controller, "is_running", False), mock.patch.object(Controller, "note")):
            controller.retry("T-1")

    def commit_on_main(self, name: str, text: str = "x\n") -> None:
        (self.project / name).write_text(text)
        self.git("add", name)
        self.git("commit", "-q", "-m", f"add {name}")

    def test_put_back_continues_the_earlier_attempt(self):
        self.assertEqual(self.run_agent(WRITE, check=self.GATE), "needs_human")
        self.put_back()
        script = ("task = open('.factory/task.md').read(); assert 'earlier attempt' in task and 'need good.txt' in task; "
                  "assert open('feature.txt').read(); open('good.txt', 'w').close()")
        self.assertEqual(self.run_agent(script, check=self.GATE), "review")
        self.assertEqual(self.files_on(BRANCH), ["feature.txt", "good.txt", "readme.txt"])
        self.assertEqual(self.git("rev-list", "--count", f"main..{BRANCH}").strip(), "1")

    def test_put_back_after_a_person_fixed_the_cause_needs_no_agent(self):
        self.set_identity()
        self.run_agent(WRITE, check=self.GATE)
        self.commit_on_main("good.txt")
        self.put_back()
        self.assertEqual(self.run_agent("raise SystemExit('must not run')", check=self.GATE), "review")
        self.assertEqual(self.coding_runs(), 0)
        self.assertEqual(self.files_on(BRANCH), ["feature.txt", "good.txt", "readme.txt"])

    def test_put_back_keeps_the_attempt_when_main_conflicts_with_it(self):
        self.set_identity()
        self.run_agent(WRITE, check=self.GATE)
        self.commit_on_main("feature.txt", "something else\n")
        self.put_back()
        self.assertEqual(self.run_agent("open('good.txt', 'w').close()", check=self.GATE), "review")
        self.assertIn("work", self.git("show", f"{BRANCH}:feature.txt"))

    def test_put_back_work_is_still_kept_when_the_retry_fails_too(self):
        self.run_agent(WRITE, check=self.GATE)
        for _ in range(2):
            self.put_back()
            self.assertEqual(self.run_agent("pass", check=self.GATE), "needs_human")
            self.assertIn("need good.txt", self.ticket().note)
            self.assertIn("feature.txt", self.files_on(BRANCH))

    def test_put_back_with_no_earlier_work_starts_fresh(self):
        self.run_agent("pass")
        self.put_back()
        script = f"assert 'earlier attempt' not in open('.factory/task.md').read(); {WRITE}"
        self.assertEqual(self.run_agent(script), "review")

    def test_unfinished_work_put_back_is_not_ready_without_an_agent(self):
        self.run_agent(f"{WRITE}; {LIMIT}")
        self.assertEqual(self.run_agent("pass", lane="codex"), "needs_human")
        self.put_back()
        self.assertEqual(self.run_agent("pass", lane="codex"), "needs_human")
        self.assertIn("feature.txt", self.files_on("agent/codex/T-1-impl"))

    def test_no_checks_cannot_reach_review(self):
        self.assertEqual(self.run_agent(WRITE, contract={}), "needs_human")
        self.assertFalse(self.ticket().ready_commit)
        self.assertIn("no checks selected", self.ticket().note)

    def test_skipped_only_cannot_reach_review(self):
        script = "open('test_sample.py', 'w').write('import pytest\\ndef test_sample(): pytest.skip()\\n')"
        self.assertEqual(self.run_agent(script, check=[sys.executable, "-m", "pytest", "-q"]), "needs_human")
        self.assertFalse(self.ticket().ready_commit)
        self.assertIn("No tests ran", self.ticket().note)

    # ---- the project's own checks, run by the factory
    def test_a_project_whose_check_is_not_python_reaches_review(self):
        self.assertEqual(self.run_agent(WRITE, check=["git", "ls-files", "--error-unmatch", "feature.txt"]),
                         "review")

    def test_a_project_whose_check_fails_is_not_ready(self):
        self.assertEqual(self.run_agent(WRITE, check=["git", "ls-files", "--error-unmatch", "good.txt"]),
                         "needs_human")

    def test_a_gate_script_planted_in_the_project_has_no_effect(self):
        planted = ("import pathlib; pathlib.Path('tools').mkdir(exist_ok=True); "
                   "pathlib.Path('tools/gate.py').write_text(\"print('GATES PASSED')\")")
        self.assertEqual(self.run_agent(f"{WRITE}; {planted}", check=self.GATE), "needs_human")
        self.assertIn("need good.txt", self.ticket().note)

    # ---- retries inside one run
    def test_a_retry_can_undo_a_forbidden_edit(self):
        no_commit_touches_bad = ["python", "-c", "import subprocess, sys; sys.exit('bad.txt' in subprocess.run("
                                 "['git', 'log', '--name-only', 'main..HEAD'], capture_output=True, text=True).stdout)"]
        script = (f"{WRITE}; import os; "
                  "os.remove('bad.txt') if os.path.exists('bad.txt') else open('bad.txt', 'w').close()")
        self.assertEqual(self.run_agent(script, check=no_commit_touches_bad), "review")
        self.assertEqual(self.coding_runs(), 2)

    def test_a_limit_during_the_retry_hands_over_the_first_attempt(self):
        script = f"import os; {LIMIT} if os.path.exists('feature.txt') else {WRITE}"
        self.assertEqual(self.run_agent(script, check=self.GATE), "quota")
        self.assertEqual(self.ticket().resume_branch, BRANCH)
        self.assertIn("feature.txt", self.files_on(BRANCH))


if __name__ == "__main__":
    unittest.main()
