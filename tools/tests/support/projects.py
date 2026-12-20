"""Git projects and an empty Handoff settings folder, for the tests of opening and setting up
projects."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.factory import projects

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
