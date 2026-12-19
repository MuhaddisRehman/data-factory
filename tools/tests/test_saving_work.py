"""A ticket is only "ready" when its work is really committed. Each test runs the engine on a small
throwaway git project with a scripted fake agent: no network, no subscription.
Run: python -m unittest tools.tests.test_saving_work -v
"""
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory.app_ui.controller import Controller  # noqa: E402
from tools.factory.engine import Dispatcher  # noqa: E402
from tools.factory.queues import YamlQueue  # noqa: E402

TICKETS = textwrap.dedent("""
    tickets:
      - {key: T-1, summary: Add a feature, difficulty: medium, kind: impl, files: [feature.txt], status: todo}
""")
BRANCH = "agent/claude/T-1-impl"
WRITE = "open('feature.txt', 'a').write('work\\n')"
LIMIT = "print('usage limit')"
GIT = "import subprocess; git = lambda *a: subprocess.run(['git', *a], check=True)"


class SavingWorkCase(unittest.TestCase):
    """A throwaway project with one ticket, and a fake agent to work on it."""

    def setUp(self):
        self.temporary = Path(tempfile.mkdtemp()).resolve()  # Windows hands out short names (RUNNER~1)
        self.addCleanup(shutil.rmtree, self.temporary, ignore_errors=True)
        home = self.temporary / "home"
        home.mkdir()
        # no name or email from the machine; useConfigOnly stops git guessing them from the host name
        (home / ".gitconfig").write_text("[user]\n\tuseConfigOnly = true\n")
        environment = {key: value for key, value in os.environ.items() if not key.startswith(("GIT_", "EMAIL"))}
        environment |= {"HOME": str(home), "XDG_CONFIG_HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1"}
        patcher = mock.patch.dict(os.environ, environment, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.project = self.temporary / "project"
        self.project.mkdir()
        (self.project / "readme.txt").write_text("hello\n")
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init")
        (self.project / "tickets.yaml").write_text(TICKETS)  # .factory/ is not git-ignored here
        self.queue = YamlQueue(self.project / "tickets.yaml")

    def git(self, *arguments: str) -> str:
        return subprocess.run(["git", *arguments], cwd=self.project, check=True, capture_output=True, text=True).stdout

    def set_identity(self) -> None:
        self.git("config", "user.name", "Someone")
        self.git("config", "user.email", "someone@example.com")

    def set_hook(self, script: str) -> Path:
        hook = self.project / ".git" / "hooks" / "pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f"#!/bin/sh\n{script}\n")
        hook.chmod(0o755)
        return hook

    def run_agent(self, script: str, fix: str = "", lane: str = "claude", check: list[str] | None = None,
                  **config) -> str:
        """One ticket, worked on by an agent that runs `script` on every attempt. `check` is the
        project's one check (default: check the committed diff)."""
        self.log: list[str] = []
        checks = [{"name": "format", "run": ["python", "-c", "pass"], "fix": fix}] if fix else []
        checks.append({"name": "gate", "run": check or ["git", "-c", "core.whitespace=cr-at-eol", "diff", "--check", "HEAD^", "HEAD"]})
        settings = {
            "root": str(self.project), "worker": "me", "queue": "yaml", "worktrees_dir": "../worktrees",
            "max_attempts": 2, "main_branch": "main", "contract": {"checks": checks},
            "lanes": {lane: {"enabled": True, "takes": ["medium"], "limit_patterns": ["usage limit"],
                             "command": [sys.executable, "-c", script]}},
        } | config
        return Dispatcher(settings, self.queue, log=self.log.append, claim_jitter=0).step(lane)

    def files_on(self, branch: str) -> list[str]:
        return self.git("ls-tree", "-r", "--name-only", branch).split()

    def coding_runs(self) -> int:
        return sum(line.endswith(": coding") for line in self.log)

    def ticket(self):
        return self.queue.tickets()[0]

    def add_remote(self) -> None:
        remote = self.temporary / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
        self.git("remote", "add", "origin", str(remote))
        self.git("push", "-q", "origin", "main")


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
