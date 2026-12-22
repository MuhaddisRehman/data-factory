"""Trusted approval: what a person approves is exactly what reaches their main branch.

When a ticket's checks pass, the engine saves a verification record: the exact commit that was checked,
the main branch it is meant for and the commit main was at, a fingerprint of the checks that ran, and
each check's one-line result. The record has an id made from all of that.

Approving names that id. It is refused when anything it covers has changed since: the ticket's branch,
the checks in factory.yaml, or main itself (when main gained commits the checked commit does not
contain). Only then is main moved, and only by a fast-forward to the checked commit, so main ends up
with exactly the tree whose checks passed. Nothing is merged that was not checked.

Records live in .factory/verifications/, which Git never sees, so a restart keeps them.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

RECORDS_FOLDER = Path(".factory") / "verifications"
ID_LENGTH = 16
CONTRACT_KEYS = ("checks", "setup", "tests", "check_settings", "error_markers")
CHECK_LINE = re.compile(r"^\[(?P<name>[^\]]+)\] (?P<verdict>ok|FAILED)\b ?(?P<rest>.*)$")

# Why an approval is refused. The page shows these words, so they say what to do next.
BRANCH_MOVED = "Its branch changed after the checks ran, so it is not the work that passed. Check it again."
CHECKS_CHANGED = "The checks in factory.yaml changed since this work passed them. Check it again."
MAIN_MOVED = "Main has new commits since these checks ran. Check it again against the newest main."
NOT_RECORDED = "There is no record of what was checked. Check it again."
OUT_OF_DATE = "This page showed an older check of this ticket. Look again at what was checked, then approve."
MAIN_ELSEWHERE = "Main is open in another folder ({folder}), so it can't be moved from here."

Git = Callable[[list[str], Path], tuple[int, str]]


class ApprovalRefused(ValueError):
    """An approval that no longer matches what was checked. The message says why, in plain words."""


@dataclass
class CheckResult:
    name: str
    is_passed: bool
    summary: str = ""


@dataclass
class Verification:
    ticket: str
    branch: str
    candidate: str  # the exact commit whose checks passed
    target: str  # the main branch's name
    target_commit: str  # where main was when the checks ran
    contract: str  # fingerprint of the checks that ran
    checks: list[CheckResult] = field(default_factory=list)
    checked_at: str = ""
    covers: str = ""  # the feature ticket a tests ticket comes with: both are approved together
    id: str = ""

    def __post_init__(self) -> None:
        self.checks = [check if isinstance(check, CheckResult) else CheckResult(**check)
                       for check in self.checks]
        if not self.id:
            self.id = self.make_id()

    def make_id(self) -> str:
        """Changes whenever anything the person is shown changes."""
        content = {key: value for key, value in asdict(self).items() if key != "id"}
        digest = hashlib.sha256(json.dumps(content, sort_keys=True).encode("utf-8")).hexdigest()
        return digest[:ID_LENGTH]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Verification":
        known = set(cls.__dataclass_fields__)
        return cls(**{key: value for key, value in data.items() if key in known})


def contract_fingerprint(contract: dict[str, Any]) -> str:
    """Identifies the checks a project runs. Anything that could change a verdict is in it."""
    relevant = {key: contract.get(key) for key in CONTRACT_KEYS}
    digest = hashlib.sha256(json.dumps(relevant, sort_keys=True, default=str).encode("utf-8"))
    return digest.hexdigest()[:ID_LENGTH]


def check_results(report: str) -> list[CheckResult]:
    """Each check's verdict and one line about it, read from the report checks.run_all writes."""
    results: list[CheckResult] = []
    for line in report.splitlines():
        found = CHECK_LINE.match(line.strip())
        if found:
            results.append(CheckResult(found["name"], found["verdict"] == "ok", found["rest"].strip()))
    return results


def record_path(root: Path, key: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", key)
    return root / RECORDS_FOLDER / f"{safe}.json"


def save(root: Path, record: Verification) -> None:
    path = record_path(root, record.ticket)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(record.to_dict(), indent=2), encoding="utf-8")
    temporary.replace(path)


def load(root: Path, key: str) -> Verification | None:
    """The saved record, or None when there is none or it was tampered with."""
    path = record_path(root, key)
    try:
        record = Verification.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None
    return record if record.id == record.make_id() and record.ticket == key else None


def forget(root: Path, key: str) -> None:
    record_path(root, key).unlink(missing_ok=True)


def _rev(git: Git, root: Path, ref: str) -> str:
    code, out = git(["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], root)
    return out.strip() if code == 0 else ""


def _is_ancestor(git: Git, root: Path, older: str, newer: str) -> bool:
    return git(["merge-base", "--is-ancestor", older, newer], root)[0] == 0


def problem(record: Verification | None, git: Git, root: Path, contract: dict[str, Any],
            ready_commit: str) -> str:
    """Why this record can't be approved now, or "" when it can. Asks git only cheap questions."""
    if record is None or not ready_commit or record.candidate != ready_commit:
        return NOT_RECORDED
    if _rev(git, root, f"refs/heads/{record.branch}") != record.candidate:
        return BRANCH_MOVED
    if contract_fingerprint(contract) != record.contract:
        return CHECKS_CHANGED
    main = _rev(git, root, f"refs/heads/{record.target}")
    if main and not _is_ancestor(git, root, main, record.candidate):
        return MAIN_MOVED  # main gained commits that were never checked together with this work
    return ""


def is_merged(record: Verification, git: Git, root: Path) -> bool:
    """Whether main already contains the checked commit (a crash after merging, say)."""
    main = _rev(git, root, f"refs/heads/{record.target}")
    return bool(main) and _is_ancestor(git, root, record.candidate, main)


def _folder_with(git: Git, root: Path, branch: str) -> Path | None:
    """The folder that has `branch` checked out, if any."""
    code, out = git(["worktree", "list", "--porcelain"], root)
    folder: Path | None = None
    for line in out.splitlines() if code == 0 else []:
        if line.startswith("worktree "):
            folder = Path(line[len("worktree "):])
        elif line.strip() == f"branch refs/heads/{branch}" and folder is not None:
            return folder
    return None


def merge(record: Verification, git: Git, root: Path) -> str:
    """Moves main forward to exactly the checked commit and returns it. Raises ApprovalRefused when
    main can't be moved safely; main is then unchanged."""
    target = f"refs/heads/{record.target}"
    main = _rev(git, root, target)
    folder = _folder_with(git, root, record.target)
    if folder is None:
        # Not checked out anywhere: move the branch only if it is still where it was a moment ago.
        old = main or "0" * len(record.candidate)
        code, out = git(["update-ref", "-m", f"Handoff: approved {record.ticket}", target, record.candidate, old],
                        root)
    elif folder.resolve() == root.resolve():
        # The project folder is on main: a fast-forward keeps the person's uncommitted edits, and git
        # refuses by itself when the approved work would overwrite one of them.
        code, out = git(["merge", "--ff-only", "--no-edit", record.candidate], root)
    else:
        raise ApprovalRefused(MAIN_ELSEWHERE.format(folder=folder))
    if code != 0:
        detail = " ".join(out.strip().splitlines()[-3:])
        raise ApprovalRefused(f"Main was not changed: git said {detail or f'exit {code}'}")
    if _rev(git, root, target) != record.candidate:
        raise ApprovalRefused("Main moved while merging, so this work was not merged. Check it again.")
    return record.candidate
