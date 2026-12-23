"""`data-factory setup`: the app's setup steps as one command, for a person's own AI to run.

Testers ask the AI they already pay for to set Handoff up. It cannot press the app's buttons, so
this gives it the same steps with the same rules: the checks must pass on a clean copy before
anything is saved, nothing is written over, and an AI is turned on only when it is ready. It never
installs, signs in, starts a ticket or runs an AI: those stay with the person.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .config import load_config, settings_file
from .default_lanes import DEFAULT_LANES
from .new_project import ai_choices, ai_problem, prepare_personal_settings
from .project_setup import SetupAnswers, set_up_project
from .projects import GIT_DOWNLOAD, ProjectError, check_project, check_repository, remember_project


def _git_line() -> str:
    from shutil import which

    return "Git: ready" if which("git") else f"Git: not installed. Get it from {GIT_DOWNLOAD}"


def _ai_line(view: dict[str, Any]) -> str:
    if view["is_ready"]:
        state = "ready"
    elif view["problem"]:
        state = view["problem_detail"] or view["problem"]
    else:
        state = "installed, but it can't say whether it is signed in. Test it in the app"
    return f"{view['name']} ({view['label']}): {state}"


def describe_computer() -> str:
    """What this computer has and lacks, without changing anything."""
    ais = "\n".join(f"  {_ai_line(view)}" for view in ai_choices())
    return (
        f"{_git_line()}\nAIs:\n{ais}\n\n"
        "Next: data-factory setup --project <full path> --check <command that tests it> --use <AI>"
    )


def _refuse_unready_ais(names: Sequence[str], lanes: dict[str, Any]) -> None:
    for name in names:
        if name not in lanes:
            raise ProjectError(f"Handoff doesn't know an AI called {name}. Use: {', '.join(lanes)}.")
        problem = ai_problem(name, lanes[name])
        if problem:
            raise ProjectError(f"{name} can't be turned on yet. {problem}")


def set_up(folder_text: str, answers: SetupAnswers, ais: Sequence[str]) -> Path:
    """Sets the project up if it isn't yet, turns the named AIs on, and makes it the project
    Handoff opens next. Raises ProjectError, having saved nothing, when a step can't be done."""
    folder = check_repository(folder_text)
    existing = settings_file(folder)
    if existing is not None and answers != SetupAnswers(checks=""):
        raise ProjectError(
            f"{folder.name} is already set up, and Handoff won't write over it. Its settings are in "
            f"{existing}. Run this again with only --project and --use to keep them."
        )
    if existing is None and not answers.checks.strip():
        raise ProjectError(
            f"{folder.name} isn't set up yet. Add --check with a command that tests it."
        )
    if existing is not None:
        check_project(folder)
    _refuse_unready_ais(ais, load_config(folder)["lanes"] if existing else DEFAULT_LANES)
    if existing is None:
        set_up_project(str(folder), answers)
    prepare_personal_settings(folder, "", should_use_ai=False)
    for name in ais:
        prepare_personal_settings(folder, name, should_use_ai=True)
    remember_project(folder)
    return folder


def run(
    project: Path | None,
    checks: Sequence[str],
    prepare: Sequence[str],
    tests: Sequence[str],
    protect: Sequence[str],
    ais: Sequence[str],
) -> int:
    """The command itself: prints what happened and what comes next. Returns the exit code."""
    if project is None:
        if checks or prepare or tests or protect or ais:
            print("Not set up: say which project with --project <full path>.")
            return 1
        print(describe_computer())
        return 0
    answers = SetupAnswers(
        checks="\n".join(checks),
        setup="\n".join(prepare),
        tests="\n".join(tests),
        check_settings="\n".join(protect),
    )
    try:
        folder = set_up(str(project.expanduser().resolve()), answers, ais)
    except ProjectError as error:
        print(f"Not set up: {error}")
        return 1
    if checks:
        print("The checks pass on a clean copy of the latest commit.")
    enabled = [name for name, lane in load_config(folder)["lanes"].items() if lane.get("enabled")]
    print(f"{folder.name} is set up. Its settings are in {settings_file(folder)}")
    print(f"AIs turned on: {', '.join(enabled) or 'none. Add --use claude, or use the Set up page'}")
    print("No AI has started any work.")
    print("Next: open Handoff. It opens this project. Write a ticket, then press Start.")
    return 0
