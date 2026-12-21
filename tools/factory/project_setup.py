"""Setting up a project in the app, for a Git project with no factory.yaml.

The person says how to check the work in it: commands, one per line, run without a shell. Handoff
then proves those checks pass on a clean copy of the project as it is now, before any AI has worked
on it, so a broken check is never blamed on the first ticket. Only then does it save the settings,
in its own settings folder rather than in the project, and hide its working files from Git with the
repository's local exclude list, which is never committed.
"""

from __future__ import annotations

import copy
import os
import shlex
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .checks import TEST_CHECK_NAME, run_all, run_command
from .config import ContractError, project_contract, set_up_settings_file, settings_file
from .default_lanes import DEFAULT_LANES
from .engine import SETUP_TIMEOUT_SECONDS
from .projects import ProjectError, check_repository

GIT_TIMEOUT_SECONDS = 120
SHELL_OPERATORS = {"&&", "||", "|", ";", ">", ">>", "<", "&"}
MAX_CHECK_NAME = 40
OUTPUT_TAIL_CHARACTERS = 1200
LOCAL_FILES = ("tickets.yaml", ".factory/", "lanes.local.yaml")  # Handoff's working files
HANDOFF_SETTINGS_FILES = ("factory.yaml", "lanes.local.yaml")  # read before Handoff's own copy
EXCLUDE_HEADER = "# Handoff's working files (added by Handoff, local to this computer)"


@dataclass(frozen=True)
class SetupAnswers:
    """What the person wrote on the setup form, as typed."""

    checks: str
    setup: str = ""
    tests: str = ""
    check_settings: str = ""

    @classmethod
    def from_form(cls, body: dict[str, Any]) -> SetupAnswers:
        return cls(**{name: str(body.get(name) or "") for name in cls.__dataclass_fields__})


def _strip_quotes(word: str) -> str:
    if len(word) >= 2 and word[0] == word[-1] and word[0] in "\"'":
        return word[1:-1]
    return word


def parse_commands(text: str) -> list[list[str]]:
    """One command per line, split into its words. Windows paths keep their backslashes."""
    commands = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            words = shlex.split(line, posix=os.name != "nt")
        except ValueError as error:
            message = f"Handoff can't read the command {line.strip()}: {error}."
            raise ProjectError(message) from error
        words = [_strip_quotes(word) for word in words]
        if any(word in SHELL_OPERATORS or word.endswith(";") or "&&" in word for word in words):
            raise ProjectError(
                f"Put each command on its own line instead of joining them: {line.strip()}. "
                "Handoff runs commands without a shell."
            )
        commands.append(words)
    return commands


def parse_patterns(text: str) -> list[str]:
    """File patterns, one per line or separated by commas."""
    return [item.strip() for line in text.splitlines() for item in line.split(",") if item.strip()]


def build_settings(folder: Path, answers: SetupAnswers) -> dict[str, Any]:
    """The project's settings from the form, in the same shape as a factory.yaml."""
    checks = parse_commands(answers.checks)
    if not checks:
        raise ProjectError("Add at least one command that checks the project, such as npm test.")
    contract = {
        "name": folder.name,
        "setup": parse_commands(answers.setup),
        # The first command is named `test`: it is the one an AI runs before it finishes.
        "checks": [
            {"name": TEST_CHECK_NAME if index == 0 else " ".join(run)[:MAX_CHECK_NAME], "run": run}
            for index, run in enumerate(checks)
        ],
        "tests": parse_patterns(answers.tests),
        # Handoff's own settings files are always protected: a ticket that added one would
        # replace the settings kept outside the project.
        "check_settings": list(
            dict.fromkeys([*parse_patterns(answers.check_settings), *HANDOFF_SETTINGS_FILES])
        ),
    }
    settings = {
        "contract": contract,
        "queue": "yaml",
        "yaml_queue_path": "tickets.yaml",
        "worktrees_dir": f"../{folder.name}-worktrees",
        "max_open_agent_prs": 3,
        "max_attempts": 2,
        "poll_seconds": 60,
        "routing": "learned",
        "remote": "origin",
        "main_branch": "main",  # the engine falls back to the project's own main branch
        "lanes": copy.deepcopy(DEFAULT_LANES),
    }
    try:
        project_contract(settings)
    except ContractError as error:
        raise ProjectError(str(error)) from error
    return settings


