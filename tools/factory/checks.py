"""Runs a project's checks, as its contract names them, in a folder. Owned by Handoff, not the project.

The code that judges an agent's work never comes from the folder it judges: the engine calls this
module in its own process, on a clean copy of the exact commit. A check is a plain command (an
argument list, no shell). It passes when it exits 0 and prints none of the contract's error markers.
Direct pytest checks must also report at least one non-skipped test.
Output is kept short on purpose: failing lines plus a short tail, never a full log.
"""
from __future__ import annotations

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


def _run_required(command: list[str], folder: Path, timeout: int, runner: Runner) -> tuple[int, str]:
    """Use pytest's structured results. Other commands own their exit-status semantics."""
    program = Path(command[0]).name.lower().removesuffix(".exe")
    args = command[1:]
    if re.fullmatch(r"python[0-9.]*", program):
        while args and args[0] in ("-P", "-B", "-I", "-u"):
            args = args[1:]
        if args[:2] == ["-m", "pytest"]:
            program = "pytest"
    if program not in ("pytest", "py.test"):
        return runner(command, folder, timeout)

    with tempfile.TemporaryDirectory() as directory:
        # Let pytest write the requested artifact itself. Never reuse an unchanged report.
        report = None
        for index, arg in enumerate(command):
            if arg == "--":
                break
            option, separator, value = arg.partition("=")
            if option in ("--junitxml", "--junit-xml"):
                if not separator:
                    value = next(iter(command[index + 1:]), "")
                if not value or value.startswith("-"):
                    return 1, "Missing pytest report path."
                report = folder / Path(value).expanduser()
        if report is None:
            report = Path(directory) / "results.xml"
            command = [*command, f"--junitxml={report}"]
        previous = report.read_bytes() if report.is_file() else None
        code, output = runner(command, folder, timeout)
        if code:
            return code, output
        try:
            current = report.read_bytes()
            if current == previous:
                return 1, output + "\nPytest report unchanged."
            cases = ET.fromstring(current).iter("testcase")
            if any(case.find("skipped") is None for case in cases):
                return code, output
        except (OSError, ET.ParseError):
            return 1, output + "\nMissing or invalid pytest results."
        return 1, output + "\nNo tests ran (empty or all skipped)."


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
