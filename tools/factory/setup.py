"""Setup without a terminal: find each AI's command-line tool, install it, sign in, test it, and
save the personal settings. The app's Set up page and `data-factory doctor` both use this module.

Only the commands in CATALOG can ever run from the page: a request names an AI, never a command.
Passwords are never seen here. Each tool signs in through its own browser page; at most the person
pastes back the one-time code that page shows, and it goes straight to the tool's stdin.
"""

from __future__ import annotations

import ast
import contextlib
import copy
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import LOCAL_FILE, save_setting, settings_folder
from .default_lanes import DEFAULT_LANES
from .engine import (
    SIGNED_OUT_PATTERN,
    docker_command,
    end_process_tree,
    run_cmd,
    why_unavailable,
)
from .model import matches_limit
from .paths import refresh_path
from .usage import limit_text

STATUS_TIMEOUT_SECONDS = 30
TEST_TIMEOUT_SECONDS = 240
OUTPUT_SHOWN = 400
TESTS_FILE = Path(".factory") / "setup.json"
LOCAL_ONLY_REMOTE = "local-only"  # a git remote that does not exist: nothing is pushed
PUSH_REMOTE = "origin"
TEST_PROMPT = (
    "Create a file named hello.py in the current folder. It must contain one Python function, "
    "add(a, b), that returns a + b. Do nothing else."
)
# Terminal links and colours that the tools print around the sign-in address.
ESCAPES_PATTERN = re.compile(r"\x1b\]8;;.*?(?:\x07|\x1b\\)|\x1b\[[0-9;?]*[A-Za-z]", re.DOTALL)
URL_PATTERN = re.compile(r"https://[^\s\x1b\x07]+(?=\s)")

LOCAL_TEMPLATE = """# Your personal settings. Gitignored: never committed, never shared.
# Anything here overrides factory.yaml (except `stack`, which only factory.yaml sets).

worker: {worker}

# "yaml" to work solo from tickets.yaml; "jira" once a second person joins (see docs/TEAM.md).
queue: yaml

# Turn on the lanes you have subscriptions or hardware for.
lanes:
  claude:
    enabled: false
  gemini:
    enabled: false
  codex:
    enabled: false
  antigravity:
    enabled: false
  local:
    enabled: false
"""


# The vendors' own installers, from their install pages (checked again 2026-12-21: Claude Code's
# setup page, Codex's README, Antigravity's install and getting-started pages). They are fixed here and
# reviewed like code: a request only names an AI, and a model never writes one. None asks for
# administrator rights; each installs for this user only. Antigravity documents its Windows installer
# as "download install.ps1, then run it with -File"; piping it to iex runs the same script with no
# flags, which is not tried on Windows yet (see reports/Handoff onboarding continuation.md).
POSIX_SHELL = "bash"
WINDOWS_SHELL = ("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command")


def _posix_installer(script_url: str, shell: str = "bash") -> tuple[str, ...]:
    return (POSIX_SHELL, "-c", f"curl -fsSL {script_url} | {shell}")


def _windows_installer(script_url: str) -> tuple[str, ...]:
    return (*WINDOWS_SHELL, f"irm {script_url} | iex")


@dataclass(frozen=True)
class Tool:
    """One known AI tool. `status` exits 0 when signed in; `sign_in` prints a browser address.
    `installers` holds the vendor's own installer per system ("posix" or "windows"); npm is the
    fallback when there is none."""

    label: str
    plan: str  # what the person needs to have
    help_url: str
    npm_package: str = ""
    status: tuple[str, ...] = ()
    sign_in: tuple[str, ...] = ()
    can_paste_code: bool = False
    installers: dict[str, tuple[str, ...]] = field(default_factory=dict)
    is_status_exit_code: bool = False  # True: `status` exits non-zero exactly when signed out


