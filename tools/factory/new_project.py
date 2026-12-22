"""Starting a new project inside Handoff, from a few plain words (HO-1).

The person describes what they want, names it and picks the folder to put it in. Handoff creates
the project's folder and Git repository, then asks one of their AIs to write a small first version
and to propose, as data, how to set it up, check it and try it, and which programs it needs.

The proposal is model output, so it is data: parsed as JSON, checked field by field and shown in
plain words. Nothing in it runs until the person approves it. Programs are looked for on the PATH,
never started. After approval Handoff commits the first version and proves the checks on a clean
copy of that commit, the same proof as setting up an existing project. Only when that passes are
the settings saved and the project remembered. If it fails, the AI may fix it once.

Handoff knows no stacks: a game engine or a web framework is only words in the proposal. A start
survives Handoff closing: each one is kept in Handoff's settings folder until it is done or
cancelled, and the person's files are never deleted.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .app_ui.drafting import find_json, is_safe_path
from .config import LOCAL_FILE, SHARED_FILE, project_contract, settings_folder
from .default_lanes import DEFAULT_LANES
from .engine import run_cmd, stop_commands
from .paths import refresh_path
from .project_setup import (
    SHELL_OPERATORS,
    SetupAnswers,
    build_settings,
    exclude_working_files,
    parse_commands,
    prove_checks,
    save_settings,
)
from .projects import GIT_DOWNLOAD, ProjectError, clean_path_text, remember_project

PROPOSAL_VERSION = 1
WORK_FOLDER = ".factory"
TASK_FILE = "task.md"
PROPOSAL_FILE = "start.json"
START_INSTRUCTION = "Read .factory/task.md and do what it says."
STARTS_FOLDER = "starts"  # under Handoff's settings folder: one file per unfinished start
AI_TIMEOUT_SECONDS = 1800
GIT_TIMEOUT_SECONDS = 120
MAX_REPAIRS = 1
DEFAULT_PARENT_NAME = "Handoff Projects"  # in the home folder
AI_RECHECK_SECONDS = 30.0  # how old what the opening page knows about the AIs may get
MAX_IDEA_CHARACTERS = 4000
MAX_NAME_CHARACTERS = 80
MAX_SUMMARY_CHARACTERS = 200
MAX_LABEL_CHARACTERS = 80
MAX_URL_CHARACTERS = 300
MAX_COMMANDS = 10
MAX_WORDS = 40
MAX_WORD_CHARACTERS = 400
MAX_PATTERNS = 30
MAX_PROGRAMS = 10
MAX_IDENTITY_CHARACTERS = 200
OUTPUT_TAIL_CHARACTERS = 1500
FORBIDDEN_NAME_CHARACTERS = frozenset('<>:"/\\|?*')
RESERVED_NAMES = frozenset(
    ["CON", "PRN", "AUX", "NUL"]
    + [f"COM{number}" for number in range(1, 10)]
    + [f"LPT{number}" for number in range(1, 10)]
)
PROGRAM_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}")
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+")
NEEDED_FOR = ("checks", "try")
FIRST_COMMIT_MESSAGE = "Start {name}"
REPAIR_COMMIT_MESSAGE = "Fix the checks"

# What a start is doing. Only the three running states have a thread working on them.
GENERATING = "generating"
NOT_WRITTEN = "not_written"  # the AI wrote no usable proposal; it may be asked again
NEEDS_APPROVAL = "needs_approval"
NEEDS_IDENTITY = "needs_identity"
PROVING = "proving"
FAILED = "failed"
REPAIRING = "repairing"
DONE = "done"
CANCELLED = "cancelled"
RUNNING_STATES = (GENERATING, PROVING, REPAIRING)

Spawn = Callable[[Callable[[], None]], None]


# ---------------------------------------------------------------------- the proposal
def _refuse(where: str, problem: str) -> ProjectError:
    return ProjectError(f"The AI's proposal can't be used: {where} {problem}.")


def _command(value: Any, where: str) -> list[str]:
    """One command: a list of words, run without a shell."""
    if not isinstance(value, list) or not value:
        raise _refuse(where, 'must be a list of words, such as ["npm", "test"]')
    if len(value) > MAX_WORDS:
        raise _refuse(where, f"has more than {MAX_WORDS} words")
    for word in value:
        if not isinstance(word, str) or not word.strip():
            raise _refuse(where, "has a word that is empty or not text")
        if len(word) > MAX_WORD_CHARACTERS or any(mark in word for mark in "\r\n\0"):
            raise _refuse(where, "has a word that is too long or spans lines")
        if word in SHELL_OPERATORS or word.endswith(";") or "&&" in word:
            raise _refuse(where, f"joins commands with {word}, which needs a shell")
    return list(value)


def _commands(value: Any, where: str) -> list[list[str]]:
    if value in (None, []):
        return []
    if not isinstance(value, list) or len(value) > MAX_COMMANDS:
        raise _refuse(where, f"must be a list of at most {MAX_COMMANDS} commands")
    return [_command(item, f"{where} {index + 1}") for index, item in enumerate(value)]


def _patterns(value: Any, where: str) -> list[str]:
    if value in (None, []):
        return []
    if not isinstance(value, list) or len(value) > MAX_PATTERNS:
        raise _refuse(where, f"must be a list of at most {MAX_PATTERNS} file patterns")
    patterns = []
    for item in value:
        pattern = item.replace("\\", "/").strip() if isinstance(item, str) else ""
        if not is_safe_path(pattern) or "," in pattern:
            raise _refuse(where, f"has a pattern outside the project: {item!r}")
        patterns.append(pattern)
    return patterns


def safe_link(value: Any) -> str:
    """An https address that is safe to show as a link, or "" for anything else."""
    if not isinstance(value, str) or len(value) > MAX_URL_CHARACTERS:
        return ""
    if any(character.isspace() or character in "\"'<>`" for character in value):
        return ""
    parsed = urlparse(value)
    return value if parsed.scheme == "https" and parsed.netloc else ""


def _text(value: Any, limit: int) -> str:
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def _programs(value: Any) -> list[dict[str, str]]:
    if value in (None, []):
        return []
    if not isinstance(value, list) or len(value) > MAX_PROGRAMS:
        raise _refuse("programs", f"must be a list of at most {MAX_PROGRAMS} programs")
    programs = []
    for item in value:
        if not isinstance(item, dict):
            raise _refuse("programs", "must each be an object with a name")
        name = _text(item.get("name"), MAX_LABEL_CHARACTERS)
        program = item.get("program") or ""
        if not name:
            raise _refuse("programs", "must each have a name")
        if program and not (isinstance(program, str) and PROGRAM_PATTERN.fullmatch(program)):
            raise _refuse("programs", f"names a program that isn't one word: {program!r}")
        needed_for = item.get("needed_for") if item.get("needed_for") in NEEDED_FOR else "checks"
        programs.append(
            {
                "name": name,
                "program": program,
                "url": safe_link(item.get("url")),
                "needed_for": needed_for,
            }
        )
    return programs


def parse_proposal(data: Any) -> dict[str, Any]:
    """The AI's proposal, checked. Raises ProjectError saying what is wrong with it."""
    if not isinstance(data, dict):
        raise ProjectError("The AI's proposal can't be used: it isn't a JSON object.")
    if data.get("version") != PROPOSAL_VERSION:
        raise _refuse("version", f"must be {PROPOSAL_VERSION}")
    checks = _commands(data.get("checks"), "check")
    if not checks:
        raise _refuse("checks", "must hold at least one command that tests the project")
    try_command = data.get("try")
    return {
        "version": PROPOSAL_VERSION,
        "summary": _text(data.get("summary"), MAX_SUMMARY_CHARACTERS),
        "setup": _commands(data.get("setup"), "setup command"),
        "checks": checks,
        "try": _command(try_command, "the try command") if try_command else [],
        "tests": _patterns(data.get("tests"), "tests"),
        "check_settings": _patterns(data.get("check_settings"), "check_settings"),
        "programs": _programs(data.get("programs")),
    }


