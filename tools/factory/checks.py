"""Runs a project's checks, as its contract names them, in a folder. Owned by Handoff, not the project.

The code that judges an agent's work never comes from the folder it judges: the engine calls this
module in its own process, on a clean copy of the exact commit. A check is a plain command (an
argument list, no shell). It passes when it exits 0 and prints none of the contract's error markers.
Direct pytest checks must also report at least one non-skipped test.
Output is kept short on purpose: failing lines plus a short tail, never a full log.
"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable

FAIL_PREFIXES = ("FAIL", "ERROR", "E   ")
DEFAULT_TIMEOUT_SECONDS = 300
TAIL_LINES = 25
TEST_CHECK_NAME = "test"
NOT_FOUND_CODE = 127
TIMED_OUT_CODE = 124
LAST_LINE_WIDTH = 100

Runner = Callable[[list[str], Path, int], tuple[int, str]]


def run_command(command: list[str], folder: Path, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> tuple[int, str]:
    """Runs one command in `folder` and returns its exit code and its output."""
    program = shutil.which(command[0]) or command[0]  # finds .cmd and .exe shims on Windows
    try:
        process = subprocess.run([program, *command[1:]], cwd=folder, capture_output=True, text=True,
                                 timeout=timeout, encoding="utf-8", errors="replace",
                                 stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        return NOT_FOUND_CODE, f"command not found: {command[0]}"
    except subprocess.TimeoutExpired:
        return TIMED_OUT_CODE, f"timed out after {timeout}s: {' '.join(command)}"
    return process.returncode, (process.stdout or "") + (process.stderr or "")


def shorten(text: str, markers: tuple[str, ...] = (), tail: int = TAIL_LINES) -> str:
    lines = text.splitlines()
    end = lines[-tail:]
    flagged = [line for line in lines[:-tail]
               if any(marker in line for marker in markers) or line.startswith(FAIL_PREFIXES)]
    return "\n".join(flagged + ["..."] + end if flagged else end)


_PYTHON_FLAGS = frozenset("bBdEhiIOPqRsSuvVx")
_PYTHON_VALUED = frozenset("cmWX")
_REPORT_OPTIONS = ("--junitxml", "--junit-xml")


def _pytest_arguments(command: list[str]) -> list[str] | None:
    """Return pytest's own arguments for direct pytest commands, otherwise None."""
    program = Path(command[0]).name.lower().removesuffix(".exe")
    if program in ("pytest", "py.test"):
        return command[1:]
    if not re.fullmatch(r"python[0-9.]*", program):
        return None
    index = 1
    while index < len(command):
        arg = command[index]
        index += 1
        option, equals, _ = arg.partition("=")
        if option == "--check-hash-based-pycs":
            if not equals:
                index += 1
            continue
        if arg == "-" or not arg.startswith("-") or arg.startswith("--"):
            return None  # Script, stdin, "--" or unsupported long option: later args are not ours.
        for position, flag in enumerate(arg[1:], 2):
            if flag in _PYTHON_VALUED:
                value = arg[position:]
                if not value:
                    if index == len(command):
                        return None
                    value, index = command[index], index + 1
                if flag in "cm":
                    return command[index:] if (flag, value) == ("m", "pytest") else None
                break  # -W / -X consumed their value.
            if flag not in _PYTHON_FLAGS:
                return None
    return None


def _with_private_report(command: list[str], arguments: list[str], report: Path) -> tuple[list[str], str | None]:
    """Swap pytest report options (before "--") for a private one; return the last explicit destination."""
    index = len(command) - len(arguments)
    kept, destination = command[:index], None
    while index < len(command) and command[index] != "--":
        option, equals, value = command[index].partition("=")
        if option in _REPORT_OPTIONS:
            if not equals:
                index += 1
                value = command[index] if index < len(command) else ""
                if value.startswith("-"):
                    value = ""
            if not value:
                raise ValueError("Missing pytest report path.")
            destination = value
        else:
            kept.append(command[index])
        index += 1
    return [*kept, f"--junitxml={report}", *command[index:]], destination