CATALOG: dict[str, Tool] = {
    "claude": Tool(
        label="Claude Code",
        plan="Uses your Claude plan",
        help_url="https://code.claude.com/docs/en/setup",
        npm_package="@anthropic-ai/claude-code",
        installers={
            "posix": _posix_installer("https://claude.ai/install.sh"),
            "windows": _windows_installer("https://claude.ai/install.ps1"),
        },
        status=("claude", "auth", "status"),
        sign_in=("claude", "auth", "login"),
        can_paste_code=True,
    ),
    "codex": Tool(
        label="Codex",
        plan="Uses your ChatGPT plan",
        help_url="https://developers.openai.com/codex/cli",
        npm_package="@openai/codex",
        installers={
            "posix": _posix_installer("https://chatgpt.com/codex/install.sh", "sh"),
            "windows": _windows_installer("https://chatgpt.com/codex/install.ps1"),
        },
        status=("codex", "login", "status"),
        sign_in=("codex", "login"),
    ),
    "antigravity": Tool(
        label="Google Antigravity",
        plan="Uses your Google account, including Google AI Pro and Ultra",
        help_url="https://antigravity.google/docs/getting-started",
        installers={
            "posix": _posix_installer("https://antigravity.google/cli/install.sh"),
            "windows": _windows_installer("https://antigravity.google/cli/install.ps1"),
        },
        status=("agy", "login", "--status"),  # exits 0 when signed in, 1 otherwise
        is_status_exit_code=True,
        sign_in=("agy", "login", "--no-browser"),  # prints the address, then takes the code
        can_paste_code=True,
    ),
    "gemini": Tool(
        label="Gemini CLI",
        # Google moved personal plans (free, AI Pro, Ultra) to Antigravity on 2026-06-18.
        plan="For Gemini Code Assist Standard or Enterprise, or an API key",
        help_url="https://github.com/google-gemini/gemini-cli",
        npm_package="@google/gemini-cli",
    ),
    "local": Tool(
        label="Local model",
        plan="Free; runs on this computer with Ollama and Codex",
        help_url="https://ollama.com/download",
    ),
}


FIRST_RUN_FOLDER = "first-run"  # under Handoff's settings folder: where AIs are set up before a project


# ---------------------------------------------------------------------- settings
def first_run_config() -> dict[str, Any]:
    """The AIs Handoff knows, for setting them up before any project is open. Sign-in and status
    commands run in a folder of Handoff's own, and test results are kept there: never in the
    person's home folder or in a project."""
    root = settings_folder() / FIRST_RUN_FOLDER
    root.mkdir(parents=True, exist_ok=True)
    return {"root": str(root), "lanes": copy.deepcopy(DEFAULT_LANES)}


def is_ready_view(view: dict[str, Any]) -> bool:
    """Whether an AI can be trusted with work: nothing wrong with it, and either its own status
    command says it is signed in or it passed Handoff's test. A tool that can't say whether it is
    signed in must pass the test first."""
    return not view.get("problem") and (view.get("signed_in") == "yes" or bool(view.get("is_tested")))


def git_user_name(root: Path) -> str:
    code, out = run_cmd(["git", "config", "user.name"], root, STATUS_TIMEOUT_SECONDS)
    return out.strip() if code == 0 and out.strip() else "my-machine"


def ensure_local_settings(root: Path) -> bool:
    """Creates lanes.local.yaml with every AI off. Returns whether it was created; an existing
    file is never touched."""
    path = root / LOCAL_FILE
    if path.exists():
        return False
    worker = json.dumps(git_user_name(root), ensure_ascii=False)  # a JSON string is valid YAML
    path.write_text(LOCAL_TEMPLATE.format(worker=worker), encoding="utf-8")
    return True


# ---------------------------------------------------------------------- checks
def shared_tests_root() -> Path:
    """Where test results are kept for every project: the folder the opening page tests AIs in.
    A result counts only for the exact command it tested (is_tested_command), so an AI tested
    before a project existed is ready in it, and one tested in a project is ready on the opening
    page, as long as it is run the same way."""
    return settings_folder() / FIRST_RUN_FOLDER


def _read_tests_file(root: Path) -> dict[str, Any]:
    try:
        data = json.loads((root / TESTS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _is_same_folder(first: Path, second: Path) -> bool:
    try:
        return first.resolve() == second.resolve()
    except OSError:
        return False


def read_tests(root: Path) -> dict[str, Any]:
    """The newest test result of each AI, from this folder and from the shared results."""
    own = _read_tests_file(root)
    shared_root = shared_tests_root()
    if _is_same_folder(root, shared_root):
        return own
    merged = dict(own)
    for name, result in _read_tests_file(shared_root).items():
        mine = merged.get(name)
        is_newer = not isinstance(mine, dict) or str(result.get("at", "")) > str(mine.get("at", ""))
        if isinstance(result, dict) and is_newer:
            merged[name] = result
    return merged


def _write_test(root: Path, lane_name: str, result: dict[str, Any]) -> None:
    results = _read_tests_file(root)
    results[lane_name] = result
    path = root / TESTS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, indent=2), encoding="utf-8")


