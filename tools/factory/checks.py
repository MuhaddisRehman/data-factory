"""Runs a project's checks, as its contract names them, in a folder. Owned by Handoff, not the project.

The code that judges an agent's work never comes from the folder it judges: the engine calls this
module in its own process, on a clean copy of the exact commit. A check is a plain command (an
argument list, no shell). It passes when it exits 0 and prints none of the contract's error markers.
Output is kept short on purpose: failing lines plus a short tail, never a full log.
"""
from __future__ import annotations

import shlex
import shutil
import subprocess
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


def run_check(check: dict[str, Any], folder: Path, markers: tuple[str, ...] = (),
              runner: Runner = run_command) -> tuple[bool, str]:
    """Runs one check. Returns whether it passed and a short report that starts with `[name]`."""
    name = check["name"]
    code, output = runner([str(part) for part in check["run"]], folder,
                          int(check.get("timeout", DEFAULT_TIMEOUT_SECONDS)))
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
    selected = [check for check in contract["checks"] if names is None or check["name"] in names]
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
