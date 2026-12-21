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
import re
import shutil
import signal
import subprocess
import threading
import time
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any, Callable, Iterator

from .checks import fix_commands, run_all, test_command
from .config import enabled_lanes, project_contract
from .model import (
    ACTIVE,
    Ticket,
    branch_name,
    build_prompt,
    covering_ticket,
    eligible_lanes,
    gate_failure_summary,
    blockers,
    lane_may_take,
    lost_claim_race,
    matches_limit,
    protect_violations,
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
CUT_OFF = "was cut off"  # stopped by a person, signed out, or Handoff was closed
# The agent did not fail at the ticket: its work is kept and the ticket goes back in the queue.
QUOTA, STOPPED, UNAVAILABLE = "quota", "stopped", "unavailable"
CUT_SHORT = (QUOTA, STOPPED, UNAVAILABLE)
NOT_FOUND = "command not found: "
CHECK_SUFFIX = "-check"  # beside an agent's folder: the clean copy its work is checked in
SETUP_TIMEOUT_SECONDS = 1800  # a project's first install, such as `npm ci`, can take minutes
KILL_WAIT_SECONDS = 3.0
HALT_CHECK_SECONDS = 0.3
SIGNED_OUT_PATTERN = re.compile(
    r"not logged in|please sign in|sign in to|log ?in required|authentication required|"
    r"invalid authentication|please run /login|401 unauthorized|\"loggedIn\": false",
    re.IGNORECASE,
)
# what _save_unfinished did with work that is not ready
NOTHING, SAVED, SAVED_WITHOUT_HOOKS, NOT_SAVED = "nothing", "saved", "saved without hooks", "not saved"
LANE_INSTRUCTION = "Do the task described in .factory/task.md (read that file first), following AGENTS.md."


LOCAL_APPROVAL_PREFIX = "Added to"  # what a ticket approved on this computer says it was
_running: dict[subprocess.Popen, Path] = {}  # agents and checks at work now, and their folders
_running_lock = threading.Lock()


def end_process_tree(process: subprocess.Popen) -> None:
    """Ends a program and everything it started (a dev server, a test run), not only the program."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
        return
    for signal_number in (signal.SIGTERM, signal.SIGKILL):
        with suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal_number)
        with suppress(subprocess.TimeoutExpired):
            process.wait(KILL_WAIT_SECONDS)


def stop_commands(folders: set[Path] | None = None) -> None:
    """Ends the agents and checks working in these folders (None: all of them)."""
    with _running_lock:
        chosen = [process for process, cwd in _running.items() if folders is None or cwd in folders]
    for process in chosen:
        end_process_tree(process)


def run_cmd(cmd: list[str], cwd: Path, timeout: int = 1800, env: dict[str, str] | None = None) -> tuple[int, str]:
    """`env` adds to this process's environment."""
    exe = shutil.which(cmd[0]) or cmd[0]  # finds .cmd/.exe shims on Windows
    # git and gh stay in our own process group, so they can still ask for a key's password
    has_own_group = cmd[0] not in ("git", "gh")
    try:
        process = subprocess.Popen([exe] + cmd[1:], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True, stdin=subprocess.DEVNULL,  # codex exec waits on an open stdin
                                   encoding="utf-8", errors="replace", env={**os.environ, **(env or {})},
                                   start_new_session=has_own_group)
    except FileNotFoundError:
        return 127, f"{NOT_FOUND}{cmd[0]}"
    if has_own_group:
        with _running_lock:
            _running[process] = Path(cwd)
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except BaseException as exc:
        if has_own_group:
            end_process_tree(process)
        else:
            process.kill()
        with suppress(subprocess.TimeoutExpired, ValueError):
            process.communicate(timeout=KILL_WAIT_SECONDS)
        if isinstance(exc, subprocess.TimeoutExpired):
            return 124, f"timed out after {timeout}s"
        raise
    finally:
        with _running_lock:
            _running.pop(process, None)
    if has_own_group:  # what it left running could still change files after we look at them
        end_process_tree(process)
    return process.returncode, (stdout or "") + (stderr or "")


def why_unavailable(code: int, output: str, usage_format: str | None) -> str:
    """Why an agent that did nothing could not work at all, or "". Only looks where the tool itself
    speaks, so an agent writing about sign-in pages is not taken for a signed-out one."""
    if code == 127 and output.startswith(NOT_FOUND):
        return "is not installed"
    if code != 0 and SIGNED_OUT_PATTERN.search(limit_text(output, usage_format)):
        return "is not signed in"
    return ""


def read_runs(root: Path) -> list[dict[str, Any]]:
    """The run log. A line cut short by a crash is skipped instead of breaking everything that reads it."""
    path = root / ".factory" / "runs.jsonl"
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        with suppress(json.JSONDecodeError):
            row = json.loads(line)
            if isinstance(row, dict) and {"lane", "kind", "difficulty", "outcome"} <= row.keys():
                rows.append(row)
    return rows


def find_main_branch(root: Path, wanted: str, remote: str,
                     runner: Callable[..., tuple[int, str]] = run_cmd) -> str:
    """The project's main branch: the one in the settings if it exists, else what the remote calls its
    default, else `master`, else the branch that is open now."""
    def git(*args: str) -> str:
        code, out = runner(["git", *args], root, 60)
        return out.strip() if code == 0 else ""

    def exists(branch: str) -> bool:
        return any(git("rev-parse", "--verify", "--quiet", ref)
                   for ref in (f"refs/heads/{branch}", f"refs/remotes/{remote}/{branch}"))

    if exists(wanted):
        return wanted
    remote_default = git("symbolic-ref", "--short", f"refs/remotes/{remote}/HEAD").removeprefix(f"{remote}/")
    for candidate in (remote_default, "master", git("symbolic-ref", "--short", "HEAD")):
        if candidate and exists(candidate):
            return candidate
    return wanted


@contextmanager
def only_dispatcher_here(root: Path) -> Iterator[bool]:
    """Yields whether no other Handoff process works on this project. The system drops the lock when a
    process dies, so a crash never leaves it behind."""
    path = root / ".factory" / "running.lock"
    path.parent.mkdir(exist_ok=True)
    with path.open("a+") as file:
        is_alone = True
        try:
            if os.name == "nt":
                import msvcrt
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            is_alone = False
            if os.name != "nt":
                import fcntl
                with suppress(OSError):
                    fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
        yield is_alone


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
        self.contract = project_contract(config)  # fails here, before any ticket, if it is wrong
        self.checked_commits: dict[str, str] = {}  # branch -> the exact commit whose checks passed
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
        self.halted = threading.Event()  # "Stop now": end the agents instead of letting them finish
        self.active_paths: set[Path] = set()  # worktrees being worked in
        self.unavailable: dict[str, str] = {}  # lane -> why it cannot work (not installed, signed out)
        self.staffed = set(self.lanes)  # narrowed by run(only=...); unlike running_lanes it stays put
        # Other people's AIs are not known here, so with a shared queue `takes` and "another AI writes the
        # tests" stay strict: the right AI may be on someone else's computer.
        self.is_alone_on_queue = config.get("queue") != "jira" and config.get("push_before_approval") is not True
        self.is_review_pile_full = False  # the max_open_agent_prs brake is on
        default_jitter = 2.0 if config.get("queue") == "jira" else 0.0
        self.claim_jitter = default_jitter if claim_jitter is None else claim_jitter
        self.remote = config.get("remote", "origin")
        self.main = find_main_branch(self.root, config.get("main_branch", "main"), self.remote, self.runner)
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

    def working_lanes(self) -> dict[str, dict[str, Any]]:
        """The lanes that can do tickets, now or after a rest."""
        return {name: lane for name, lane in self.lanes.items()
                if name in self.staffed and name not in self.unavailable}

    def _lanes_for(self, ticket: Ticket, by_key: dict[str, Ticket]) -> list[str]:
        lanes = self.working_lanes()
        if self.is_alone_on_queue:
            return eligible_lanes(ticket, by_key, lanes)
        return [name for name, lane in lanes.items()
                if lane_may_take(ticket, name, lane) and not blockers(ticket, by_key, name)]

    def halt(self) -> None:
        """Stops now: ends the running agents. Their work is saved and their tickets go back."""
        self.halted.set()
        self.stop.set()
        self._wake_all()

        def end_agents() -> None:  # repeated, because one may be starting at this moment
            while self.active_paths:
                stop_commands(set(self.active_paths))
                time.sleep(HALT_CHECK_SECONDS)

        threading.Thread(target=end_agents, daemon=True, name="halt").start()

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

    def _base_ref(self, covered: Ticket | None) -> str:
        """What a ticket starts from and is compared with: main, or the branch of the feature it tests."""
        branch = covered.branch if covered else self.main
        found = self._agent_ref(branch) if covered else ""
        if found:  # the tested feature's branch may exist only on this computer
            return found
        ref = self._ref(branch)
        if ref != branch and self._git(["rev-parse", "--verify", "--quiet", ref], self.root)[0] != 0:
            return branch  # a main branch that was never pushed
        return ref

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
        if lane_name in self.unavailable:
            return UNAVAILABLE
        cap = self.config.get("max_open_agent_prs")
        open_prs = self.open_agent_prs() if cap else None
        tickets = self.queue.tickets()
        if cap and open_prs is not None:
            unsent = sum(t.status == "review" and bool(t.ready_commit) and not t.published for t in tickets)
            self.is_review_pile_full = open_prs + unsent >= cap
            if self.is_review_pile_full:  # people have enough to look at
                return "pr-cap"
        ready = ready_tickets(tickets, lane_name, lane, self.working_lanes() if self.is_alone_on_queue else None)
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
        return read_runs(self.root)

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
                name for name in self._lanes_for(ticket, by_key)
                if name in self.running_lanes
                and (name == lane_name or self._has_free_session(name))
                and not self.is_resting(name)
                and not blockers(ticket, by_key, name, can_test_own_work=True))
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
    def worktree_path(self, ticket: Ticket, lane_name: str) -> Path:
        root = (self.root / self.config.get("worktrees_dir", "../worktrees")).resolve()
        return root / f"{ticket.key}-{lane_name}"

    def process(self, ticket: Ticket, lane_name: str, lane: dict[str, Any], tickets: list[Ticket],
                slot: int = 1) -> str:
        path = self.worktree_path(ticket, lane_name)
        self.active_paths.add(path)
        try:
            return self._process(ticket, lane_name, lane, tickets, slot, path)
        finally:
            self.active_paths.discard(path)

    def _process(self, ticket: Ticket, lane_name: str, lane: dict[str, Any], tickets: list[Ticket],
                 slot: int, path: Path) -> str:
        label = self.label(lane_name, slot)
        by_key = {t.key: t for t in tickets}
        covered = by_key.get(ticket.covers) if ticket.covers else None
        # A ticket left unfinished by a lane that hit its limit starts from that lane's work. The gates
        # still compare against the base, so the unfinished commit is checked like any other.
        branch = branch_name(ticket, lane_name)
        started = time.monotonic()

        if self.has_remote:
            self._git(["fetch", self.remote], self.root)
        # the tested feature's branch may exist only on this computer
        base_ref = self._base_ref(covered)
        resume_ref = self._agent_ref(ticket.resume_branch)
        resumed_from = resume_lane(ticket.resume_branch) if resume_ref else ""
        if path.exists():
            self._git(["worktree", "remove", "--force", str(path)], self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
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
        is_cut_off = bool(resumed_from) and self._git(["log", "-1", "--format=%s"], path)[1].strip().endswith(CUT_OFF)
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
        lane_cmd = [part.replace("{prompt}", LANE_INSTRUCTION) for part in lane["command"]]
        fix_cmds = fix_commands(self.contract)
        timeout = int(lane.get("timeout_minutes", 30)) * 60
        no_push = no_push_environment(self._git_remotes())

        if is_ready_to_check:  # a person may have fixed the cause, so check again before paying an agent
            problem, last_failure = self._check_work(ticket, lane_name, label, branch, path, head, 0,
                                                     fix_cmds, base_ref)
            if not problem:
                outcome = "passed"
        needs_agent = outcome != "passed" and problem != COMMIT_FAILED

        for attempts in range(1, max_attempts + 1) if needs_agent else ():
            if self.halted.is_set():
                outcome = STOPPED
                break
            if self.is_resting(lane_name):  # another session on this account hit the limit
                outcome = "quota"
                self.log(label, f"{ticket.key}: stopping, {self.account_of[lane_name]} is resting")
                break
            self._stage_work(path, branch, head)
            before = self._snapshot(path)
            task = path / ".factory" / "task.md"
            task.parent.mkdir(exist_ok=True)
            task.write_text(build_prompt(ticket, covered, last_failure, self.contract["tests"], resumed_from,
                                         is_retry, is_cut_off, test_command(self.contract)),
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
            if self.halted.is_set():
                outcome = STOPPED
                break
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
                reason = why_unavailable(code, out, lane.get("usage_format"))
                if reason:  # the AI never started: not the ticket's fault, and every ticket would fail
                    outcome = UNAVAILABLE
                    self.unavailable[lane_name] = reason
                    self.log(label, f"{reason}; it gets no more tickets until that is fixed in Set up")
                    self._wake_all()
                    break
                if problem not in CHECK_FAILURES:  # else what the check said is more useful
                    problem = NOTHING_CHANGED
                    last_failure = f"The lane made no file changes (exit {code}). Output tail:\n{out[-800:]}"
                self.log(label, f"{ticket.key} attempt {attempts}: no changes")
                continue
            problem, last_failure = self._check_work(ticket, lane_name, label, branch, path, head, attempts,
                                                     fix_cmds, base_ref)
            if not problem:
                outcome = "passed"
                break
            if self.halted.is_set():  # the check was ended, so its result means nothing
                outcome = STOPPED
                break
            gate_failures += problem in CHECK_FAILURES
            if problem == COMMIT_FAILED:  # a retry would spend tokens on something no agent can fix
                break

        saved = NOTHING
        if outcome != "passed":
            saved = self._save_unfinished(ticket, lane_name, branch, path, head, problem,
                                          outcome)
            if saved in (SAVED, SAVED_WITHOUT_HOOKS):
                self.log(label, f"{ticket.key}: saved its unfinished work on {branch}")
                resume_branch = branch
            elif saved == NOT_SAVED:
                self.log(label, f"{ticket.key}: git could not save the work; it is still in {path}")
        save_note = {SAVED: "" if outcome in CUT_SHORT else f" The work is saved on {branch}; a retry continues it.",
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
        if is_unfinished and subject.endswith((LIMIT_HIT, CUT_OFF)):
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
                    attempt: int, fix_cmds: list[list[str]], base_ref: str) -> tuple[str, str]:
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
        # The checks read settings from the agent's copy, so first make sure the agent left them, and the
        # tests it may not touch, alone. Reject such an edit, never quietly undo it: the agent is told
        # what it did wrong, and a person reviewing sees it.
        # --no-renames lists both sides of a rename, so moving a protected file away is caught too.
        diff = ["diff", "--name-only", "--no-renames", f"{base_ref}...HEAD"]
        changed = self._git(diff, path)[1].split("\n")
        problems = protect_violations(ticket.kind, [name for name in changed if name.strip()],
                                      self.contract["tests"], self.contract["check_settings"])
        if problems:
            self.log(label, f"{ticket.key} attempt {attempt}: gates failed: it edited protected files")
            return GATES_FAILED, "[protect] FAILED: undo these edits\n" + "\n".join(problems)
        commit = self._head(path)
        code, out = self._run_checks_on(commit, path)
        if code == 0:
            self.checked_commits[branch] = commit
            self.log(label, f"{ticket.key} attempt {attempt}: gates passed")
            return "", ""
        why = gate_failure_summary(out)
        self.log(label, f"{ticket.key} attempt {attempt}: gates failed" + (f": {why}" if why else ""))
        return GATES_FAILED, out[-2000:]

    def _run_checks_on(self, commit: str, path: Path) -> tuple[int, str]:
        """Runs the contract's checks on a fresh copy of exactly `commit`, not on the agent's folder.
        Files the agent left out of the commit (ignored, skip-worktree, written later by something it
        started) then cannot change the result, and the commit that passed is the one that is approved.
        The checks are run from here, never by a script in the copy, which the agent could have
        written."""
        check = path.with_name(path.name + CHECK_SUFFIX)
        if check.exists():
            self._git(["worktree", "remove", "--force", str(check)], self.root)
        code, out = self._git(["worktree", "add", "--detach", str(check), commit], self.root)
        if code != 0:
            return code, f"Could not make a clean copy to check:\n{out[-1000:]}"
        try:
            # A fresh copy has none of what the project installs (node_modules, say): the project's own
            # setup commands put it there, as they would for a person cloning it.
            for command in self.contract["setup"]:
                code, out = self.runner(command, check, SETUP_TIMEOUT_SECONDS)
                if code != 0:
                    return 1, f"[setup] FAILED: {' '.join(command)}\n{out[-2000:]}\nGATES FAILED"
            is_passed, report = run_all(self.contract, check, self.runner)
            return (0 if is_passed else 1), report + ("\nGATES PASSED" if is_passed else "\nGATES FAILED")
        finally:
            self._git(["worktree", "remove", "--force", str(check)], self.root)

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
                         problem: str, outcome: str) -> str:
        """Commits work that is not ready, so it is never lost with the worktree. After a usage limit a
        team that shares early also pushes it, so a lane on another computer can continue it. Work the commit hook refuses stays local: the
        hook may be there to keep secrets in."""
        self._stage_work(path, branch, head)
        if not self._is_staged_different(path):
            return NOTHING
        is_limit = outcome == QUOTA
        if outcome in CUT_SHORT:
            subject = f"unfinished, {lane_name} {LIMIT_HIT if is_limit else CUT_OFF}"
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
        if outcome in CUT_SHORT:
            why = {QUOTA: f"{lane_name} {LIMIT_HIT}", STOPPED: f"You stopped {lane_name}",
                   UNAVAILABLE: f"{lane_name} {self.unavailable.get(lane_name, 'could not start')}"}[outcome]
            note = f"{why}; back in the queue."
            if resume_branch:
                note += f" Its unfinished work is on {resume_branch}; the next lane continues it."
            note += save_note
            self.queue.release(ticket, "todo", note=note, resume_branch=resume_branch)
            return outcome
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
        tip = out.strip() if code == 0 else ""
        checked = self.checked_commits.pop(branch, "")
        # only the commit the checks saw is ready; if the branch moved since, approving it is refused
        ticket.branch, ticket.ready_commit = branch, checked or tip
        published = ""
        pr_note = ("Ready. Nothing has left this computer; approve it to send it." if self.has_remote
                   else "Ready. Approve it to add it to your project.")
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
            if covered.built_lane == lane_name:  # allowed when no other AI could; the person should know
                pr_note += f" {lane_name} built this and also wrote its tests, so look at the tests too."
                self.queue.update(ticket, note=pr_note)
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

    def apply_locally(self, ticket: Ticket) -> str:
        """Adds an approved ticket to the project's main branch on this computer, for a project that
        sends nothing to GitHub. Only exactly the commit that passed its checks, and only as a
        fast-forward: nothing is merged that was not checked as it is. Returns what was done."""
        branch, commit = ticket.branch, ticket.ready_commit
        tip = self._git(["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], self.root)[1].strip()
        if not commit or tip != commit:
            raise RuntimeError(f"{branch} changed after its checks, so it is not the work that passed.")
        main_ref = f"refs/heads/{self.main}"
        code, out = self._git(["rev-parse", "--verify", "--quiet", main_ref], self.root)
        main_tip = out.strip()
        if code != 0 or not main_tip:
            raise RuntimeError(f"this project has no {self.main} branch to add it to.")
        if self._git(["merge-base", "--is-ancestor", main_tip, commit], self.root)[0] != 0:
            raise RuntimeError(f"{self.main} changed after this work began, so it can't be added as it "
                               "was checked. Put it back in the queue to redo it on the new version.")
        here = self._git(["symbolic-ref", "--quiet", "HEAD"], self.root)[1].strip()
        if here == main_ref:  # the person's folder shows main: bring the files along with it
            changed = self._git(["status", "--porcelain", "--untracked-files=no"], self.root)[1]
            if changed.strip():
                raise RuntimeError("your project folder has changes that aren't saved in Git. Save or "
                                   "undo them, then approve again.")
            code, out = self._git(["merge", "--ff-only", "-q", commit], self.root)
            if code != 0:
                raise RuntimeError(f"git couldn't add it to your folder: {out.strip()[-300:]}")
        else:  # another branch is open in the folder: move main only, and only if no one else did
            code, out = self._git(["update-ref", main_ref, commit, main_tip], self.root)
            if code != 0:
                raise RuntimeError(f"git couldn't add it to {self.main}: {out.strip()[-300:]}")
        return f"{LOCAL_APPROVAL_PREFIX} {self.main} on this computer"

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
            if once and result in ("idle", "pr-cap", "cooling", "error", "account-full", UNAVAILABLE):
                # leaving: once the lane's last session leaves, tickets routed to it must be routed
                # again among the lanes still running
                with self._routing_lock:
                    self.running_sessions[lane_name] = self.running_sessions.get(lane_name, 1) - 1
                    if self.running_sessions[lane_name] <= 0:
                        self.running_lanes.discard(lane_name)
                self._wake_all()
                return
            if result in ("idle", "pr-cap", "cooling", "error", "routed-away", "account-full", UNAVAILABLE):
                # a ticket routed here, or a lane leaving, ends the wait early
                wake.wait(poll)

    def recover_abandoned(self) -> None:
        """Tickets this computer was working on when Handoff was closed or crashed: saves what their
        agents left in the worktrees and puts them back in the queue."""
        tickets = self.queue.tickets()
        by_key = {t.key: t for t in tickets}
        for ticket in tickets:
            if ticket.status != ACTIVE or ticket.claimed_by != self.worker or not ticket.claimed_lane:
                continue
            lane_name = ticket.claimed_lane
            path, branch = self.worktree_path(ticket, lane_name), branch_name(ticket, lane_name)
            resume_branch, saved = ticket.resume_branch, NOTHING
            if (path / ".git").exists():
                git_dir = self._git(["rev-parse", "--absolute-git-dir"], path)[1].strip()
                Path(git_dir, "index.lock").unlink(missing_ok=True)  # left by a git that was killed too
                base_ref = self._base_ref(by_key.get(ticket.covers) if ticket.covers else None)
                code, out = self._git(["merge-base", "HEAD", base_ref], path)
                head = out.strip() if code == 0 else self._head(path)
                saved = self._save_unfinished(ticket, lane_name, branch, path, head, "", STOPPED)
                if saved == NOTHING and self._git(["status", "--porcelain", "--", ".", ":!.factory"],
                                                  path)[1].strip():
                    saved = NOT_SAVED
            note = f"Handoff was closed while {lane_name} worked on this."
            if saved == NOT_SAVED:
                self.queue.release(ticket, "needs_human",
                                   note=f"{note} Git could not save the work; copy it from {path} before a retry.")
                self.log("app", f"{ticket.key} -> needs_human")
                continue
            if saved != NOTHING:
                resume_branch = branch
                note += " Its unfinished work is saved and will be continued."
            self._git(["worktree", "remove", "--force", str(path)], self.root)
            self.queue.release(ticket, "todo", note=note, resume_branch=resume_branch)
            self.log("app", f"{ticket.key} put back in the queue")

    def run(self, once: bool = False, only: list[str] | None = None) -> None:
        with only_dispatcher_here(self.root) as is_alone:
            if is_alone and self.config.get("queue") != "jira":
                self.recover_abandoned()
            self._run_lanes(once, only)

    def _run_lanes(self, once: bool, only: list[str] | None) -> None:
        names = [n for n in self.lanes if not only or n in only]
        self.running_lanes = set(names)
        self.staffed = set(names)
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