def save_test(root: Path, lane_name: str, is_passed: bool, command: list[str]) -> None:
    result = {"is_passed": is_passed, "at": time.strftime("%Y-%m-%d %H:%M:%S"), "command": command}
    _write_test(root, lane_name, result)
    shared_root = shared_tests_root()
    if not _is_same_folder(root, shared_root):
        with contextlib.suppress(OSError):  # the project's own copy is what counts there
            _write_test(shared_root, lane_name, result)


def sign_in_state(tool: Tool | None, root: Path) -> str:
    """ "yes", "no", or "unknown" when the tool has no way to ask."""
    if tool is None or not tool.status:
        return "unknown"
    code, out = run_cmd(list(tool.status), root, STATUS_TIMEOUT_SECONDS)
    if SIGNED_OUT_PATTERN.search(out):
        return "no"
    if code == 0:
        return "yes"
    is_answer = code not in (124, 127)  # not a timeout, and the program was there
    return "no" if tool.is_status_exit_code and is_answer else "unknown"


def system_key() -> str:
    return "windows" if os.name == "nt" else "posix"


def installer_command(tool: Tool) -> list[str]:
    """How to install `tool` here: the vendor's own installer when this computer can run it, else
    npm, else [] (the person follows the install guide)."""
    native = tool.installers.get(system_key())
    if native:
        needs = ["powershell"] if native[0] == "powershell" else [native[0], "curl"]
        if all(shutil.which(program) for program in needs):
            return [shutil.which(native[0]) or native[0], *native[1:]]
    npm = shutil.which("npm")
    if tool.npm_package and npm:
        return [npm, "install", "-g", tool.npm_package]
    return []


def is_tested_command(lane: dict[str, Any], test: dict[str, Any] | None) -> bool:
    """Whether the last test ran the command this AI has now. Older results did not record it."""
    return bool(test) and test.get("command", lane["command"]) == lane["command"]


def missing_program(lane_name: str, lane: dict[str, Any]) -> str:
    """What is not installed, in words for the person, or "". Quick: it starts nothing."""
    tool = CATALOG.get(lane_name)
    label = tool.label if tool else lane_name
    is_docker = lane.get("isolation") == "docker"
    binary = "docker" if is_docker else lane["command"][0]
    if not shutil.which(binary):
        needs = {"docker": "Docker", "codex": "Codex"}.get(Path(binary).name, "")
        if needs and needs != label:
            return f"{label} needs {needs}, which isn't installed."
        return f"{label} isn't installed on this computer."
    if uses_ollama(lane) and not shutil.which("ollama"):
        return f"{label} needs Ollama, which isn't installed."
    return ""


def uses_ollama(lane: dict[str, Any]) -> bool:
    return "--oss" in lane["command"] and "lmstudio" not in lane["command"]


def local_model_problem(root: Path, lane: dict[str, Any]) -> tuple[str, str]:
    """Whether Ollama runs and has the model this AI names."""
    code, out = run_cmd(["ollama", "list"], root, STATUS_TIMEOUT_SECONDS)
    if code != 0:
        return "Not running", "Ollama is installed but not running. Open it, then check again."
    command = lane["command"]
    model = command[command.index("-m") + 1] if "-m" in command[:-1] else ""
    names = {line.split()[0] for line in out.splitlines() if line.strip()}
    if model and not names & {model, f"{model}:latest"}:
        return "Model missing", f"Ollama doesn't have the model {model} yet."
    return "", ""


