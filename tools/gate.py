#!/usr/bin/env python3
"""Deterministic gates. The same command runs on every machine, in pre-commit and in CI.

    python tools/gate.py all                  # every check in the stack profile, then protect
    python tools/gate.py test                 # one check by name (names come from factory.yaml)
    python tools/gate.py protect --base origin/main   # agent-branch file rules

The checks are not hard-coded: they come from the `stack` block in factory.yaml, so the same
gate serves a Python project, a Godot game (docs/stacks/godot.yaml) or anything with a CLI.
`{python}` in a check's command is replaced with the interpreter running this script.
Output is kept short on purpose: failing lines plus a short tail, never a full log.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.factory.config import load_config, stack_profile  # noqa: E402
from tools.factory.model import PROTECTED, protect_violations  # noqa: E402,F401

AGENT_BRANCH = re.compile(r"^agent/(?P<lane>[\w.-]+)/(?P<key>[\w.-]+?)-(?P<kind>impl|tests)$")
KIND_TRAILER = re.compile(r"^Agent-Kind:\s*(impl|tests)\s*$", re.MULTILINE)
FAIL_PREFIXES = ("FAIL", "ERROR", "E   ")


def _short(text: str, markers: tuple[str, ...] = (), tail: int = 25) -> str:
    lines = text.splitlines()
    end = lines[-tail:]
    flagged = [line for line in lines[:-tail]
               if any(m in line for m in markers) or line.startswith(FAIL_PREFIXES)]
    return "\n".join(flagged + ["..."] + end if flagged else end)


def _run(cmd: list[str], timeout: int = 300, cwd: Path = ROOT) -> tuple[int, str]:
    try:
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                              encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return 127, f"command not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s: {' '.join(cmd)}"
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def expand(command: list[str]) -> list[str]:
    return [str(part).replace("{python}", sys.executable) for part in command]


def run_check(check: dict[str, Any], markers: tuple[str, ...]) -> bool:
    """A check passes when its command exits 0 and prints none of the stack's error markers."""
    name = check["name"]
    code, out = _run(expand(check["run"]), timeout=int(check.get("timeout", 300)))
    broken = [m for m in markers if m in out]
    if code == 0 and not broken:
        last = next((line for line in reversed(out.splitlines()) if line.strip()), "")
        print(f"[{name}] ok  {last[:100]}")
        return True
    hint = f"  (fix with: {check['fix']})" if check.get("fix") else ""
    print(f"[{name}] FAILED{hint}\n{_short(out, markers)}")
    return False


def current_branch() -> str:
    if os.environ.get("GITHUB_HEAD_REF"):  # pull_request builds in GitHub Actions
        return os.environ["GITHUB_HEAD_REF"]
    _, out = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    return out.strip()


def branch_kind(branch: str) -> str | None:
    match = AGENT_BRANCH.match(branch)
    return match.group("kind") if match else None


def commit_kind(message: str, branch: str) -> str | None:
    """A commit's kind comes from its Agent-Kind trailer (written by the dispatcher).
    Commits without one on an agent branch take the branch's kind (an agent committing by itself).
    Commits without one on a human branch are human work: no agent rules."""
    match = KIND_TRAILER.search(message)
    return match.group(1) if match else branch_kind(branch)


def gate_protect(base: str, tests_dir: str, stack_protected: list[str]) -> bool:
    """Checks every commit since `base` against the rules for its own kind, so a combined
    impl+tests branch passes while a tests commit that edits app code still fails."""
    branch = current_branch()
    code, out = _run(["git", "log", "--no-merges", "--format=%H%x00%B%x1e", f"{base}..HEAD"])
    if code != 0:
        if branch_kind(branch):  # fail closed: agent work must always be checkable
            print(f"[protect] FAILED: cannot read commits since {base} on agent branch {branch}")
            return False
        print(f"[protect] skipped: cannot read commits since {base}")
        return True
    problems: list[str] = []
    commits = [entry.strip("\n") for entry in out.split("\x1e") if entry.strip()]
    for entry in commits:
        sha, _, message = entry.partition("\x00")
        _, files = _run(["git", "diff-tree", "--no-commit-id", "--name-only", "-r", sha])
        changed = [line.strip() for line in files.splitlines() if line.strip()]
        for problem in protect_violations(commit_kind(message, branch), changed, tests_dir, stack_protected):
            problems.append(f"{sha[:8]} {problem}")
    if problems:
        print(f"[protect] FAILED on {branch}\n" + "\n".join(problems))
        return False
    print(f"[protect] ok  {branch} ({len(commits)} commits checked)")
    return True


def main(argv: list[str] | None = None) -> int:
    profile = stack_profile(load_config(ROOT))
    checks = {check["name"]: check for check in profile["checks"]}
    markers = tuple(profile.get("error_markers") or ())

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("gate", choices=[*checks, "protect", "all"], nargs="?", default="all")
    parser.add_argument("--base", default="origin/main", help="branch to diff against for protect")
    args = parser.parse_args(argv)

    selected = [*checks, "protect"] if args.gate == "all" else [args.gate]
    print(f"stack: {profile['name']}")
    results = [gate_protect(args.base, profile["tests_dir"], profile["protected"]) if name == "protect"
               else run_check(checks[name], markers) for name in selected]
    if all(results):
        print("GATES PASSED")
        return 0
    print("GATES FAILED")
    return 1


if __name__ == "__main__":
    sys.exit(main())