def _report_problem(report: Path) -> str | None:
    """Describe why a fresh pytest JUnit report does not prove a passing run."""
    try:
        root = ET.fromstring(report.read_bytes())
    except (OSError, ET.ParseError, LookupError, ValueError):
        root = None
    if root is None or root.tag not in ("testsuites", "testsuite"):
        return "Missing or invalid pytest results."
    cases = list(root.iter("testcase"))
    if any(case.find("failure") is not None or case.find("error") is not None for case in cases):
        return "Pytest reported failed tests."
    if all(case.find("skipped") is not None for case in cases):
        return "No tests ran (empty or all skipped)."
    return None


def _run_required(command: list[str], folder: Path, timeout: int, runner: Runner) -> tuple[int, str]:
    """Use pytest's structured results. Other commands own their exit-status semantics."""
    arguments = _pytest_arguments(command)
    if arguments is None:
        return runner(command, folder, timeout)
    with tempfile.TemporaryDirectory() as directory:
        report = Path(directory) / "results.xml"  # Fresh per invocation: never stale.
        try:
            command, destination = _with_private_report(command, arguments, report)
        except ValueError as error:
            return 1, str(error)
        code, output = runner(command, folder, timeout)
        if destination and report.is_file():
            target = folder / Path(os.path.expandvars(destination)).expanduser()
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(report, target)
            except OSError as error:
                return code or 1, f"{output}\nCould not write pytest report: {error}"
        if code:
            return code, output
        problem = _report_problem(report)
        return (1, f"{output}\n{problem}") if problem else (code, output)


def run_check(check: dict[str, Any], folder: Path, markers: tuple[str, ...] = (),
              runner: Runner = run_command) -> tuple[bool, str]:
    """Runs one check. Returns whether it passed and a short report that starts with `[name]`."""
    name = check["name"]
    command = [str(part) for part in check.get("run") or []]
    if not command or not command[0].strip():
        return False, f"[{name}] FAILED: missing command"
    try:
        code, output = _run_required(command, folder, int(check.get("timeout", DEFAULT_TIMEOUT_SECONDS)), runner)
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, f"[{name}] FAILED: {error}"
    broken = [marker for marker in markers if marker in output]
    if code == 0 and not broken:
        last = next((line for line in reversed(output.splitlines()) if line.strip()), "")
        return True, f"[{name}] ok  {last[:LAST_LINE_WIDTH]}"
    hint = f"  (fix with: {check['fix']})" if check.get("fix") else ""
    return False, f"[{name}] FAILED{hint}\n{shorten(output, markers)}"


def run_all(contract: dict[str, Any], folder: Path, runner: Runner = run_command,
            names: list[str] | None = None) -> tuple[bool, str]:
    """Runs the contract's checks in order (or only those in `names`). Every check runs, so the agent
    hears about every failure at once. Returns whether all passed and the joined reports."""
    markers = tuple(contract.get("error_markers") or ())
    checks = contract.get("checks") or []
    selected = [check for check in checks if names is None or check["name"] in names]
    if not selected:
        return False, "[verification] FAILED: no checks selected"
    results = [run_check(check, folder, markers, runner) for check in selected]
    return all(is_passed for is_passed, _ in results), "\n".join(report for _, report in results)


def fix_commands(contract: dict[str, Any]) -> list[list[str]]:
    """The checks' `fix` commands (formatters, say), run before checking so they cost no tokens."""
    return [shlex.split(str(check["fix"])) for check in contract["checks"] if check.get("fix")]


def test_command(contract: dict[str, Any]) -> str:
    """The command an agent should run before it finishes: the check named `test`, else none."""
    for check in contract["checks"]:
        if check["name"] == TEST_CHECK_NAME:
            return shlex.join(str(part) for part in check["run"])
    return ""