def _git(args: list[str], folder: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=folder,
        stdin=subprocess.DEVNULL,  # never the engine's own stdin (see projects.py)
        capture_output=True,
        text=True,
        timeout=GIT_TIMEOUT_SECONDS,
        check=False,
    )


def _tail(output: str) -> str:
    text = output.strip()
    return text if len(text) <= OUTPUT_TAIL_CHARACTERS else "…" + text[-OUTPUT_TAIL_CHARACTERS:]


def prove_checks(folder: Path, contract: dict[str, Any]) -> None:
    """Runs the setup and the checks on a clean copy of the latest commit. Raises ProjectError,
    with the end of the output, when they fail: then every ticket would fail too."""
    if _git(["rev-parse", "--verify", "--quiet", "HEAD"], folder).returncode != 0:
        raise ProjectError(f"{folder.name} has no commit yet. Make a first commit, then set it up.")
    parent = Path(tempfile.mkdtemp(prefix="handoff-setup-"))
    copy_folder = parent / folder.name
    try:
        added = _git(["worktree", "add", "--detach", str(copy_folder), "HEAD"], folder)
        if added.returncode != 0:
            raise ProjectError(f"Handoff couldn't make a clean copy: {_tail(added.stderr)}")
        for command in contract["setup"]:
            code, output = run_command(command, copy_folder, SETUP_TIMEOUT_SECONDS)
            if code != 0:
                raise ProjectError(
                    f"The setup command {' '.join(command)} failed on a clean copy of the "
                    f"project:\n{_tail(output)}"
                )
        has_passed, report = run_all(contract, copy_folder)
        if not has_passed:
            raise ProjectError(
                "The checks fail on the project as it is now, before any AI has worked on it, so "
                f"every change would fail too. Fix them or change the commands.\n{_tail(report)}"
            )
    except (OSError, subprocess.SubprocessError) as error:
        raise ProjectError(f"Handoff couldn't run the checks: {error}") from error
    finally:
        _git(["worktree", "remove", "--force", str(copy_folder)], folder)
        shutil.rmtree(parent, ignore_errors=True)


def exclude_working_files(folder: Path) -> None:
    """Adds Handoff's working files to the repository's local exclude list, which Git never
    commits, so they don't show up as changes in the person's project."""
    found = _git(["rev-parse", "--git-path", "info/exclude"], folder)
    if found.returncode != 0 or not found.stdout.strip():
        return
    path = Path(found.stdout.strip())
    path = path if path.is_absolute() else folder / path
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    missing = [name for name in LOCAL_FILES if name not in existing.splitlines()]
    if not missing:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    separator = "" if not existing or existing.endswith("\n") else "\n"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(separator + "\n".join([EXCLUDE_HEADER, *missing]) + "\n")


def set_up_project(text: str, answers: SetupAnswers) -> Path:
    """Checks the folder and the answers, proves the checks pass, then saves the settings."""
    folder = check_repository(text)
    if settings_file(folder) is not None:
        raise ProjectError(f"{folder.name} is already set up. Open it instead.")
    settings = build_settings(folder, answers)
    prove_checks(folder, project_contract(settings))
    save_settings(folder, settings)
    exclude_working_files(folder)
    return folder


def save_settings(folder: Path, settings: dict[str, Any]) -> None:
    """Writes the project's settings into Handoff's own settings folder, never into the project."""
    target = set_up_settings_file(folder)
    target.parent.mkdir(parents=True, exist_ok=True)
    header = f"# Handoff's settings for {folder}. Edit them here; nothing is kept in the project.\n"
    target.write_text(header + yaml.safe_dump(settings, sort_keys=False), encoding="utf-8")
