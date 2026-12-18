"""Fake command-line programs for the tests, written in Python so they also work on Windows."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def add_tool(folder: Path, name: str, source: str) -> None:
    """Puts a program called `name` in `folder` that runs this Python source."""
    if os.name == "nt":  # Windows finds programs by extension, as it does npm's own .cmd files
        script = folder / f"{name}-fake.py"
        script.write_text(source, encoding="utf-8")
        (folder / f"{name}.cmd").write_text(f'@"{sys.executable}" "{script}" %*\n', encoding="utf-8")
        return
    path = folder / name
    path.write_text(f"#!{sys.executable}\n{source}", encoding="utf-8")
    path.chmod(0o755)


def path_with_only(folder: Path) -> str:
    """A PATH that holds the fakes and git, and none of the real AI tools."""
    if os.name == "nt":
        git = shutil.which("git")
        assert git is not None
        return os.pathsep.join([str(folder), str(Path(git).parent), os.path.join(os.environ["SYSTEMROOT"], "System32")])
    for program in ("git", "env", "sh"):
        real = shutil.which(program)
        if real and not (folder / program).exists():
            (folder / program).symlink_to(real)
    return str(folder)