def tool_view(root: Path, lane_name: str, lane: dict[str, Any], tests: dict[str, Any]) -> dict:
    """What is known about one AI. `problem` is why it cannot work ("" when nothing is known to be
    wrong) and `is_tested` whether it has proved that it works."""
    tool = CATALOG.get(lane_name)
    is_docker = lane.get("isolation") == "docker"
    detail = missing_program(lane_name, lane)
    is_installed = not detail
    problem = "" if is_installed else "Not installed"
    # only ask the tool that this AI really runs: a custom command may use a known name
    runs_tool = bool(tool and tool.status) and Path(lane["command"][0]).stem == tool.status[0]
    signed_in = sign_in_state(tool, root) if is_installed and not is_docker and runs_tool else "unknown"
    if signed_in == "no":
        problem = "Not signed in"
        detail = f"{tool.label if tool else lane_name} isn't signed in."
    elif is_installed and not is_docker and uses_ollama(lane):
        problem, detail = local_model_problem(root, lane)
    test = tests.get(lane_name)
    if not is_tested_command(lane, test):
        test = None
    return {
        "problem": problem,
        "problem_detail": detail,
        "is_tested": bool(test and test.get("is_passed")) and not problem,
        "name": lane_name,
        "label": tool.label if tool else lane_name,
        "plan": tool.plan if tool else "Your own command",
        "help_url": tool.help_url if tool else "",
        "is_enabled": bool(lane.get("enabled")),
        "is_installed": is_installed,
        "signed_in": signed_in,
        "can_install": bool(tool and installer_command(tool)),
        "needs_node": bool(tool and tool.npm_package and not installer_command(tool)),
        "can_sign_in": bool(tool and tool.sign_in) and not is_docker,
        "can_paste_code": bool(tool and tool.can_paste_code),
        "test": test,
    }


def github_state(root: Path) -> dict[str, Any]:
    """Whether finished work could be pushed and opened as pull requests."""
    has_origin = run_cmd(["git", "remote", "get-url", PUSH_REMOTE], root, 30)[0] == 0
    has_gh = bool(shutil.which("gh"))
    is_signed_in = has_gh and run_cmd(["gh", "auth", "status"], root, 30)[0] == 0
    reason = ""
    if not has_origin:
        reason = "This project is not connected to a GitHub repository."
    elif not has_gh:
        reason = "Needs the GitHub command-line tool, gh."
    elif not is_signed_in:
        reason = "The GitHub tool on this computer is not signed in."
    return {"can_push": not reason, "reason": reason}


def setup_view(config: dict[str, Any]) -> dict[str, Any]:
    refresh_path()
    root = Path(config["root"])
    tests = read_tests(root)
    lanes = config.get("lanes") or {}
    with ThreadPoolExecutor(max_workers=max(1, len(lanes) + 1)) as pool:
        github = pool.submit(github_state, root)
        tools = list(pool.map(lambda item: tool_view(root, *item, tests), lanes.items()))
        github_result = github.result()
    remote = str(config.get("remote", PUSH_REMOTE))
    has_remote = run_cmd(["git", "remote", "get-url", remote], root, 30)[0] == 0
    return {
        "tools": tools,
        "is_pushing": has_remote,
        "github": github_result,
        "shortcut": {"is_supported": is_shortcut_supported(), "exists": shortcut_path().exists()},
    }


# ---------------------------------------------------------------------- background work
@dataclass
class Job:
    """An install, sign-in or test that runs while the page shows its progress."""

    action: str
    state: str = "working"  # working | done | failed
    message: str = ""
    url: str = ""
    output: str = ""
    process: subprocess.Popen | None = field(default=None, repr=False)
    is_cancelled: bool = False

    def view(self) -> dict[str, str]:
        return {
            "action": self.action,
            "state": self.state,
            "message": self.message,
            "url": self.url,
        }


def find_sign_in_url(output: str) -> str:
    """The first complete https address a tool printed (the sign-in page)."""
    match = URL_PATTERN.search(ESCAPES_PATTERN.sub(" ", output))
    return match.group(0) if match else ""


def stop_process(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name == "posix":  # the whole group: npm and the tools start children of their own
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGTERM)
    else:
        end_process_tree(process)  # npm and the tools run behind .cmd files


