"""Which project Handoff works on: a folder the person chose, remembered between launches.

The installed app has no repository of its own, so it cannot fall back to "this folder" the way a
checkout can. It opens the project it was given, else the last one opened, else it asks. The list
of recent projects is the only thing Handoff keeps for itself, in the user's settings folder; it
never adds files to their projects.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys  # noqa: F401 (tests point sys.platform elsewhere through this module)
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .config import (
    HOME_VARIABLE,  # noqa: F401 (part of this module's interface)
    SHARED_FILE,
    ContractError,
    load_config,
    project_contract,
    settings_file,
    settings_folder,
)

RECENT_FILE = "projects.json"
MAX_RECENT = 8
GIT_TIMEOUT_SECONDS = 10
QUOTE_CHARACTERS = "\"'"
GIT_DOWNLOAD = "https://git-scm.com/downloads"


class ProjectError(ValueError):
    """A folder Handoff cannot open, with a reason the person can act on."""


class NeedsSetup(ProjectError):
    """A Git project Handoff could open once a person says how to check its work."""

    def __init__(self, folder: Path) -> None:
        super().__init__(
            f"{folder.name} isn't set up for Handoff yet. Tell Handoff how to check the work "
            "in it, and it saves that outside the project."
        )
        self.folder = folder


@dataclass(frozen=True)
class OpeningChoice:
    """What the engine opens at start: a project, or nothing yet with a note saying why."""

    project: Path | None
    notice: str = ""


def recent_projects() -> list[Path]:
    """The projects opened before, newest first. A missing or damaged file means none."""
    path = settings_folder() / RECENT_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries = data.get("recent") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return []
    return [Path(entry) for entry in entries if isinstance(entry, str) and entry][:MAX_RECENT]


def _is_same_folder(first: Path, second: Path) -> bool:
    try:
        return os.path.samefile(first, second)
    except OSError:
        return os.path.normcase(str(first)) == os.path.normcase(str(second))


def remember_project(folder: Path) -> None:
    """Puts `folder` first in the recent list. Written to a temporary file first, so a crash never
    leaves half a list."""
    others = [path for path in recent_projects() if not _is_same_folder(path, folder)]
    recent = [str(folder), *(str(path) for path in others)][:MAX_RECENT]
    target = settings_folder() / RECENT_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps({"recent": recent}, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, target)


def clean_path_text(text: str) -> str:
    """A path as people paste it: Windows' "Copy as path" wraps it in quotes."""
    cleaned = text.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in QUOTE_CHARACTERS:
        cleaned = cleaned[1:-1].strip()
    return cleaned


