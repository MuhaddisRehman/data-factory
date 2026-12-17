"""Tickets and the pure scheduling rules. No I/O here, so every rule is unit-tested."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

ACTIVE = "in_progress"


@dataclass
class Ticket:
    key: str
    summary: str
    status: str = "todo"
    difficulty: str = "medium"
    kind: str = "impl"
    files: list[str] = field(default_factory=list)
    acceptance: list[str] = field(default_factory=list)
    depends_on: list[str] = field(default_factory=list)
    covers: str = ""
    lane: str = ""
    claimed_by: str = ""
    claimed_lane: str = ""
    claimed_at: str = ""
    branch: str = ""
    built_lane: str = ""
    resume_branch: str = ""  # work to continue: left at a usage limit, or an attempt a person put back
    ready_commit: str = ""  # the exact commit that passed its checks: approving sends this one
    published: str = ""  # set once approved and sent: the pull request's address, or the branch name
    note: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Ticket":
        known = {f for f in cls.__dataclass_fields__}
        clean = {k: v for k, v in data.items() if k in known and v is not None}
        for list_key in ("files", "acceptance", "depends_on"):
            if isinstance(clean.get(list_key), str):
                clean[list_key] = [clean[list_key]]
        return cls(**clean)

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if v not in ("", [], None)}


BRANCH_PREFIX = "agent/"
RETRY_NOTE = ("An earlier attempt at this ticket ({lane}) is already in your files, but it was not accepted. "
              "Continue from it and fix what is wrong, do not start over.")
RESUME_NOTE = ("Another lane ({lane}) started this ticket and hit its usage limit. Its unfinished work "
               "is already in your files: continue it, do not start over.")


def branch_name(ticket: Ticket, lane: str) -> str:
    return f"{BRANCH_PREFIX}{lane}/{ticket.key}-{ticket.kind}"


def resume_lane(branch: str) -> str:
    """The lane that left unfinished work on `branch` (named by branch_name), or "" for none."""
    if not branch.startswith(BRANCH_PREFIX):
        return ""
    return branch[len(BRANCH_PREFIX):].split("/", 1)[0]


def lane_may_take(ticket: Ticket, lane_name: str, lane: dict[str, Any]) -> bool:
    if ticket.lane:
        return ticket.lane == lane_name
    return ticket.difficulty in (lane.get("takes") or [])


def files_overlap(a: Ticket, b: Ticket) -> bool:
    return bool(set(a.files) & set(b.files))


def blockers(ticket: Ticket, by_key: dict[str, Ticket], lane_name: str) -> list[str]:
    """Reasons this ticket cannot start on this lane right now. Empty list = ready."""
    reasons = []
    for dep in ticket.depends_on:
        if dep not in by_key:
            reasons.append(f"depends on unknown {dep}")
        elif by_key[dep].status != "done":
            reasons.append(f"waiting for {dep} to merge")
    if ticket.covers:
        covered = by_key.get(ticket.covers)
        if covered is None:
            reasons.append(f"covers unknown {ticket.covers}")
        elif covered.status != "built":
            reasons.append(f"waiting for {ticket.covers} to be built")
        elif covered.built_lane == lane_name:
            reasons.append(f"{ticket.covers} was built by {lane_name}; tests need a different vendor")
    for other in by_key.values():
        if other.key != ticket.key and other.status == ACTIVE and files_overlap(ticket, other):
            reasons.append(f"shares files with {other.key}, in progress by {other.claimed_by}")
    return reasons


def ready_tickets(tickets: list[Ticket], lane_name: str, lane: dict[str, Any]) -> list[Ticket]:
    """Every ticket this lane could start now, in queue order (queue order = priority)."""
    by_key = {t.key: t for t in tickets}
    return [ticket for ticket in tickets
            if ticket.status == "todo" and lane_may_take(ticket, lane_name, lane)
            and not blockers(ticket, by_key, lane_name)]


def pick_ticket(tickets: list[Ticket], lane_name: str, lane: dict[str, Any]) -> Ticket | None:
    """First ready ticket in queue order (queue order = priority)."""
    ready = ready_tickets(tickets, lane_name, lane)
    return ready[0] if ready else None


def lost_claim_race(mine: Ticket, tickets: list[Ticket]) -> Ticket | None:
    """After claiming, another person may have claimed an overlapping ticket at the same moment.
    The earlier claim wins (ties go to the smaller key). Returns the winner if we lost."""
    for other in tickets:
        if other.key == mine.key or other.status != ACTIVE or not files_overlap(mine, other):
            continue
        if (other.claimed_at, other.key) < (mine.claimed_at, mine.key):
            return other
    return None


def covering_ticket(built: Ticket, tickets: list[Ticket]) -> Ticket | None:
    for ticket in tickets:
        if ticket.covers == built.key and ticket.status in ("todo", ACTIVE):
            return ticket
    return None


def build_prompt(ticket: Ticket, covered: Ticket | None = None, last_failure: str = "",
                 tests_dir: str = "tests/", resumed_from: str = "", is_retry: bool = False) -> str:
    lines = [
        f"# Ticket {ticket.key}: {ticket.summary}",
        "",
        "Follow AGENTS.md in the repository root. It overrides anything below.",
        "",
        f"Kind: {ticket.kind}",
    ]
    if ticket.kind == "tests":
        lines.append(f"Edit only files in {tests_dir}. Do not change application code.")
        if covered:
            lines.append(f"You are writing tests for {covered.key} ({covered.summary}), already implemented here.")
    else:
        lines.append(f"Do not edit anything in {tests_dir}.")
    if resumed_from:
        lines += ["", (RETRY_NOTE if is_retry else RESUME_NOTE).format(lane=resumed_from)]
    if ticket.files:
        lines += ["", "Files:"] + [f"- {f}" for f in ticket.files]
    if ticket.acceptance:
        lines += ["", "Acceptance:"] + [f"- {a}" for a in ticket.acceptance]
    lines += ["", "Before finishing, run: python tools/gate.py test",
              "Do not run the other gates: the factory formats your code and runs every gate after you "
              "finish, and gives you back only what failed."]
    if last_failure:
        lines += ["", "Your previous attempt failed these gates. Fix the cause:", "```", last_failure, "```"]
    return "\n".join(lines) + "\n"


def gate_failure_summary(gate_output: str) -> str:
    """One line for the log: which gates failed and the first line of the first reason,
    e.g. "lint (F821 Undefined name `x`)". Empty if no gate reported FAILED."""
    lines = gate_output.splitlines()
    failed, reason = [], ""
    for index, line in enumerate(lines):
        if line.startswith("[") and "] FAILED" in line:
            failed.append(line[1:line.index("]")])
            following = lines[index + 1].strip() if index + 1 < len(lines) else ""
            if not reason and following and not following.startswith("["):
                reason = following
    if not failed:
        return ""
    return ", ".join(failed) + (f" ({reason})" if reason else "")


def matches_limit(output: str, patterns: list[str]) -> bool:
    lowered = output.lower()
    return any(p.lower() in lowered for p in patterns)