def is_adding_function(source: str) -> bool:
    """Whether the test file defines add(a, b). It is parsed, never run: it came from a model."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False
    return any(
        isinstance(node, ast.FunctionDef)
        and node.name == "add"
        and len(node.args.args) == 2
        and any(isinstance(inner, ast.Add) for inner in ast.walk(node))
        for node in ast.walk(tree)
    )


def explain_failure(code: int, output: str, lane: dict[str, Any]) -> str:
    """Why an AI gave no result, in plain words, or "" when only its output can tell."""
    if matches_limit(limit_text(output, lane.get("usage_format")), lane.get("limit_patterns") or []):
        return "It is at its usage limit right now. Try again later."
    if reason := why_unavailable(code, output, lane.get("usage_format")):
        return f"It {reason}."
    if code == 124:
        return "It took too long to answer."
    if "No default OSS provider configured" in output:
        return "Its command does not say which local model program to use (Ollama or LM Studio)."
    return ""


def output_tail(output: str) -> str:
    return ESCAPES_PATTERN.sub("", output).strip()[-OUTPUT_SHOWN:]


def test_lane(lane_name: str, lane: dict[str, Any]) -> tuple[bool | None, str]:
    """Gives the AI one tiny real task in a throwaway folder, with the exact command the factory
    uses. Returns (passed, message for the person). None: it could not be tested now (usage limit,
    no answer), which says nothing about whether it works."""
    with tempfile.TemporaryDirectory(prefix="handoff-test-") as name:
        folder = Path(name)
        run_cmd(["git", "init", "-q"], folder, STATUS_TIMEOUT_SECONDS)
        command = [part.replace("{prompt}", TEST_PROMPT) for part in lane["command"]]
        if lane.get("isolation") == "docker":
            command = docker_command(command, folder, lane, f"df-test-{lane_name}")
        code, out = run_cmd(command, folder, TEST_TIMEOUT_SECONDS)
        written = folder / "hello.py"
        if written.is_file() and is_adding_function(written.read_text(encoding="utf-8")):
            return True, "It wrote the test file correctly."
    if reason := explain_failure(code, out, lane):
        is_undecided = code == 124 or "usage limit" in reason
        return (None if is_undecided else False), reason
    return False, f"It did not write the test file. {output_tail(out)}".strip()


class SetupJobs:
    """At most one job per AI. The page polls `view()` while any of them works."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config
        self.root = Path(config["root"])
        self.jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def view(self) -> dict[str, dict[str, str]]:
        return {name: job.view() for name, job in self.jobs.items()}

    def _begin(self, lane_name: str, action: str, message: str) -> Job:
        with self._lock:
            if lane_name not in (self.config.get("lanes") or {}):
                raise ValueError(f"Unknown AI {lane_name}")
            current = self.jobs.get(lane_name)
            if current and current.state == "working":
                raise RuntimeError("That AI is busy with another setup step. Let it finish first.")
            job = Job(action=action, message=message)
            self.jobs[lane_name] = job
            return job

    def install(self, lane_name: str) -> None:
        """Runs the catalog's installer for this AI, only because the person pressed Install. It
        never asks for administrator rights: an installer that needs them fails, and the page
        points to the install guide."""
        tool = CATALOG.get(lane_name)
        if not tool or not (tool.npm_package or tool.installers):
            raise ValueError("This AI cannot be installed from here.")
        refresh_path()
        command = installer_command(tool)
        if not command:
            raise RuntimeError("Install Node.js first, then come back, or use the install guide.")
        job = self._begin(lane_name, "install", f"Installing {tool.label}…")
        self._spawn(job, command, lambda: self._after_install(lane_name, tool, job))

    def _after_install(self, lane_name: str, tool: Tool, job: Job) -> tuple[bool, str]:
        if job.process and job.process.returncode == 0:
            refresh_path()  # the installer may have added a folder Handoff didn't have
            if shutil.which(self.config["lanes"][lane_name]["command"][0]):
                return True, f"{tool.label} is installed. Sign in next."
            return (
                False,
                "Installed. Close Handoff and open it again to use it.",
            )
        if "EACCES" in job.output or "permission denied" in job.output.lower():
            return False, "This account may not install programs. Use the install guide instead."
        return False, f"The install failed. {job.output.strip()[-OUTPUT_SHOWN:]}"

    def sign_in(self, lane_name: str) -> None:
        tool = CATALOG.get(lane_name)
        if not tool or not tool.sign_in:
            raise ValueError("This AI cannot be signed in from here.")
        refresh_path()
        program = shutil.which(tool.sign_in[0])
        if not program:
            raise RuntimeError(f"Install {tool.label} first.")
        job = self._begin(lane_name, "sign_in", "Opening the sign-in page…")

        def finish() -> tuple[bool, str]:
            if sign_in_state(tool, self.root) == "yes":
                return True, f"Signed in to {tool.label}."
            return False, "The sign-in did not finish. Try again."

        self._spawn(job, [program, *tool.sign_in[1:]], finish)

    def submit_code(self, lane_name: str, code: str) -> None:
        job = self.jobs.get(lane_name)
        cleaned = code.strip()
        if not job or job.action != "sign_in" or job.state != "working" or not job.process:
            raise RuntimeError("This sign-in is over. Press Sign in again.")
        if not cleaned or any(ord(character) < 32 for character in cleaned):
            raise ValueError("Paste the code from the sign-in page.")
        assert job.process.stdin is not None
        job.process.stdin.write(cleaned.encode() + b"\n")
        job.process.stdin.flush()
        job.message = "Checking the code…"

    def cancel(self, lane_name: str) -> None:
        job = self.jobs.get(lane_name)
        if job and job.state == "working" and job.process:
            job.is_cancelled = True
            stop_process(job.process)

    def test(self, lane_name: str) -> None:
        job = self._begin(lane_name, "test", "Trying one small task. This can take a minute…")
        lane = self.config["lanes"][lane_name]

        def work() -> None:
            try:
                is_passed, message = test_lane(lane_name, lane)
                if is_passed is not None:
                    save_test(self.root, lane_name, is_passed, lane["command"])
            except Exception as exc:  # shown on the card
                is_passed, message = False, str(exc)
            job.message = message
            job.state = "done" if is_passed else "failed"

        threading.Thread(target=work, daemon=True, name=f"setup-test-{lane_name}").start()

    def close(self) -> None:
        for lane_name in list(self.jobs):
            self.cancel(lane_name)

    def _spawn(self, job: Job, command: list[str], finish: Any) -> None:
        """Runs a catalog command, keeping stdin open so a sign-in code can be sent to it."""
        try:
            job.process = subprocess.Popen(
                command,
                cwd=self.root,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        except OSError as exc:
            job.state, job.message = "failed", str(exc)
            return

        def follow() -> None:
            process = job.process
            assert process is not None and process.stdout is not None
            while chunk := process.stdout.read1(4096):  # prompts arrive without a line end
                job.output += chunk.decode("utf-8", errors="replace")
                if job.action == "sign_in" and not job.url:
                    job.url = find_sign_in_url(job.output)
                    if job.url:
                        job.message = "Finish signing in on the page that opened in your browser."
            process.wait()
            is_done, message = (False, "Cancelled.") if job.is_cancelled else finish()
            job.url = ""
            job.message = message
            job.state = "done" if is_done else "failed"

        threading.Thread(target=follow, daemon=True, name="setup-job").start()


# ---------------------------------------------------------------------- where finished work goes
def save_publishing(config: dict[str, Any], is_pushing: bool) -> None:
    root = Path(config["root"])
    if is_pushing and not (github := github_state(root))["can_push"]:
        raise RuntimeError(github["reason"])
    remote = PUSH_REMOTE if is_pushing else LOCAL_ONLY_REMOTE
    save_setting(root, "remote", remote)
    config["remote"] = remote


# ---------------------------------------------------------------------- applications menu
def is_shortcut_supported() -> bool:
    return sys.platform.startswith("linux") and bool(shutil.which("uv"))


def shortcut_path() -> Path:
    data_home = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(data_home) / "applications" / "handoff.desktop"


def desktop_quote(text: str) -> str:
    """Quotes one argument for an Exec line (Desktop Entry spec, "The Exec key")."""
    escaped = re.sub(r'(["`$\\])', r"\\\1", text).replace("%", "%%")
    return '"' + escaped.replace("\\", "\\\\") + '"'


def add_shortcut(root: Path) -> None:
    """Adds Handoff to the applications menu, so opening it never needs a terminal again."""
    program = shutil.which("uv")
    if not is_shortcut_supported() or not program:
        raise RuntimeError("Shortcuts can only be added on Linux for now.")
    command = " ".join(
        [
            desktop_quote(program),
            "run",
            "--project",
            desktop_quote(str(root)),
            "data-factory",
            "app",
        ]
    )
    path = shortcut_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "[Desktop Entry]\nType=Application\nName=Handoff\n"
        "Comment=Several AI coding assistants, one team\n"
        f"Exec={command}\nTerminal=false\nCategories=Development;\n",
        encoding="utf-8",
    )
