"""Setup without a terminal: find each AI's command-line tool, install it, sign in, test it, and
save the personal settings. The app's Set up page and `data-factory doctor` both use this module.

Only the commands in CATALOG can ever run from the page: a request names an AI, never a command.
Passwords are never seen here. Each tool signs in through its own browser page; at most the person
pastes back the one-time code that page shows, and it goes straight to the tool's stdin.
"""

from __future__ import annotations

import ast
import contextlib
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

from .config import LOCAL_FILE, save_setting
from .engine import docker_command, run_cmd
from .model import matches_limit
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
SIGNED_OUT_PATTERN = re.compile(
    r"not logged in|please sign in|sign in to|log ?in required|authentication required|"
    r"invalid authentication|please run /login|401 unauthorized|\"loggedIn\": false",
    re.IGNORECASE,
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


@dataclass(frozen=True)
class Tool:
    """One known AI tool. `status` exits 0 when signed in; `sign_in` prints a browser address."""

    label: str
    plan: str  # what the person needs to have
    help_url: str
    npm_package: str = ""
    status: tuple[str, ...] = ()
    sign_in: tuple[str, ...] = ()
    can_paste_code: bool = False


CATALOG: dict[str, Tool] = {
    "claude": Tool(
        label="Claude Code",
        plan="Uses your Claude plan",
        help_url="https://code.claude.com/docs/en/setup",
        npm_package="@anthropic-ai/claude-code",
        status=("claude", "auth", "status"),
        sign_in=("claude", "auth", "login"),
        can_paste_code=True,
    ),
    "codex": Tool(
        label="Codex",
        plan="Uses your ChatGPT plan",
        help_url="https://developers.openai.com/codex/cli",
        npm_package="@openai/codex",
        status=("codex", "login", "status"),
        sign_in=("codex", "login"),
    ),
    "antigravity": Tool(
        label="Google Antigravity",
        plan="Uses your Google account",
        help_url="https://antigravity.google/docs/getting-started",
        status=("agy", "models"),
        sign_in=("agy", "-p", "Reply with: ready"),
        can_paste_code=True,
    ),
    "gemini": Tool(
        label="Gemini CLI",
        plan="Uses your Google account or API key",
        help_url="https://github.com/google-gemini/gemini-cli",
        npm_package="@google/gemini-cli",
    ),
    "local": Tool(
        label="Local model",
        plan="Free; runs on this computer with Ollama and Codex",
        help_url="https://ollama.com/download",
    ),
}


# ---------------------------------------------------------------------- settings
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
def read_tests(root: Path) -> dict[str, Any]:
    try:
        return json.loads((root / TESTS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_test(root: Path, lane_name: str, is_passed: bool) -> None:
    results = read_tests(root)
    results[lane_name] = {"is_passed": is_passed, "at": time.strftime("%Y-%m-%d %H:%M")}
    path = root / TESTS_FILE
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(results, indent=2), encoding="utf-8")


def sign_in_state(tool: Tool | None, root: Path) -> str:
    """ "yes", "no", or "unknown" when the tool has no way to ask."""
    if tool is None or not tool.status:
        return "unknown"
    code, out = run_cmd(list(tool.status), root, STATUS_TIMEOUT_SECONDS)
    if SIGNED_OUT_PATTERN.search(out):
        return "no"
    return "yes" if code == 0 else "unknown"


def tool_view(root: Path, lane_name: str, lane: dict[str, Any], tests: dict[str, Any]) -> dict:
    tool = CATALOG.get(lane_name)
    is_docker = lane.get("isolation") == "docker"
    binary = "docker" if is_docker else lane["command"][0]
    is_installed = bool(shutil.which(binary))
    if lane_name == "local":
        is_installed = is_installed and bool(shutil.which("ollama"))
    can_check = is_installed and not is_docker
    return {
        "name": lane_name,
        "label": tool.label if tool else lane_name,
        "plan": tool.plan if tool else "Your own command",
        "help_url": tool.help_url if tool else "",
        "is_enabled": bool(lane.get("enabled")),
        "is_installed": is_installed,
        "signed_in": sign_in_state(tool, root) if can_check else "unknown",
        "can_install": bool(tool and tool.npm_package and shutil.which("npm")),
        "needs_node": bool(tool and tool.npm_package and not shutil.which("npm")),
        "can_sign_in": bool(tool and tool.sign_in) and not is_docker,
        "can_paste_code": bool(tool and tool.can_paste_code),
        "test": tests.get(lane_name),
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
        process.terminate()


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


def test_lane(lane_name: str, lane: dict[str, Any]) -> tuple[bool, str]:
    """Gives the AI one tiny real task in a throwaway folder, with the exact command the factory
    uses. Returns (passed, message for the person)."""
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
    if matches_limit(limit_text(out, lane.get("usage_format")), lane.get("limit_patterns") or []):
        return False, "It is at its usage limit right now. Try again later."
    if SIGNED_OUT_PATTERN.search(out):
        return False, "It is not signed in."
    if code == 124:
        return False, "It took too long to answer."
    if code == 127:
        return False, "It is not installed."
    detail = ESCAPES_PATTERN.sub("", out).strip()[-OUTPUT_SHOWN:]
    return False, f"It did not write the test file. {detail}".strip()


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
        tool = CATALOG.get(lane_name)
        npm = shutil.which("npm")
        if not tool or not tool.npm_package:
            raise ValueError("This AI cannot be installed from here.")
        if not npm:
            raise RuntimeError("Install Node.js first, then come back.")
        job = self._begin(lane_name, "install", f"Installing {tool.label}…")
        command = [npm, "install", "-g", tool.npm_package]
        self._spawn(job, command, lambda: self._after_install(lane_name, tool, job))

    def _after_install(self, lane_name: str, tool: Tool, job: Job) -> tuple[bool, str]:
        if job.process and job.process.returncode == 0:
            if shutil.which(self.config["lanes"][lane_name]["command"][0]):
                return True, f"{tool.label} is installed."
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
                save_test(self.root, lane_name, is_passed)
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