def _repository_top(folder: Path) -> Path | None:
    """The top folder of the Git repository holding `folder`, or None when it is not in one."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=folder,
            # Never the engine's own stdin: the desktop shell's pipe, which a thread is reading. On
            # Windows, starting a program that inherits a pipe with a read waiting on it can hang.
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    top = result.stdout.strip()
    return Path(top) if result.returncode == 0 and top else None


def check_repository(text: str | Path) -> Path:
    """The top folder of a Git repository for `text`, or a ProjectError that says what is wrong."""
    cleaned = clean_path_text(str(text))
    if not cleaned:
        raise ProjectError("Paste the full path of your project folder.")
    folder = Path(cleaned).expanduser()
    if not folder.is_absolute():
        raise ProjectError(f"Use the folder's full path, not {cleaned}.")
    if not folder.is_dir():
        raise ProjectError(f"There is no folder at {folder}.")
    folder = folder.resolve()
    if shutil.which("git") is None:
        raise ProjectError(
            f"Handoff needs Git, which isn't installed on this computer. Install it from "
            f"{GIT_DOWNLOAD}, then open the folder again."
        )
    top = _repository_top(folder)
    if top is None:
        raise ProjectError(
            f"{folder} isn't a Git repository. Handoff keeps each change on its own branch, "
            "so the project needs Git and at least one commit."
        )
    if not _is_same_folder(top, folder):
        raise ProjectError(f"{folder} is inside the Git repository {top}. Open {top} instead.")
    return folder


def check_project(text: str | Path) -> Path:
    """The folder Handoff can open for `text`, or a ProjectError that says what to do instead:
    NeedsSetup when it is a Git project with no settings yet."""
    folder = check_repository(text)
    path = settings_file(folder)
    if path is None:
        raise NeedsSetup(folder)
    try:
        project_contract(load_config(folder))
    except (ContractError, yaml.YAMLError, OSError) as error:
        raise ProjectError(f"{path.name} for {folder.name} can't be used: {error}") from error
    return folder


def choose_at_start(given: Path | None, fallback: Path | None = None) -> OpeningChoice:
    """The project to open when the engine starts: the one given, else the last one opened, else
    `fallback` (a development checkout), else none, so the app asks.

    A given folder that cannot be opened raises ProjectError: whoever typed it should see why.
    A remembered one that no longer works is not replaced by an older one, which would surprise;
    the app asks instead and says what happened.
    """
    if given is not None:  # typed in a terminal, so a relative path means from here
        return OpeningChoice(check_project(given.expanduser().resolve()))
    recent = recent_projects()
    if recent:
        try:
            return OpeningChoice(check_project(recent[0]))
        except ProjectError as error:
            return OpeningChoice(None, f"Couldn't reopen {recent[0].name}: {error}")
    if fallback is not None and (fallback / SHARED_FILE).is_file():
        return OpeningChoice(fallback.resolve())
    return OpeningChoice(None)


def projects_view(current: Path | None, notice: str = "", *, can_switch: bool) -> dict[str, Any]:
    """What the page needs to show the current project and offer the recent ones."""
    recent = [
        {"path": str(path), "name": path.name, "is_here": path.is_dir()}
        for path in recent_projects()
        if current is None or not _is_same_folder(path, current)
    ]
    return {
        "current": str(current) if current else "",
        "current_name": current.name if current else "",
        "recent": recent,
        "notice": notice,
        "can_switch": can_switch,
    }


class ProjectSwitcher:
    """Opens another project from the page. The engine then restarts on it (see server.py)."""

    def __init__(self, current: Path | None, notice: str = "", is_busy: Any = None) -> None:
        self.current = current
        self.notice = notice
        self._is_busy = is_busy or (lambda: False)
        self._new_projects: Any = None

    @property
    def new_projects(self) -> Any:
        """Starting new projects (see new_project.py), made on first use."""
        if self._new_projects is None:
            from .new_project import NewProjects

            self._new_projects = NewProjects(project=self.current)
        return self._new_projects

    def _refuse_while_busy(self) -> None:
        """Opening a project restarts the engine, which would cut off whatever is at work."""
        if self._is_busy():
            raise ProjectError("Stop the agents before you switch projects.")
        if self._new_projects and (name := self._new_projects.running_name()):
            raise ProjectError(
                f"Handoff is still working on {name}. Wait for it to finish, or cancel it first."
            )

    def view(self) -> dict[str, Any]:
        return projects_view(self.current, self.notice, can_switch=True)

    def open(self, text: str) -> dict[str, str]:
        """Checks and remembers the folder. Refuses while agents work, so none is cut off."""
        self._refuse_while_busy()
        folder = check_project(text)
        if self.current is not None and _is_same_folder(folder, self.current):
            raise ProjectError(f"{folder.name} is already open.")
        remember_project(folder)
        return {"path": str(folder), "name": folder.name}

    def set_up(self, text: str, form: dict[str, Any]) -> dict[str, str]:
        """Sets up a Git project with no settings yet (see project_setup.py), then opens it."""
        from .project_setup import SetupAnswers, set_up_project

        self._refuse_while_busy()
        folder = set_up_project(text, SetupAnswers.from_form(form))
        remember_project(folder)
        return {"path": str(folder), "name": folder.name}

    def browse(self) -> str:
        """A folder the person picks in the system's own dialog, or "" if they cancel."""
        from .folder_dialog import ask_for_folder

        return ask_for_folder("Choose your project folder")

    def browse_parent(self) -> str:
        """The folder to put a new project in, or "" if they cancel."""
        from .folder_dialog import ask_for_folder

        return ask_for_folder("Choose where to put the new project")
