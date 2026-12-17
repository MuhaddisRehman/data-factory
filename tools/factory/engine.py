"""Runs each enabled lane's sessions in their own threads: claim a ticket, work in a git worktree,
gate, retry once with the failure, then hand off (PR, built, or needs_human).

A lane may run several sessions at once (`sessions: N`, default 1): N copies of its CLI, each on
its own ticket and worktree. Lanes that share one login name the same `account:` (default: the lane's
own name). An account's usage limit rests every session on it, and `accounts: {name: {max_sessions:
K}}` caps how many of them run at once across its lanes."""
from __future__ import annotations

import json
import os
import random
import shlex
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .config import enabled_lanes, stack_profile
from .model import (
    Ticket,
    branch_name,
    build_prompt,
    covering_ticket,
    gate_failure_summary,
    blockers,
    lane_may_take,
    lost_claim_race,
    matches_limit,
    ready_tickets,
    resume_lane,
)
from .queues import now_iso
from .routing import choose_lane, describe, lane_records
from .usage import Usage, lane_usage, limit_text

LEARNED_ROUTING = "learned"  # `routing:` in factory.yaml; anything else = first free lane takes it
MAX_SESSIONS = 8
PHASE_LOG_TEXT = {"coding": "coding", "gates": "running gates"}  # read back by app_ui/events.py  # per lane; more would mostly burn a plan's limit faster
FALLBACK_NAME, FALLBACK_EMAIL = "Handoff", "handoff@localhost"  # used only when git has no name/email
HOOKS_SKIPPED = "Agent-Hooks: skipped"  # trailer on work saved although the project's commit hook refused it
COMMIT_BLOCKED = "failed to write commit object"  # git's words when signing fails: no agent can fix that
# what went wrong with a ticket that needs a person (first words of its note)
GATES_FAILED = "Gates still failing after retries"
HOOK_REFUSED = "The project's commit hook still refuses the change after retries"
NOTHING_CHANGED = "The agent changed no files, even after a retry"
COMMIT_FAILED = "Git could not commit the change"
CHECK_FAILURES = (GATES_FAILED, HOOK_REFUSED, COMMIT_FAILED)  # the agent finished, then a check said no
BLOCKED_PUSH_ADDRESS = "blocked-until-a-person-approves"
LIMIT_HIT = "hit its usage limit"
# what _save_unfinished did with work that is not ready
NOTHING, SAVED, SAVED_WITHOUT_HOOKS, NOT_SAVED = "nothing", "saved", "saved without hooks", "not saved"
LANE_INSTRUCTION = "Do the task described in .factory/task.md (read that file first), following AGENTS.md."


def run_cmd(cmd: list[str], cwd: Path, timeout: int = 1800, env: dict[str, str] | None = None) -> tuple[int, str]:
    """`env` adds to this process's environment."""
    exe = shutil.which(cmd[0]) or cmd[0]  # finds .cmd/.exe shims on Windows
    try:
        proc = subprocess.run([exe] + cmd[1:], cwd=cwd, capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL,  # codex exec waits on an open stdin
                              encoding="utf-8", errors="replace", env={**os.environ, **(env or {})})
    except FileNotFoundError:
        return 127, f"command not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s"
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def no_push_environment(remotes: list[str]) -> dict[str, str]:
    """Git settings for an agent's process that make `git push` to these remotes fail, while fetching
    still works: only a person's approval may send work out. The empty value clears an address the
    project set itself. This stops a well-meant push, not an agent set on getting around it."""
    start = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
    values = [(f"remote.{name}.pushurl", value) for name in remotes for value in ("", BLOCKED_PUSH_ADDRESS)]
    environment = {"GIT_CONFIG_COUNT": str(start + len(values))}
    for index, (key, value) in enumerate(values, start):
        environment |= {f"GIT_CONFIG_KEY_{index}": key, f"GIT_CONFIG_VALUE_{index}": value}
    return environment


def container_name(lane_name: str, ticket_key: str) -> str:
    return "df-" + "".join(c if c.isalnum() or c in "_.-" else "-" for c in f"{lane_name}-{ticket_key}")


def docker_command(cmd: list[str], workdir: Path, lane: dict[str, Any], container: str) -> list[str]:
    """Wraps a lane command so it runs in a container that can only see the ticket's worktree.
    CLI logins live in a named volume per CLI (log in once inside the container), never your own files."""
    docker = lane.get("docker") or {}
    home = docker.get("home_volume") or f"factory-home-{Path(cmd[0]).stem}"
    args = ["docker", "run", "--rm", "--name", container,
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--pids-limit", str(docker.get("pids_limit", 512)),
            "--memory", str(docker.get("memory", "4g")), "--cpus", str(docker.get("cpus", 2)),
            "-v", f"{workdir}:/work", "-w", "/work"]
    if (workdir / ".git").is_file():  # worktree pointer: read-only so the agent cannot break the factory's git
        args += ["-v", f"{workdir / '.git'}:/work/.git:ro"]
    args += ["-v", f"{home}:/home/node"] + [str(a) for a in docker.get("extra_args", [])]
    return args + [str(docker.get("image", "factory-lane"))] + cmd