def join_command(words: list[str]) -> str:
    """A command as one line that parse_commands reads back as the same words."""
    if os.name != "nt":
        return shlex.join(words)
    return " ".join(
        f'"{word}"' if not word or any(c.isspace() for c in word) else word for word in words
    )


def proposal_to_form(proposal: dict[str, Any]) -> dict[str, str]:
    """The proposal as the text the setup form shows and the person may edit."""
    return {
        "checks": "\n".join(join_command(command) for command in proposal["checks"]),
        "setup": "\n".join(join_command(command) for command in proposal["setup"]),
        "try": join_command(proposal["try"]) if proposal["try"] else "",
        "tests": "\n".join(proposal["tests"]),
        "check_settings": "\n".join(proposal["check_settings"]),
    }


def try_command(form: dict[str, Any]) -> list[str]:
    commands = parse_commands(str(form.get("try") or ""))
    if len(commands) > 1:
        raise ProjectError("Give one command to try the project, or none.")
    return commands[0] if commands else []


def settings_from_form(folder: Path, form: dict[str, Any]) -> dict[str, Any]:
    """The project's settings from the approved form, checked like the existing setup form's."""
    settings = build_settings(folder, SetupAnswers.from_form(form))
    settings["contract"]["try"] = try_command(form)
    project_contract(settings)
    return settings


