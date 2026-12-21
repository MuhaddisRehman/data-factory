"""A throwaway git project with one ticket, and a scripted fake agent to work on it.
No network, no subscription.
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

from tools.factory.engine import Dispatcher
from tools.factory.queues import YamlQueue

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
        self.settings = settings  # what an app opened on this project afterwards uses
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
