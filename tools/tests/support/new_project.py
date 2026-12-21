"""A fake AI that writes a new project's first version and fixes it, for the tests of starting
projects and of getting ready (test_new_project, test_onboarding)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

from tools.factory import setup
from tools.factory.new_project import PROPOSAL_VERSION, NewProjects
from tools.tests.support.projects import GIT_IDENTITY, WithSettingsFolder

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