def find_programs(programs: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Each program with whether it is on the PATH. Nothing is started to find out."""
    if programs:
        refresh_path()  # the person may have just installed one
    return [
        {**program, "is_found": bool(program["program"] and shutil.which(program["program"]))}
        for program in programs
    ]


def missing_for_checks(programs: list[dict[str, str]]) -> list[str]:
    return [
        program["name"]
        for program in find_programs(programs)
        if program["needed_for"] == "checks" and program["program"] and not program["is_found"]
    ]


def refuse_settings_files(folder: Path) -> None:
    """Refuses a project that holds its own factory.yaml or lanes.local.yaml: Handoff reads those
    before the settings it keeps, so they would replace the ones the person approved, and could
    turn on an AI with any command."""
    for name in (SHARED_FILE, LOCAL_FILE):
        if os.path.lexists(folder / name):
            raise ProjectError(
                f"The project has its own {name}, which would replace the settings you approve. "
                "Delete it, or ask the AI to fix it, then check again."
            )


# ---------------------------------------------------------------------- the folder and Git
def check_name(text: str) -> str:
    """A project name that is one folder name on every system, or ProjectError saying why not."""
    name = text.strip()
    if not name:
        raise ProjectError("Give the project a name.")
    if len(name) > MAX_NAME_CHARACTERS:
        raise ProjectError(f"Keep the name under {MAX_NAME_CHARACTERS} characters.")
    if name in (".", "..") or any(character in FORBIDDEN_NAME_CHARACTERS for character in name):
        raise ProjectError('A name can\'t hold any of < > : " / \\ | ? * or be "." or "..".')
    if any(ord(character) < 32 for character in name) or name.endswith("."):
        raise ProjectError("A name can't end with a dot or hold control characters.")
    if name.split(".")[0].upper().rstrip() in RESERVED_NAMES:
        raise ProjectError(f"Windows keeps the name {name} for itself. Choose another.")
    return name


def create_project_folder(parent_text: str, name_text: str) -> Path:
    """Makes the new project's folder inside the chosen one. Refuses anything already there."""
    cleaned = clean_path_text(parent_text)
    if not cleaned:
        raise ProjectError("Choose the folder to put the new project in.")
    parent = Path(cleaned).expanduser()
    if not parent.is_absolute():
        raise ProjectError(f"Use the folder's full path, not {cleaned}.")
    if parent == default_parent() and not os.path.lexists(parent):
        parent.mkdir(parents=True, exist_ok=True)  # Handoff's own suggestion, made on first use
    if not parent.is_dir():
        raise ProjectError(f"There is no folder at {parent}.")
    parent = parent.resolve()
    name = check_name(name_text)
    folder = parent / name
    if folder.parent != parent:
        raise ProjectError(f"{name} would be outside {parent}. Choose another name.")
    taken = f"There is already something called {name} in {parent}. Choose another name."
    if os.path.lexists(folder):  # a link counts too, even one that leads nowhere
        raise ProjectError(taken)
    try:
        folder.mkdir()  # fails if anything appeared there meanwhile
    except FileExistsError as error:
        raise ProjectError(taken) from error
    except OSError as error:
        raise ProjectError(f"Handoff couldn't create {folder}: {error.strerror}") from error
    return folder


def git(args: list[str], folder: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=folder,
        stdin=subprocess.DEVNULL,  # never the engine's own stdin (see projects.py)
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=GIT_TIMEOUT_SECONDS,
        check=False,
    )


def init_repository(folder: Path) -> None:
    """A Git repository on `main`, with Handoff's working files excluded before anything is
    written, so the AI's task and proposal can never be committed."""
    for args in (["init", "-q"], ["symbolic-ref", "HEAD", "refs/heads/main"]):
        result = git(args, folder)
        if result.returncode != 0:
            raise ProjectError(f"Git couldn't set up {folder.name}: {result.stderr.strip()}")
    exclude_working_files(folder)


def _identity_part(folder: Path, variable: str, key: str) -> str:
    return os.environ.get(variable) or git(["config", key], folder).stdout.strip()


def has_identity(folder: Path) -> bool:
    """Whether Git knows whose commits these are, for this repository."""
    name = _identity_part(folder, "GIT_AUTHOR_NAME", "user.name")
    email = _identity_part(folder, "GIT_AUTHOR_EMAIL", "user.email")
    return bool(name and email)


def save_identity(folder: Path, name_text: str, email_text: str) -> None:
    """Saves the name and email in this repository's own Git settings, never the global ones."""
    name, email = name_text.strip(), email_text.strip()
    if not name or len(name) > MAX_IDENTITY_CHARACTERS or "\n" in name:
        raise ProjectError("Type the name to put on your commits.")
    if len(email) > MAX_IDENTITY_CHARACTERS or not EMAIL_PATTERN.fullmatch(email):
        raise ProjectError("Type an email address, such as you@example.com.")
    for key, value in (("user.name", name), ("user.email", email)):
        result = git(["config", "--local", key, value], folder)
        if result.returncode != 0:
            raise ProjectError(f"Git couldn't save your {key}: {result.stderr.strip()}")


def commit_all(folder: Path, message: str) -> bool:
    """Commits every file that changed. False when nothing did."""
    added = git(["add", "-A"], folder)
    if added.returncode != 0:
        raise ProjectError(f"Git couldn't add the files: {added.stderr.strip()}")
    staged = git(["diff", "--cached", "--name-only"], folder).stdout.split("\n")
    if any(path == WORK_FOLDER or path.startswith(f"{WORK_FOLDER}/") for path in staged):
        raise ProjectError("Handoff's own files were about to be committed. Nothing was committed.")
    if not any(path.strip() for path in staged):
        return False
    committed = git(["commit", "-q", "-m", message], folder)
    if committed.returncode != 0:
        output = (committed.stdout + committed.stderr).strip()
        raise ProjectError(f"Git couldn't commit the files: {output[-OUTPUT_TAIL_CHARACTERS:]}")
    return True


# ---------------------------------------------------------------------- what the AI is told
PROPOSAL_EXAMPLE = {
    "version": PROPOSAL_VERSION,
    "summary": "A to-do list page with tests",
    "setup": [["npm", "ci"]],
    "checks": [["npm", "test"], ["npm", "run", "lint"]],
    "try": ["npm", "run", "dev"],
    "tests": ["tests/**", "**/*.test.js"],
    "check_settings": ["package.json", "package-lock.json"],
    "programs": [
        {
            "name": "Node.js",
            "program": "npm",
            "url": "https://nodejs.org/en/download",
            "needed_for": "checks",
        }
    ],
}


def _proposal_rules() -> list[str]:
    return [
        f"Write `{WORK_FOLDER}/{PROPOSAL_FILE}` as JSON with exactly these keys:",
        "",
        f"- version: {PROPOSAL_VERSION}",
        "- summary: one line saying what you made",
        "- setup: commands a fresh copy needs before the checks, such as installing libraries",
        "- checks: commands that exit 0 when the project works; the first runs its tests",
        "- try: one command that starts the project so a person can use it, or []",
        "- tests: patterns of the test files",
        "- check_settings: patterns of the files that decide how the checks run",
        "- programs: each program a person must install for these commands, with `name`,",
        '  `program` (the word typed to run it, or "" for an app with no command), `url` (its',
        '  official https download page) and `needed_for` ("checks" or "try")',
        "",
        "Every command is a list of words. They run without a shell, so never use &&, |, ; or >.",
        "Programs must run from the project folder on Windows, macOS and Linux where they can.",
        "",
        "Example:",
        "",
        "```json",
        json.dumps(PROPOSAL_EXAMPLE, indent=2),
        "```",
        "",
        "Then reply with the same JSON.",
    ]


def _quoted(text: str) -> str:
    return "> " + "\n> ".join(text.strip().splitlines())


def start_prompt(name: str, idea: str) -> str:
    return "\n".join(
        [
            f"# Start a new project: {name}",
            "",
            "Someone wants this, in their own words:",
            "",
            _quoted(idea),
            "",
            "This folder is new: it holds only Git. Write a small first version here.",
            "",
            "- Make it small but working, so later changes can be made one ticket at a time.",
            "- Include automated tests of real behaviour that run from a command line, with no",
            "  window and no person, so a program can check every later change.",
            "- Write AGENTS.md: what the project is, how it is laid out, how to run its tests,",
            "  and rules for the AIs that will change it later.",
            "- Use the tools that are usual for this kind of project.",
            "- Do not install anything on this computer and do not run git.",
            f"- Do not write {SHARED_FILE} or {LOCAL_FILE}: Handoff keeps those itself.",
            f"- Change nothing outside this folder, and nothing in {WORK_FOLDER}/ except "
            f"{WORK_FOLDER}/{PROPOSAL_FILE}.",
            "",
            *_proposal_rules(),
            "",
        ]
    )


def repair_prompt(name: str, idea: str, form: dict[str, str], failure: str) -> str:
    approved = [
        f"{label}: {form.get(key) or '(none)'}"
        for label, key in (("Setup", "setup"), ("Checks", "checks"), ("Try", "try"))
    ]
    return "\n".join(
        [
            f"# Fix the checks of the new project {name}",
            "",
            "It was made for this request:",
            "",
            _quoted(idea),
            "",
            "The person approved these commands, one per line:",
            "",
            *approved,
            "",
            "They failed on a clean copy of the last commit with this output:",
            "",
            "```",
            failure.strip(),
            "```",
            "",
            "Fix the project's files so the checks pass. Change the commands only if they are",
            f"wrong; then rewrite {WORK_FOLDER}/{PROPOSAL_FILE} as described below, and the person",
            "approves them again. Do not install anything and do not run git. Do not write",
            f"{SHARED_FILE} or {LOCAL_FILE}: Handoff keeps those itself. Change nothing",
            "outside this folder, and nothing in "
            f"{WORK_FOLDER}/ except {WORK_FOLDER}/{PROPOSAL_FILE}.",
            "",
            *_proposal_rules(),
            "",
        ]
    )


AI_FIELDS = (  # what the page needs to show one AI and its next step
    "name",
    "label",
    "plan",
    "problem",
    "problem_detail",
    "signed_in",
    "is_installed",
    "is_tested",
    "can_install",
    "needs_node",
    "can_sign_in",
    "can_paste_code",
)


def ai_view(name: str, lane: dict[str, Any], project: Path | None = None) -> dict[str, Any]:
    """One AI as the opening page shows it. It is asked whether it is signed in the same way the
    Set up page asks, in Handoff's own first-run folder, never in a project. With a project open,
    Test it keeps its result there, so the newer of the two results counts."""
    from .setup import first_run_config, is_ready_view, read_tests, tool_view

    root = Path(first_run_config()["root"])
    results = [read_tests(folder).get(name) for folder in (root, project) if folder]
    newest = max((result for result in results if result), key=lambda r: r["at"], default=None)
    view = tool_view(root, name, lane, {name: newest} if newest else {})
    return {
        **{key: view.get(key, "") for key in AI_FIELDS},
        "help_url": safe_link(view.get("help_url")),
        "is_ready": is_ready_view(view),
        "is_checking": False,
    }


def ai_choices(lanes: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Every AI Handoff knows, each with what stops it from working here, checked all at once."""
    lanes = lanes if lanes is not None else DEFAULT_LANES
    refresh_path()
    with ThreadPoolExecutor(max_workers=max(1, len(lanes))) as pool:
        return list(pool.map(lambda item: ai_view(*item), lanes.items()))


def ai_problem(name: str, lane: dict[str, Any], project: Path | None = None) -> str:
    """Why this AI can't write a project now, or "". Asked again when a start begins, since the
    page's list may be old. One whose sign-in can't be confirmed must have passed the test."""
    refresh_path()
    view = ai_view(name, lane, project)
    if view["problem"]:
        return view["problem_detail"] or view["problem"]
    if not view["is_ready"]:
        return f"Handoff can't tell whether {view['label']} is signed in. Press Test it first."
    return ""


def ai_label(name: str) -> str:
    """An AI as people know it ("Claude Code"), not as Handoff names it ("claude")."""
    from .setup import CATALOG

    tool = CATALOG.get(name)
    return tool.label if tool else name


def default_parent() -> Path:
    """Where new projects go unless the person chooses another folder."""
    return Path.home() / DEFAULT_PARENT_NAME


def git_view() -> dict[str, Any]:
    refresh_path()
    return {"is_found": shutil.which("git") is not None, "url": GIT_DOWNLOAD}


def prepare_personal_settings(folder: Path, ai: str, should_use_ai: bool) -> None:
    """The project's personal settings, as opening it the first time would write them, plus the
    AI that wrote it turned on when the person kept that box ticked. That starts no work."""
    from .config import save_lane_enabled, save_setting
    from .setup import LOCAL_ONLY_REMOTE, ensure_local_settings

    if ensure_local_settings(folder):
        save_setting(folder, "remote", LOCAL_ONLY_REMOTE)
    if should_use_ai:
        save_lane_enabled(folder, ai, True)


def run_ai(lane: dict[str, Any], folder: Path, prompt: str) -> tuple[int, str]:
    """Gives the AI its task in the project folder and waits for it."""
    work = folder / WORK_FOLDER
    work.mkdir(exist_ok=True)
    (work / TASK_FILE).write_text(prompt, encoding="utf-8")
    (work / PROPOSAL_FILE).unlink(missing_ok=True)
    command = [part.replace("{prompt}", START_INSTRUCTION) for part in lane["command"]]
    timeout = min(int(lane.get("timeout_minutes", 30)) * 60, AI_TIMEOUT_SECONDS)
    return run_cmd(command, folder, timeout)


def read_proposal(folder: Path, output: str) -> dict[str, Any]:
    """The proposal the AI wrote to its file, else the one in its reply. Raises ProjectError."""
    from .app_ui.controller import reply_text

    written = folder / WORK_FOLDER / PROPOSAL_FILE
    data = None
    if written.is_file():
        data = find_json(written.read_text(encoding="utf-8", errors="replace"), "version")
        if data is None:
            try:
                data = json.loads(written.read_text(encoding="utf-8", errors="replace"))
            except ValueError:
                data = None
    data = data or find_json(reply_text(output), "version")
    if data is None:
        raise ProjectError("The AI didn't write a proposal.")
    return parse_proposal(data)


# ---------------------------------------------------------------------- one start, kept on disk
def _starts_folder() -> Path:
    return settings_folder() / STARTS_FOLDER


def _tail(text: str) -> str:
    text = text.strip()
    return text if len(text) <= OUTPUT_TAIL_CHARACTERS else "…" + text[-OUTPUT_TAIL_CHARACTERS:]


class NewProjects:
    """The starts in progress, each moving through GENERATING → NEEDS_APPROVAL → PROVING → DONE,
    with FAILED, REPAIRING, NEEDS_IDENTITY, NOT_WRITTEN and CANCELLED on the way. A button pressed
    twice is refused by the state, so it can't commit twice or use the repair twice."""

    def __init__(
        self,
        lanes: dict[str, Any] | None = None,
        spawn: Spawn | None = None,
        project: Path | None = None,
    ) -> None:
        self.lanes = lanes if lanes is not None else DEFAULT_LANES
        self.project = project  # the project open now, if any
        self._spawn = spawn or (lambda work: threading.Thread(target=work, daemon=True).start())
        self._lock = threading.Lock()
        self._starts: dict[str, dict[str, Any]] = {}
        self._ai_views: dict[str, dict[str, Any]] = {}  # name -> ai_view, filled in as each answers
        self._ais_checking: set[str] = set()
        self._ais_checked_at = 0.0
        self._load()

    # ------------------------------------------------------------ keeping them
    def _load(self) -> None:
        """Reads the unfinished starts. One that was running when Handoff closed waits for the
        person instead: it is never run again by itself."""
        folder = _starts_folder()
        if not folder.is_dir():
            return
        for path in folder.glob("*.json"):
            try:
                start = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(start, dict) or start.get("id") != path.stem:
                continue
            if start.get("state") == GENERATING:
                start["state"] = NOT_WRITTEN
                start["message"] = (
                    "Handoff closed while the AI was writing. Ask it again or cancel."
                )
            elif start.get("state") in (PROVING, REPAIRING):
                start["state"] = NEEDS_APPROVAL if start.get("form") else NOT_WRITTEN
                start["message"] = "Handoff closed before it finished. Approve to check again."
            self._starts[start["id"]] = start

    def _save(self, start: dict[str, Any]) -> None:
        start["updated_at"] = time.time()
        if start.get("stage") != start["state"]:  # the page counts the time spent in each stage
            start["stage"] = start["state"]
            start["stage_started_at"] = start["updated_at"]
        folder = _starts_folder()
        path = folder / f"{start['id']}.json"
        if start["state"] in (DONE, CANCELLED):
            path.unlink(missing_ok=True)
            return
        folder.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(start, indent=2), encoding="utf-8")
        os.replace(temporary, path)

    def _set(self, start: dict[str, Any], state: str, message: str, **changes: Any) -> None:
        with self._lock:
            if start["state"] == CANCELLED:  # cancelled while it ran: keep it cancelled
                return
            start.update(changes, state=state, message=message)
            self._save(start)

    # ------------------------------------------------------------ what the page sees
    def view(self, start_id: str) -> dict[str, Any]:
        start = self._find(start_id)
        proposal = start.get("proposal") or {}
        programs = find_programs(proposal.get("programs") or [])
        return {
            "id": start["id"],
            "name": start["name"],
            "folder": start["folder"],
            "ai": start["ai"],
            "state": start["state"],
            "message": start.get("message", ""),
            "summary": proposal.get("summary", ""),
            "form": start.get("form") or {},
            "programs": programs,
            "output": start.get("output", ""),
            "can_repair": start["state"] == FAILED and start.get("repairs_left", 0) > 0,
            "is_running": start["state"] in RUNNING_STATES,
            "should_use_ai": bool(start.get("should_use_ai", True)),
            "stage_started_at": start.get("stage_started_at", 0),
            "now": time.time(),  # the page counts from the engine's clock, not its own
        }

    # ------------------------------------------------------------ the AIs, checked in background
    def check_ais(self, *, is_forced: bool = False) -> None:
        """Asks every AI whether it can work, each in its own thread, so a slow one (a status
        command can take 30 seconds) never holds back the others or the page."""
        with self._lock:
            is_fresh = time.monotonic() - self._ais_checked_at < AI_RECHECK_SECONDS
            if self._ais_checking or (is_fresh and not is_forced and self._ai_views):
                return
            self._ais_checking = set(self.lanes)
            self._ais_checked_at = time.monotonic()
        refresh_path()
        for name, lane in self.lanes.items():
            self._spawn(lambda name=name, lane=lane: self._check_ai(name, lane))

    def _check_ai(self, name: str, lane: dict[str, Any]) -> None:
        try:
            view = ai_view(name, lane, self.project)
        except Exception as error:  # one broken tool must not hide the others
            view = {"name": name, "label": name, "plan": "", "problem": "Can't check",
                    "problem_detail": str(error), "is_ready": False, "is_checking": False}
        with self._lock:
            self._ai_views[name] = view
            self._ais_checking.discard(name)

    def ai_list(self) -> list[dict[str, Any]]:
        """Every AI in the catalog's order. One still being asked shows as checking."""
        from .setup import CATALOG

        listed = []
        for name in self.lanes:
            known = self._ai_views.get(name)
            if known is None:
                tool = CATALOG.get(name)
                known = {"name": name, "label": tool.label if tool else name,
                         "plan": tool.plan if tool else "", "problem": "", "problem_detail": "",
                         "is_ready": False}
            listed.append({**known, "is_checking": name in self._ais_checking})
        return listed

    def refresh(self) -> dict[str, Any]:
        """Check again: after installing or signing in, outside Handoff or on this page."""
        self.check_ais(is_forced=True)
        return self.choices()

    def choices(self) -> dict[str, Any]:
        self.check_ais()
        unfinished = sorted(self._starts.values(), key=lambda start: -start.get("updated_at", 0))
        return {
            "ais": self.ai_list(),
            "is_checking": bool(self._ais_checking),
            "git": git_view(),
            "default_parent": str(default_parent()),
            "starts": [
                self.view(start["id"])
                for start in unfinished
                if start["state"] not in (DONE, CANCELLED)
            ],
        }

    def running_name(self) -> str:
        """The name of a start being written, checked or fixed now, or ""."""
        with self._lock:
            running = (s["name"] for s in self._starts.values() if s["state"] in RUNNING_STATES)
            return next(running, "")

    def _find(self, start_id: str) -> dict[str, Any]:
        start = self._starts.get(start_id)
        if start is None:
            raise ProjectError("Handoff doesn't know that new project. Start it again.")
        return start

    # ------------------------------------------------------------ starting one
    def begin(
        self, parent: str, name: str, idea: str, ai: str, should_use_ai: bool = True
    ) -> dict[str, Any]:
        """Creates the folder and the repository, then lets the AI write in the background."""
        idea = idea.strip()
        if not idea:
            raise ProjectError("Describe what you want to make.")
        if len(idea) > MAX_IDEA_CHARACTERS:
            raise ProjectError(f"Keep the description under {MAX_IDEA_CHARACTERS} characters.")
        lane = self.lanes.get(ai)
        if not lane:
            raise ProjectError("Choose one of your AI tools.")
        if problem := ai_problem(ai, lane, self.project):
            raise ProjectError(f"{problem} Choose another AI, or set this one up first.")
        refresh_path()
        if shutil.which("git") is None:
            raise ProjectError(
                "Handoff needs Git, which isn't installed on this computer. Install it from "
                "https://git-scm.com/downloads, then start again."
            )
        check_name(name)
        folder = create_project_folder(parent, name)
        init_repository(folder)
        start = {
            "id": f"n{int(time.time())}{secrets.token_hex(3)}",
            "name": folder.name,
            "folder": str(folder),
            "idea": idea,
            "ai": ai,
            "state": GENERATING,
            "message": f"{ai_label(ai)} is writing the first version. This can take minutes.",
            "repairs_left": MAX_REPAIRS,
            "should_use_ai": bool(should_use_ai),
        }
        with self._lock:
            self._starts[start["id"]] = start
            self._save(start)
        self._spawn(lambda: self._generate(start))
        return self.view(start["id"])

    def act(self, start_id: str, action: str, body: dict[str, Any]) -> dict[str, Any]:
        """One button on the page. Each is allowed only in the states where it makes sense."""
        start = self._find(start_id)
        handlers = {
            "recheck": self._recheck,
            "generate": self._ask_again,
            "approve": self._approve,
            "identity": self._identity,
            "repair": self._repair,
            "cancel": self._cancel,
        }
        if action not in handlers:
            raise ProjectError(f"Unknown action {action}.")
        handlers[action](start, body)
        return self.view(start_id)

    def _expect(self, start: dict[str, Any], *states: str) -> None:
        if start["state"] not in states:
            raise ProjectError(self._why_not(start))

    @staticmethod
    def _why_not(start: dict[str, Any]) -> str:
        if start["state"] in RUNNING_STATES:
            return "Handoff is still working on it. Wait for it to finish."
        if start["state"] in (DONE, CANCELLED):
            return "That new project is finished. Open it from the recent projects."
        return "That can't be done now."

    def _recheck(self, start: dict[str, Any], body: dict[str, Any]) -> None:
        self._expect(start, NEEDS_APPROVAL, FAILED)  # the view looks for the programs again

    def _ask_again(self, start: dict[str, Any], body: dict[str, Any]) -> None:
        with self._lock:
            self._expect(start, NOT_WRITTEN)
            start.update(state=GENERATING, message=f"{ai_label(start['ai'])} is writing again.")
            self._save(start)
        self._spawn(lambda: self._generate(start))

    def _approve(self, start: dict[str, Any], body: dict[str, Any]) -> None:
        form = {
            key: str(body.get(key) or "")
            for key in ("checks", "setup", "try", "tests", "check_settings")
        }
        settings_from_form(Path(start["folder"]), form)  # refuses bad commands before anything runs
        programs = (start.get("proposal") or {}).get("programs") or []
        if missing := missing_for_checks(programs):
            raise ProjectError(
                f"Install {', '.join(missing)} first, then press Check again. The checks need them."
            )
        with self._lock:
            self._expect(start, NEEDS_APPROVAL, FAILED)
            start.update(
                form=form, approved_form=form, state=PROVING, message="Checking it on a clean copy…"
            )
            self._save(start)
        self._spawn(lambda: self._prove(start))

    def _identity(self, start: dict[str, Any], body: dict[str, Any]) -> None:
        with self._lock:
            self._expect(start, NEEDS_IDENTITY)
        save_identity(
            Path(start["folder"]), str(body.get("name") or ""), str(body.get("email") or "")
        )
        with self._lock:
            self._expect(start, NEEDS_IDENTITY)
            start.update(state=PROVING, message="Checking it on a clean copy…")
            self._save(start)
        self._spawn(lambda: self._prove(start))

    def _repair(self, start: dict[str, Any], body: dict[str, Any]) -> None:
        with self._lock:
            self._expect(start, FAILED)
            if start.get("repairs_left", 0) <= 0 or not start.get("approved_form"):
                raise ProjectError("The AI has already had its one try at fixing this.")
            start.update(
                repairs_left=start["repairs_left"] - 1,
                state=REPAIRING,
                message=f"{ai_label(start['ai'])} is fixing it.",
            )
            self._save(start)
        self._spawn(lambda: self._run_repair(start))

    def _cancel(self, start: dict[str, Any], body: dict[str, Any]) -> None:
        with self._lock:
            if start["state"] in (DONE, CANCELLED):
                raise ProjectError(self._why_not(start))
            was_running = start["state"] in RUNNING_STATES
            start.update(
                state=CANCELLED, message=f"Cancelled. Your files stay in {start['folder']}."
            )
            self._save(start)
        if was_running:
            stop_commands({Path(start["folder"])})

    # ------------------------------------------------------------ the background work
    def _generate(self, start: dict[str, Any]) -> None:
        folder = Path(start["folder"])
        try:
            code, output = run_ai(
                self.lanes[start["ai"]], folder, start_prompt(start["name"], start["idea"])
            )
            try:
                proposal = read_proposal(folder, output)
            except ProjectError as error:
                self._set(start, NOT_WRITTEN, self._ai_failed(start, code, output, str(error)))
                return
            self._set(
                start,
                NEEDS_APPROVAL,
                f"{ai_label(start['ai'])} wrote a first version. Check the commands, then approve.",
                proposal=proposal,
                form=proposal_to_form(proposal),
            )
        except Exception as error:  # every failure reaches the page as a message
            self._set(start, NOT_WRITTEN, f"The AI couldn't write the project: {error}")

    def _ai_failed(self, start: dict[str, Any], code: int, output: str, problem: str) -> str:
        from .setup import explain_failure, output_tail

        reason = explain_failure(code, output, self.lanes[start["ai"]])
        return f"{problem} {reason or 'Last output: ' + output_tail(output)}".strip()

    def _prove(self, start: dict[str, Any]) -> None:
        folder = Path(start["folder"])
        form = start["approved_form"]
        try:
            if not has_identity(folder):
                self._set(
                    start,
                    NEEDS_IDENTITY,
                    "Git needs a name and an email for your commits. They are saved in this "
                    "project only.",
                )
                return
            settings = settings_from_form(folder, form)
            settings["programs"] = list((start.get("proposal") or {}).get("programs") or [])
            refuse_settings_files(folder)
            message = REPAIR_COMMIT_MESSAGE if start.get("commits") else FIRST_COMMIT_MESSAGE
            with self._lock:  # a cancel either lands before this commit or after it, never during
                if start["state"] == CANCELLED:
                    return
                if commit_all(folder, message.format(name=start["name"])):
                    start["commits"] = start.get("commits", 0) + 1
            prove_checks(folder, project_contract(settings))
            with self._lock:  # nothing is saved or remembered for a start cancelled meanwhile
                if start["state"] == CANCELLED:
                    return
                refuse_settings_files(folder)
                save_settings(folder, settings)
                prepare_personal_settings(folder, start["ai"], start.get("should_use_ai", True))
                remember_project(folder)
                start.update(
                    state=DONE,
                    message=f"The checks pass. {start['name']} is ready to open.",
                    output="",
                )
                self._save(start)
        except ProjectError as error:
            left = start.get("repairs_left", 0)
            hint = " Ask the AI to fix it, or edit the commands." if left else " Edit the commands."
            self._set(start, FAILED, "The checks failed." + hint, output=_tail(str(error)))
        except Exception as error:
            self._set(start, FAILED, f"Handoff couldn't check it: {error}", output="")

    def _run_repair(self, start: dict[str, Any]) -> None:
        folder = Path(start["folder"])
        form = start["approved_form"]
        try:
            prompt = repair_prompt(start["name"], start["idea"], form, start.get("output", ""))
            code, output = run_ai(self.lanes[start["ai"]], folder, prompt)
            if code != 0 and not (folder / WORK_FOLDER / PROPOSAL_FILE).is_file():
                self._set(
                    start, FAILED, self._ai_failed(start, code, output, "The AI couldn't fix it.")
                )
                return
            try:
                proposal = read_proposal(folder, output)
            except ProjectError:
                proposal = None  # it only fixed files: the approved commands stand
            if proposal is not None and _commands_of(proposal_to_form(proposal)) != _commands_of(
                form
            ):
                self._set(
                    start,
                    NEEDS_APPROVAL,
                    "The AI changed the commands. Check them again, then approve them.",
                    proposal=proposal,
                    form=proposal_to_form(proposal),
                )
                return
            self._set(start, PROVING, "Checking the fix on a clean copy…")
            if start["state"] == PROVING:
                self._prove(start)
        except Exception as error:
            self._set(start, FAILED, f"The AI couldn't fix it: {error}")


def _commands_of(form: dict[str, Any]) -> tuple[Any, ...]:
    """The parts of a form that decide what runs, read as words so spacing doesn't count."""
    return tuple(
        parse_commands(str(form.get(key) or "")) for key in ("setup", "checks", "try")
    ) + tuple(str(form.get(key) or "").split() for key in ("tests", "check_settings"))