def session_count(lane: dict[str, Any]) -> int:
    """A lane's `sessions:` setting, kept between 1 and MAX_SESSIONS."""
    try:
        wanted = int(lane.get("sessions", 1))
    except (TypeError, ValueError):
        wanted = 1
    return max(1, min(MAX_SESSIONS, wanted))


def account_limits(config: dict[str, Any], sessions: dict[str, int],
                   account_of: dict[str, str]) -> dict[str, int]:
    """How many sessions each account may run at once: its `max_sessions:`, or else every session
    of its lanes."""
    settings = config.get("accounts") or {}
    limits: dict[str, int] = {}
    for lane_name, account in account_of.items():
        limits[account] = limits.get(account, 0) + sessions[lane_name]
    for account in limits:
        cap = (settings.get(account) or {}).get("max_sessions")
        if isinstance(cap, int) and cap >= 1:
            limits[account] = min(limits[account], cap)
    return limits


class Dispatcher:
    def __init__(self, config: dict[str, Any], queue: Any, log: Callable[[str], None] = print,
                 runner: Callable[..., tuple[int, str]] = run_cmd, claim_jitter: float | None = None,
                 rng: random.Random | None = None) -> None:
        self.config = config
        self.queue = queue
        self.root = Path(config["root"])
        self.worker = config.get("worker", "unknown")
        self.lanes = enabled_lanes(config)
        self.tests_dir = stack_profile(config)["tests_dir"]
        self.runner = runner
        self._log = log
        self._log_lock = threading.Lock()
        self.cooldown_until: dict[str, float] = {}  # account -> when it may work again
        self.sessions = {name: session_count(lane) for name, lane in self.lanes.items()}
        self.account_of = {name: str(lane.get("account") or name) for name, lane in self.lanes.items()}
        self.account_limit = account_limits(config, self.sessions, self.account_of)
        self.busy: dict[str, int] = {name: 0 for name in self.lanes}  # sessions at work per lane
        self.account_busy: dict[str, int] = {account: 0 for account in self.account_limit}
        self.session_work: dict[str, str] = {}  # session label -> ticket key it works on
        # session label -> what it is doing now: {"phase": "coding" | "gates", "attempt", "since"}
        self.session_phase: dict[str, dict[str, Any]] = {}
        self.reserved: set[str] = set()  # ticket keys a session here is claiming or working on
        self.running_sessions: dict[str, int] = {}
        self.is_learned_routing = config.get("routing") == LEARNED_ROUTING
        self.rng = rng or random.Random()
        self.running_lanes = set(self.lanes)  # narrowed by run(only=...)
        self.routes: dict[str, str] = {}  # ticket key -> lane it was routed to
        self._routing_lock = threading.Lock()
        # one event per session; set when a ticket is routed to its lane or a session frees up
        self.wake = {name: [threading.Event() for _ in range(n)] for name, n in self.sessions.items()}
        self.stop = threading.Event()
        default_jitter = 2.0 if config.get("queue") == "jira" else 0.0
        self.claim_jitter = default_jitter if claim_jitter is None else claim_jitter
        self.remote = config.get("remote", "origin")
        self.main = config.get("main_branch", "main")
        self.has_remote = self._git(["remote", "get-url", self.remote], self.root)[0] == 0
        # Off: nothing leaves this computer until a person approves it (publish). On, for teams whose
        # computers hand work to each other: agent branches and pull requests go out as soon as they exist.
        self.is_sharing_early = self.has_remote and config.get("push_before_approval") is True

    # ------------------------------------------------------------------ sessions and accounts
    def label(self, lane_name: str, slot: int) -> str:
        """How a session is named in the log: the lane alone when it has one session."""
        return lane_name if self.sessions.get(lane_name, 1) == 1 else f"{lane_name}#{slot}"

    def rest_until(self, lane_name: str) -> float:
        return self.cooldown_until.get(self.account_of.get(lane_name, lane_name), 0.0)

    def is_resting(self, lane_name: str) -> bool:
        return time.monotonic() < self.rest_until(lane_name)

    def _has_free_session(self, lane_name: str) -> bool:
        """Call with the routing lock held."""
        account = self.account_of[lane_name]
        return (self.busy[lane_name] < self.sessions[lane_name]
                and self.account_busy[account] < self.account_limit[account])

    @property
    def busy_lanes(self) -> set[str]:
        """Lanes with no free session (kept for callers that think in whole lanes)."""
        with self._routing_lock:
            return {name for name in self.lanes if not self._has_free_session(name)}

    def _reserve(self, ticket: Ticket, lane_name: str, slot: int) -> bool:
        with self._routing_lock:
            if ticket.key in self.reserved or not self._has_free_session(lane_name):
                return False
            self.reserved.add(ticket.key)
            self.busy[lane_name] += 1
            self.account_busy[self.account_of[lane_name]] += 1
            self.session_work[self.label(lane_name, slot)] = ticket.key
            return True

    def _unreserve(self, ticket: Ticket, lane_name: str, slot: int) -> None:
        with self._routing_lock:
            self.reserved.discard(ticket.key)
            self.busy[lane_name] -= 1
            self.account_busy[self.account_of[lane_name]] -= 1
            self.session_work.pop(self.label(lane_name, slot), None)
            self.session_phase.pop(self.label(lane_name, slot), None)

    def _enter_phase(self, label: str, ticket: Ticket, phase: str, attempt: int) -> None:
        """Records what a session is doing, for the app, and logs it ("DEMO-5 attempt 1: coding")."""
        since = self.session_phase.get(label, {}).get("since", time.monotonic())
        self.session_phase[label] = {"phase": phase, "attempt": attempt, "since": since}
        self.log(label, f"{ticket.key} attempt {attempt}: {PHASE_LOG_TEXT[phase]}")

    def _rest_account(self, lane_name: str, minutes: float) -> None:
        self.cooldown_until[self.account_of[lane_name]] = time.monotonic() + minutes * 60

    # ------------------------------------------------------------------ helpers
    def log(self, lane: str, message: str) -> None:
        with self._log_lock:
            self._log(f"[{time.strftime('%H:%M:%S')}] [{lane}] {message}")

    def _git(self, args: list[str], cwd: Path) -> tuple[int, str]:
        return self.runner(["git"] + args, cwd, 300)

    def _git_remotes(self) -> list[str]:
        code, out = self._git(["remote"], self.root)
        return out.split() if code == 0 else []

    def _ref(self, branch: str) -> str:
        return f"{self.remote}/{branch}" if self.has_remote else branch

    # ------------------------------------------------------------------ saving an agent's work
    def _head(self, path: Path) -> str:
        code, out = self._git(["rev-parse", "HEAD"], path)
        return out.strip() if code == 0 else ""

    def _stage_work(self, path: Path, branch: str, head: str) -> None:
        """Stages everything that differs from `head`, however the agent left it: uncommitted,
        committed by itself, or on a branch of its own. The factory then makes the one commit, so its
        trailers are always right. The factory's own files in .factory/ never count as work."""
        self._git(["merge", "--quit"], path)  # an unfinished merge would block the soft reset below
        self._git(["add", "-A"], path)
        ref = f"refs/heads/{branch}"
        if self._git(["symbolic-ref", "-q", "HEAD"], path)[1].strip() != ref:
            self._git(["symbolic-ref", "HEAD", ref], path)  # moves HEAD only; files and index stay
        if head:
            self._git(["reset", "-q", "--soft", head], path)
        self._git(["reset", "-q", "--", ".factory"], path)

    def _snapshot(self, path: Path) -> str:
        """The staged files as a git tree, to compare against later."""
        code, out = self._git(["write-tree"], path)
        return out.strip() if code == 0 and out.strip() else "HEAD"

    def _is_staged_different(self, path: Path, against: str = "HEAD") -> bool:
        return self._git(["diff", "--cached", "--quiet", against], path)[0] != 0

    def _identity(self, path: Path) -> list[str]:
        """Git options that supply a name and email when the user never set them; otherwise none."""
        if all(self._git(["var", name], path)[0] == 0 for name in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT")):
            return []
        options: list[str] = []
        for key, fallback in (("user.name", FALLBACK_NAME), ("user.email", FALLBACK_EMAIL)):
            code, out = self._git(["config", key], path)
            if code != 0 or not out.strip():
                options += ["-c", f"{key}={fallback}"]
        return options

    def _commit(self, path: Path, branch: str, head: str, message: str) -> str:
        """Commits the staged work. Returns "" when it is saved, else git's or the hook's output."""
        command = [*self._identity(path), "commit", "-q", "-m", message]
        before = self._snapshot(path)
        code, out = self._git(command, path)
        if code != 0:
            self._stage_work(path, branch, head)
            if self._is_staged_different(path, before):  # the hook fixed files itself: commit those, for 0 tokens
                code, out = self._git(command, path)
        return "" if code == 0 else out.strip() or f"git commit failed (exit {code})"

    def _record(self, entry: dict[str, Any]) -> None:
        path = self.root / ".factory" / "runs.jsonl"
        path.parent.mkdir(exist_ok=True)
        with self._log_lock, path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")

    def open_agent_prs(self) -> int | None:
        if not (self.has_remote and shutil.which("gh")):
            return None
        code, out = self.runner(["gh", "pr", "list", "--label", "agent", "--state", "open", "--json", "number"],
                                self.root, 60)
        try:
            return len(json.loads(out)) if code == 0 else None
        except json.JSONDecodeError:
            return None

    # ------------------------------------------------------------------ one lane, one step
    def step(self, lane_name: str, slot: int = 1) -> str:
        """One scheduling step for one session of a lane. Returns what happened (used by tests and
        --once)."""
        lane = self.lanes[lane_name]
        if self.is_resting(lane_name):
            return "cooling"
        cap = self.config.get("max_open_agent_prs")
        open_prs = self.open_agent_prs() if cap else None
        tickets = self.queue.tickets()
        if cap and open_prs is not None:
            unsent = sum(t.status == "review" and bool(t.ready_commit) and not t.published for t in tickets)
            if open_prs + unsent >= cap:  # people have enough to look at
                return "pr-cap"
        ready = ready_tickets(tickets, lane_name, lane)
        ticket = None
        for candidate in ready:
            if candidate.key in self.reserved:  # another session here has it
                continue
            if not self._is_routed_here(candidate, lane_name, tickets):
                continue
            if self._reserve(candidate, lane_name, slot):
                ticket = candidate
                break
            with self._routing_lock:
                if not self._has_free_session(lane_name):
                    return "account-full"
        if ticket is None:
            return "routed-away" if ready else "idle"
        try:
            return self._claim_and_process(ticket, lane_name, lane, slot)
        finally:
            self._unreserve(ticket, lane_name, slot)
            self._wake_all()  # a free session, and maybe newly ready tickets (a built impl unblocks its tests)

    def _claim_and_process(self, ticket: Ticket, lane_name: str, lane: dict[str, Any], slot: int) -> str:
        label = self.label(lane_name, slot)
        claimed = self.queue.claim(ticket, self.worker, lane_name)
        if claimed is None:
            return "claim-lost"
        if self.claim_jitter:
            time.sleep(self.claim_jitter + random.random())
        fresh = {t.key: t for t in self.queue.tickets()}
        mine = fresh.get(ticket.key)
        if mine is None or mine.claimed_by != self.worker or mine.claimed_lane != lane_name:
            self.log(label, f"{ticket.key} claimed by someone else first; leaving it")
            return "claim-lost"
        winner = lost_claim_race(mine, list(fresh.values()))
        if winner:
            self.queue.release(mine, "todo", note=f"Overlaps {winner.key}, claimed first; will retry later.")
            self.log(label, f"{ticket.key} overlaps {winner.key} (claimed first); released")
            return "claim-lost"
        self.log(label, f"claimed {ticket.key}: {ticket.summary}")
        with self._routing_lock:
            self.routes.pop(ticket.key, None)
        self._wake_all()  # tickets routed here earlier must be routed again among the free lanes
        return self.process(mine, lane_name, lane, list(fresh.values()), slot)

    def _wake_lane(self, lane_name: str) -> None:
        for event in self.wake.get(lane_name, []):
            event.set()

    def _wake_all(self) -> None:
        for name in self.wake:
            self._wake_lane(name)

    # ------------------------------------------------------------------ learned routing
    def _run_history(self) -> list[dict[str, Any]]:
        path = self.root / ".factory" / "runs.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def _is_routed_here(self, ticket: Ticket, lane_name: str, tickets: list[Ticket]) -> bool:
        """With learned routing, a ticket several free lanes could take goes to the one with the lowest
        sampled cost per success (tools/factory/routing.py). Lanes with no free session and resting
        accounts are left out, so a ticket never waits for a lane that is not free. The choice is kept until the ticket is claimed
        or the chosen lane stops being free."""
        if not self.is_learned_routing or ticket.lane:
            return True
        by_key = {t.key: t for t in tickets}
        with self._routing_lock:
            candidates = sorted(
                name for name, lane in self.lanes.items()
                if name in self.running_lanes
                and (name == lane_name or self._has_free_session(name))
                and not self.is_resting(name)
                and lane_may_take(ticket, name, lane)
                and not blockers(ticket, by_key, name))
            if len(candidates) <= 1:
                return True
            chosen = self.routes.get(ticket.key)
            if chosen not in candidates:
                records = lane_records(self._run_history(), ticket.kind, ticket.difficulty)
                chosen = choose_lane(candidates, records, self.rng).lane
                self.routes[ticket.key] = chosen
                self._wake_lane(chosen)
                self.log(chosen, f"routed {ticket.key} ({ticket.kind}, {ticket.difficulty}) here: "
                                 f"{describe(candidates, records)}")
            return chosen == lane_name

    # ------------------------------------------------------------------ the work
    def process(self, ticket: Ticket, lane_name: str, lane: dict[str, Any], tickets: list[Ticket],
                slot: int = 1) -> str:
        label = self.label(lane_name, slot)
        by_key = {t.key: t for t in tickets}
        covered = by_key.get(ticket.covers) if ticket.covers else None
        base_branch = covered.branch if covered else self.main
        # A ticket left unfinished by a lane that hit its limit starts from that lane's work. The gates
        # still compare against base_branch, so the unfinished commit is checked like any other.
        branch = branch_name(ticket, lane_name)
        wt_root = (self.root / self.config.get("worktrees_dir", "../worktrees")).resolve()
        path = wt_root / f"{ticket.key}-{lane_name}"
        started = time.monotonic()

        if self.has_remote:
            self._git(["fetch", self.remote], self.root)
        # the tested feature's branch may exist only on this computer
        base_ref = (self._agent_ref(base_branch) if covered else "") or self._ref(base_branch)
        resume_ref = self._agent_ref(ticket.resume_branch)
        resumed_from = resume_lane(ticket.resume_branch) if resume_ref else ""
        if path.exists():
            self._git(["worktree", "remove", "--force", str(path)], self.root)
        wt_root.mkdir(parents=True, exist_ok=True)
        code, out = self._git(["worktree", "add", "-B", branch, str(path), resume_ref or base_ref],
                              self.root)
        if code != 0:
            self.queue.release(ticket, "todo", note=f"Could not create worktree: {out[-300:]}")
            self.log(label, f"{ticket.key} worktree failed: {out.strip()[-200:]}")
            return "error"

        # Everything after `head` becomes one commit, remade on each attempt. A retry can so undo a
        # forbidden edit: the protect gate reads every commit, and an old one would fail it for good.
        head = self._head(path)
        is_retry = is_ready_to_check = False
        if resumed_from:
            head, is_retry, is_ready_to_check = self._continue_work(ticket, path, branch, head, base_ref)
            if is_retry and not self._is_staged_different(path):
                resumed_from, is_retry, is_ready_to_check = "", False, False  # that attempt left nothing
            else:
                self.log(label, f"{ticket.key} continues the unfinished work of {resumed_from}")
        outcome, problem, last_failure, attempts = "needs_human", "", "", 0
        resume_branch = ticket.resume_branch  # kept if this lane also stops before changing anything
        usage: Usage | None = None  # summed over attempts; an attempt without usage makes cost unknown
        gate_failures = 0
        max_attempts = int(self.config.get("max_attempts", 2))
        gate_cmd = [sys.executable if part in ("python", "{python}") else part.replace("{base}", base_ref)
                    for part in self.config.get("gate_command", [])]
        lane_cmd = [part.replace("{prompt}", LANE_INSTRUCTION) for part in lane["command"]]
        fix_cmds = [[sys.executable if part == "{python}" else part for part in shlex.split(check["fix"])]
                    for check in stack_profile(self.config)["checks"] if check.get("fix")]
        timeout = int(lane.get("timeout_minutes", 30)) * 60
        no_push = no_push_environment(self._git_remotes())

        if is_ready_to_check:  # a person may have fixed the cause, so check again before paying an agent
            problem, last_failure = self._check_work(ticket, lane_name, label, branch, path, head, 0,
                                                     fix_cmds, gate_cmd)
            if not problem:
                outcome = "passed"
        needs_agent = outcome != "passed" and problem != COMMIT_FAILED

        for attempts in range(1, max_attempts + 1) if needs_agent else ():
            if self.is_resting(lane_name):  # another session on this account hit the limit
                outcome = "quota"
                self.log(label, f"{ticket.key}: stopping, {self.account_of[lane_name]} is resting")
                break
            self._stage_work(path, branch, head)
            before = self._snapshot(path)
            task = path / ".factory" / "task.md"
            task.parent.mkdir(exist_ok=True)
            task.write_text(build_prompt(ticket, covered, last_failure, self.tests_dir, resumed_from, is_retry),
                            encoding="utf-8")
            self._enter_phase(label, ticket, "coding", attempts)
            if lane.get("isolation") == "docker":
                container = container_name(lane_name, ticket.key)
                self.runner(["docker", "rm", "-f", container], path, 60)  # leftover from a crash
                code, out = self.runner(docker_command(lane_cmd, path, lane, container), path, timeout)
                if code == 124:  # the docker client timed out; the container itself keeps running
                    self.runner(["docker", "rm", "-f", container], path, 60)
            else:
                code, out = self.runner(lane_cmd, path, timeout, env=no_push)
            attempt_usage = lane_usage(out, lane)
            usage = attempt_usage if usage is None else usage + attempt_usage
            if matches_limit(limit_text(out, lane.get("usage_format")), lane.get("limit_patterns") or []):
                minutes = float(lane.get("cooldown_minutes", 60))
                self._rest_account(lane_name, minutes)
                outcome = "quota"
                account = self.account_of[lane_name]
                rests = "cooling down" if account == lane_name else f"every session on {account} rests"
                self.log(label, f"hit its usage limit; {rests} {minutes:g} min")
                self._wake_all()  # sessions waiting on this account learn it is resting
                break
            self._stage_work(path, branch, head)
            if not self._is_staged_different(path, before):  # asked before the fix commands, which may edit files
                if problem not in CHECK_FAILURES:  # else what the check said is more useful
                    problem = NOTHING_CHANGED
                    last_failure = f"The lane made no file changes (exit {code}). Output tail:\n{out[-800:]}"
                self.log(label, f"{ticket.key} attempt {attempts}: no changes")
                continue
            problem, last_failure = self._check_work(ticket, lane_name, label, branch, path, head, attempts,
                                                     fix_cmds, gate_cmd)
            if not problem:
                outcome = "passed"
                break
            gate_failures += problem in CHECK_FAILURES
            if problem == COMMIT_FAILED:  # a retry would spend tokens on something no agent can fix
                break

        saved = NOTHING
        if outcome != "passed":
            saved = self._save_unfinished(ticket, lane_name, branch, path, head, problem,
                                          is_limit=outcome == "quota")
            if saved in (SAVED, SAVED_WITHOUT_HOOKS):
                self.log(label, f"{ticket.key}: saved its unfinished work on {branch}")
                resume_branch = branch
            elif saved == NOT_SAVED:
                self.log(label, f"{ticket.key}: git could not save the work; it is still in {path}")
        save_note = {SAVED: "" if outcome == "quota" else f" The work is saved on {branch}; a retry continues it.",
                     SAVED_WITHOUT_HOOKS: f" The work is saved on {branch}, without passing the commit hook.",
                     NOT_SAVED: f" Git could not save the work; copy it from {path} before a retry."}.get(saved, "")
        result = self._hand_off(ticket, lane_name, branch, outcome, last_failure, covered, tickets, resume_branch,
                                label, problem, save_note)
        if saved != NOT_SAVED:  # never delete the only copy
            self._git(["worktree", "remove", "--force", str(path)], self.root)
        self._record({"at": now_iso(), "worker": self.worker, "lane": lane_name, "session": slot,
                      "ticket": ticket.key,
                      "kind": ticket.kind, "difficulty": ticket.difficulty, "attempts": attempts,
                      "outcome": result, "seconds": round(time.monotonic() - started),
                      "gate_failures": gate_failures, "resumed_from": resumed_from or None,
                      **(usage or Usage()).as_record()})
        return result

    def _commit_message(self, ticket: Ticket, lane_name: str, subject: str) -> str:
        """Trailers name the lane and the kind, so the protect gate checks each commit by its own kind."""
        return (f"{ticket.key}: {subject}\n\nAgent-Lane: {lane_name}\n"
                f"Agent-Kind: {ticket.kind}\nAgent-Worker: {self.worker}")

    def _continue_work(self, ticket: Ticket, path: Path, branch: str, head: str,
                       base_ref: str) -> tuple[str, bool, bool]:
        """Prepares saved work to be continued. Returns the commit it now sits on, whether it is an
        attempt a person put back, and whether an agent had finished it (so it can just be checked).

        Work handed over at a usage limit keeps its commits. An attempt that was put back is staged as
        one change on the newest base, because the person may have fixed the cause there. If it does not
        merge cleanly it stays on its old base."""
        message = self._git(["log", "-1", "--format=%B"], path)[1]
        subject = message.strip().partition("\n")[0]
        is_unfinished = subject.startswith(f"{ticket.key}: unfinished, ")
        if is_unfinished and subject.endswith(LIMIT_HIT):
            if HOOKS_SKIPPED in message:  # so the hook checks that work after all
                head = self._git(["rev-parse", "HEAD^"], path)[1].strip()
            return head, False, False
        old_base = self._git(["merge-base", "HEAD", base_ref], path)[1].strip()
        new_base = self._git(["rev-parse", base_ref], path)[1].strip()
        if old_base != new_base:
            code, out = self._git(["merge-tree", "--write-tree", new_base, "HEAD"], path)
            if code == 0 and self._git(["read-tree", "-u", "--reset", out.strip()], path)[0] == 0:
                old_base = new_base
        self._stage_work(path, branch, old_base)
        return old_base, True, not is_unfinished

    def _check_work(self, ticket: Ticket, lane_name: str, label: str, branch: str, path: Path, head: str,
                    attempt: int, fix_cmds: list[list[str]], gate_cmd: list[str]) -> tuple[str, str]:
        """Formats, commits and runs the gates. Returns what went wrong and the output that says why, or
        two empty strings when everything passed. Costs no tokens."""
        for fix in fix_cmds:  # formatting is fixed here for 0 tokens instead of by a paid retry
            self.runner(fix, path, 300)
        self._stage_work(path, branch, head)
        if not self._is_staged_different(path):
            self.log(label, f"{ticket.key} attempt {attempt}: no changes")
            return NOTHING_CHANGED, "The lane's edits cancel out: the files are the same as before the ticket."
        refusal = self._commit(path, branch, head, self._commit_message(ticket, lane_name, ticket.summary))
        if refusal:
            self.log(label, f"{ticket.key} attempt {attempt}: gates failed: git commit was refused")
            return (COMMIT_FAILED if COMMIT_BLOCKED in refusal else HOOK_REFUSED,
                    f"git commit was refused:\n{refusal[-2000:]}")
        self._enter_phase(label, ticket, "gates", attempt)
        code, out = self.runner(gate_cmd, path, 900)
        if code == 0:
            self.log(label, f"{ticket.key} attempt {attempt}: gates passed")
            return "", ""
        why = gate_failure_summary(out)
        self.log(label, f"{ticket.key} attempt {attempt}: gates failed" + (f": {why}" if why else ""))
        return GATES_FAILED, out[-2000:]

    def _agent_ref(self, branch: str) -> str:
        """Where to find an agent's `branch`: the local copy if it is at least as new as the remote one
        (work is not pushed before it is approved), else the remote one. "" if it is not here."""
        if not branch:
            return ""
        refs = [branch] + ([self._ref(branch)] if self.has_remote else [])
        found = [ref for ref in refs if self._git(["rev-parse", "--verify", "--quiet", ref], self.root)[0] == 0]
        if len(found) == 2 and self._git(["merge-base", "--is-ancestor", found[1], found[0]], self.root)[0] != 0:
            return found[1]
        return found[0] if found else ""

    def _save_unfinished(self, ticket: Ticket, lane_name: str, branch: str, path: Path, head: str,
                         problem: str, is_limit: bool) -> str:
        """Commits work that is not ready, so it is never lost with the worktree. After a usage limit a
        team that shares early also pushes it, so a lane on another computer can continue it. Work the commit hook refuses stays local: the
        hook may be there to keep secrets in."""
        self._stage_work(path, branch, head)
        if not self._is_staged_different(path):
            return NOTHING
        if is_limit:
            subject = f"unfinished, {lane_name} {LIMIT_HIT}"
        else:  # _continue_work reads this back: only finished work is checked again without an agent
            subject = ticket.summary if problem in CHECK_FAILURES else "unfinished, needs a person"
        message = self._commit_message(ticket, lane_name, subject)
        if not self._commit(path, branch, head, message):
            if is_limit and self.is_sharing_early:
                self._git(["push", "-q", "-u", "--force-with-lease", self.remote, branch], self.root)
            return SAVED
        code, _ = self._git([*self._identity(path), "commit", "-q", "--no-verify", "--no-gpg-sign",
                             "-m", f"{message}\n{HOOKS_SKIPPED}"], path)
        return SAVED_WITHOUT_HOOKS if code == 0 else NOT_SAVED

    def _hand_off(self, ticket: Ticket, lane_name: str, branch: str, outcome: str, failure: str,
                  covered: Ticket | None, tickets: list[Ticket], resume_branch: str = "",
                  label: str = "", problem: str = GATES_FAILED, save_note: str = "") -> str:
        label = label or lane_name
        if outcome == "quota":
            note = f"{lane_name} hit its usage limit; back in the queue."
            if resume_branch:
                note += f" Its unfinished work is on {resume_branch}; the next lane continues it."
            note += save_note
            self.queue.release(ticket, "todo", note=note, resume_branch=resume_branch)
            return "quota"
        if outcome != "passed":
            note = f"{problem} on {lane_name}.{save_note} Last output:\n{failure[-1500:]}"
            self.queue.release(ticket, "needs_human", note=note, branch=branch, resume_branch="")
            self.log(label, f"{ticket.key} -> needs_human")
            return "needs_human"
        if ticket.kind == "impl" and covering_ticket(ticket, tickets):
            if self.is_sharing_early:
                self._git(["push", "-q", "-u", "--force-with-lease", self.remote, branch], self.root)
            self.queue.release(ticket, "built", branch=branch, built_lane=lane_name, resume_branch="")
            self.log(label, f"{ticket.key} built; waiting for its tests ticket")
            return "built"
        code, out = self._git(["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], self.root)
        ticket.branch, ticket.ready_commit = branch, out.strip() if code == 0 else ""
        published = ""
        pr_note = "Ready. Nothing has left this computer" + ("; approve it to send it." if self.has_remote else ".")
        if self.is_sharing_early:
            try:
                published = self.publish(ticket, covered)
                pr_note = published
            except RuntimeError as exc:
                pr_note = f"Ready, but not sent: {exc}"
        self.queue.release(ticket, "review", note=pr_note, branch=branch, resume_branch="",
                           **({"ready_commit": ticket.ready_commit} if ticket.ready_commit else {}),
                           **({"published": published} if published else {}))
        if covered:
            self.queue.release(covered, "review", note=f"Reviewed together with {ticket.key}: {pr_note}")
        self.log(label, f"{ticket.key} -> review ({pr_note})")
        return "review"

    def publish(self, ticket: Ticket, covered: Ticket | None) -> str:
        """Sends an approved ticket out: pushes exactly the commit that passed its checks, then opens a
        pull request. Returns its address, or the branch name when only the push was possible."""
        branch, commit = ticket.branch, ticket.ready_commit
        if not self.has_remote:
            raise RuntimeError("this project is not set to send work to GitHub.")
        tip = self._git(["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], self.root)[1].strip()
        if not commit or tip != commit:
            raise RuntimeError(f"{branch} changed after its checks, so it is not the work that passed.")
        code, out = self._git(["push", "-q", "--force-with-lease", self.remote, f"{commit}:refs/heads/{branch}"],
                              self.root)
        if code != 0:
            raise RuntimeError(f"git push failed: {out.strip()[-300:]}")
        return self._open_pr(ticket, branch, covered) or branch

    def _open_pr(self, ticket: Ticket, branch: str, covered: Ticket | None) -> str:
        """The new pull request's address, or "" when it could not be opened."""
        if not shutil.which("gh"):
            return ""
        title = f"{covered.key} + {ticket.key}: {covered.summary}" if covered else f"{ticket.key}: {ticket.summary}"
        body = "Opened by the factory dispatcher.\n\nAcceptance:\n" + "\n".join(
            f"- {a}" for a in (covered.acceptance if covered else []) + ticket.acceptance)
        self.runner(["gh", "label", "create", "agent", "--force", "--color", "5319e7"], self.root, 60)
        code, out = self.runner(["gh", "pr", "create", "--head", branch, "--base", self.main, "--title", title,
                                 "--body", body, "--label", "agent"], self.root, 120)
        address = out.strip().splitlines()[-1].strip() if code == 0 and out.strip() else ""
        return address if address.startswith("https://") else ""

    # ------------------------------------------------------------------ loops
    def lane_loop(self, lane_name: str, once: bool, slot: int = 1) -> None:
        poll = int(self.config.get("poll_seconds", 60))
        wake = self.wake[lane_name][slot - 1]
        while not self.stop.is_set():
            wake.clear()
            try:
                result = self.step(lane_name, slot)
            except Exception as exc:  # one broken step must not kill the lane
                self.log(self.label(lane_name, slot), f"error: {exc}")
                result = "error"
            if once and result in ("idle", "pr-cap", "cooling", "error", "account-full"):
                # leaving: once the lane's last session leaves, tickets routed to it must be routed
                # again among the lanes still running
                with self._routing_lock:
                    self.running_sessions[lane_name] = self.running_sessions.get(lane_name, 1) - 1
                    if self.running_sessions[lane_name] <= 0:
                        self.running_lanes.discard(lane_name)
                self._wake_all()
                return
            if result in ("idle", "pr-cap", "cooling", "error", "routed-away", "account-full"):
                # a ticket routed here, or a lane leaving, ends the wait early
                wake.wait(poll)

    def run(self, once: bool = False, only: list[str] | None = None) -> None:
        names = [n for n in self.lanes if not only or n in only]
        self.running_lanes = set(names)
        if not names:
            raise SystemExit("No lanes enabled. Enable lanes in lanes.local.yaml (python tools/doctor.py).")
        self.running_sessions = {name: self.sessions[name] for name in names}
        threads = [threading.Thread(target=self.lane_loop, args=(name, once, slot),
                                    name=self.label(name, slot), daemon=True)
                   for name in names for slot in range(1, self.sessions[name] + 1)]
        for t in threads:
            t.start()
        try:
            while any(t.is_alive() for t in threads):
                time.sleep(0.5)
        except KeyboardInterrupt:
            self.stop.set()
            self._wake_all()
            self._log("Stopping after current work finishes (Ctrl+C again to force).")
            for t in threads:
                t.join()
