#!/usr/bin/env python3
"""This repository's own gate command, for people, pre-commit and CI. The factory does not run it.

    python tools/gate.py all                  # every check in the contract, then protect
    python tools/gate.py test                 # one check by name (names come from factory.yaml)
    python tools/gate.py protect --base origin/main   # agent-branch file rules

A thin wrapper: the checks come from the `contract` block in factory.yaml and run through
tools/factory/checks.py, the same code the factory runs in its own process on an agent's work.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.factory.checks import run_check, run_command  # noqa: E402
from tools.factory.config import load_config, project_contract  # noqa: E402
from tools.factory.model import PROTECTED, protect_violations  # noqa: E402,F401

AGENT_BRANCH = re.compile(r"^agent/(?P<lane>[\w.-]+)/(?P<key>[\w.-]+?)-(?P<kind>impl|tests)$")
KIND_TRAILER = re.compile(r"^Agent-Kind:\s*(impl|tests)\s*$", re.MULTILINE)


def _run(command: list[str]) -> tuple[int, str]:
    return run_command(command, ROOT)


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


def gate_protect(base: str, tests: list[str], check_settings: list[str]) -> bool:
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
        for problem in protect_violations(commit_kind(message, branch), changed, tests, check_settings):
            problems.append(f"{sha[:8]} {problem}")
    if problems:
        print(f"[protect] FAILED on {branch}\n" + "\n".join(problems))
        return False
    print(f"[protect] ok  {branch} ({len(commits)} commits checked)")
    return True


def use_this_python() -> None:
    """Checks run `python` from PATH. Put this interpreter's folder first, so `python tools/gate.py` run
    from a virtual environment that is not activated still checks with that environment's tools."""
    folder = str(Path(sys.executable).parent)
    os.environ["PATH"] = folder + os.pathsep + os.environ.get("PATH", "")


def main(argv: list[str] | None = None) -> int:
    contract = project_contract(load_config(ROOT))
    checks = {check["name"]: check for check in contract["checks"]}
    markers = tuple(contract["error_markers"])

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("gate", choices=[*checks, "protect", "all"], nargs="?", default="all")
    parser.add_argument("--base", default="origin/main", help="branch to diff against for protect")
    args = parser.parse_args(argv)

    use_this_python()
    selected = [*checks, "protect"] if args.gate == "all" else [args.gate]
    print(f"contract: {contract['name'] or ROOT.name}")
    results = []
    for name in selected:
        if name == "protect":
            results.append(gate_protect(args.base, contract["tests"], contract["check_settings"]))
            continue
        is_passed, report = run_check(checks[name], ROOT, markers)
        print(report)
        results.append(is_passed)
    if all(results):
        print("GATES PASSED")
        return 0
    print("GATES FAILED")
    return 1


if __name__ == "__main__":
    sys.exit(main())
