"""Runs each enabled lane in its own thread: claim a ticket, work in a git worktree,
gate, retry once with the failure, then hand off (PR, built, or needs_human)."""
from __future__ import annotations

import json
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
LANE_INSTRUCTION = "Do the task described in .factory/task.md (read that file first), following AGENTS.md."


def run_cmd(cmd: list[str], cwd: Path, timeout: int = 1800) -> tuple[int, str]:
    exe = shutil.which(cmd[0]) or cmd[0]  # finds .cmd/.exe shims on Windows
    try:
        proc = subprocess.run([exe] + cmd[1:], cwd=cwd, capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL,  # codex exec waits on an open stdin
                              encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return 127, f"command not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s"
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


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
        self.cooldown_until: dict[str, float] = {}
        self.is_learned_routing = config.get("routing") == LEARNED_ROUTING
        self.rng = rng or random.Random()
        self.running_lanes = set(self.lanes)  # narrowed by run(only=...)
        self.busy_lanes: set[str] = set()
        self.routes: dict[str, str] = {}  # ticket key -> lane it was routed to
        self._routing_lock = threading.Lock()
        self.wake = {name: threading.Event() for name in self.lanes}  # set when a ticket is routed to a lane
        self.stop = threading.Event()
        default_jitter = 2.0 if config.get("queue") == "jira" else 0.0
        self.claim_jitter = default_jitter if claim_jitter is None else claim_jitter
        self.remote = config.get("remote", "origin")
        self.main = config.get("main_branch", "main")
        self.has_remote = self._git(["remote", "get-url", self.remote], self.root)[0] == 0

    # ------------------------------------------------------------------ helpers
    def log(self, lane: str, message: str) -> None:
        with self._log_lock:
            self._log(f"[{time.strftime('%H:%M:%S')}] [{lane}] {message}")

    def _git(self, args: list[str], cwd: Path) -> tuple[int, str]:
        return self.runner(["git"] + args, cwd, 300)

    def _ref(self, branch: str) -> str:
        return f"{self.remote}/{branch}" if self.has_remote else branch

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
    def step(self, lane_name: str) -> str:
        """One scheduling step for a lane. Returns what happened (used by tests and --once)."""
        lane = self.lanes[lane_name]
        if time.monotonic() < self.cooldown_until.get(lane_name, 0):
            return "cooling"
        cap = self.config.get("max_open_agent_prs")
        open_prs = self.open_agent_prs() if cap else None
        if cap and open_prs is not None and open_prs >= cap:
            return "pr-cap"
        tickets = self.queue.tickets()
        ready = ready_tickets(tickets, lane_name, lane)
        ticket = next((t for t in ready if self._is_routed_here(t, lane_name, tickets)), None)
        if ticket is None:
            return "routed-away" if ready else "idle"
        claimed = self.queue.claim(ticket, self.worker, lane_name)
        if claimed is None:
            return "claim-lost"
        if self.claim_jitter:
            time.sleep(self.claim_jitter + random.random())
        fresh = {t.key: t for t in self.queue.tickets()}
        mine = fresh.get(ticket.key)
        if mine is None or mine.claimed_by != self.worker or mine.claimed_lane != lane_name:
            self.log(lane_name, f"{ticket.key} claimed by someone else first; leaving it")
            return "claim-lost"
        winner = lost_claim_race(mine, list(fresh.values()))
        if winner:
            self.queue.release(mine, "todo", note=f"Overlaps {winner.key}, claimed first; will retry later.")
            self.log(lane_name, f"{ticket.key} overlaps {winner.key} (claimed first); released")
            return "claim-lost"
        self.log(lane_name, f"claimed {ticket.key}: {ticket.summary}")
        with self._routing_lock:
            self.busy_lanes.add(lane_name)
            self.routes.pop(ticket.key, None)
        self._wake_all()  # tickets routed here earlier must be routed again among the free lanes
        try:
            return self.process(mine, lane_name, lane, list(fresh.values()))
        finally:
            with self._routing_lock:
                self.busy_lanes.discard(lane_name)
            self._wake_all()  # a free lane, and maybe newly ready tickets (a built impl unblocks its tests)

    def _wake_all(self) -> None:
        for event in self.wake.values():
            event.set()

    # ------------------------------------------------------------------ learned routing
    def _run_history(self) -> list[dict[str, Any]]:
        path = self.root / ".factory" / "runs.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def _is_routed_here(self, ticket: Ticket, lane_name: str, tickets: list[Ticket]) -> bool:
        """With learned routing, a ticket several free lanes could take goes to the one with the lowest
        sampled cost per success (tools/factory/routing.py). Busy and resting lanes are left out, so a
        ticket never waits for a lane that is not free. The choice is kept until the ticket is claimed
        or the chosen lane stops being free."""
        if not self.is_learned_routing or ticket.lane:
            return True
        by_key = {t.key: t for t in tickets}
        with self._routing_lock:
            candidates = sorted(
                name for name, lane in self.lanes.items()
                if name in self.running_lanes
                and (name == lane_name or name not in self.busy_lanes)
                and time.monotonic() >= self.cooldown_until.get(name, 0)
                and lane_may_take(ticket, name, lane)
                and not blockers(ticket, by_key, name))
            if len(candidates) <= 1:
                return True
            chosen = self.routes.get(ticket.key)
            if chosen not in candidates:
                records = lane_records(self._run_history(), ticket.kind, ticket.difficulty)
                chosen = choose_lane(candidates, records, self.rng).lane
                self.routes[ticket.key] = chosen
                self.wake[chosen].set()
                self.log(chosen, f"routed {ticket.key} ({ticket.kind}, {ticket.difficulty}) here: "
                                 f"{describe(candidates, records)}")
            return chosen == lane_name

    # ------------------------------------------------------------------ the work
    def process(self, ticket: Ticket, lane_name: str, lane: dict[str, Any], tickets: list[Ticket]) -> str:
        by_key = {t.key: t for t in tickets}
        covered = by_key.get(ticket.covers) if ticket.covers else None
        base_branch = covered.branch if covered else self.main
        # A ticket left unfinished by a lane that hit its limit starts from that lane's work. The gates
        # still compare against base_branch, so the unfinished commit is checked like any other.
        start_branch = ticket.resume_branch or base_branch
        resumed_from = resume_lane(ticket.resume_branch)
        branch = branch_name(ticket, lane_name)
        wt_root = (self.root / self.config.get("worktrees_dir", "../worktrees")).resolve()
        path = wt_root / f"{ticket.key}-{lane_name}"
        started = time.monotonic()

        if self.has_remote:
            self._git(["fetch", self.remote], self.root)
        if path.exists():
            self._git(["worktree", "remove", "--force", str(path)], self.root)
        wt_root.mkdir(parents=True, exist_ok=True)
        code, out = self._git(["worktree", "add", "-B", branch, str(path), self._ref(start_branch)], self.root)
        if code != 0:
            self.queue.release(ticket, "todo", note=f"Could not create worktree: {out[-300:]}")
            self.log(lane_name, f"{ticket.key} worktree failed: {out.strip()[-200:]}")
            return "error"

        if resumed_from:
            self.log(lane_name, f"{ticket.key} continues the unfinished work of {resumed_from}")
        outcome, last_failure, attempts = "needs_human", "", 0
        resume_branch = ticket.resume_branch  # kept if this lane also stops before changing anything
        usage: Usage | None = None  # summed over attempts; an attempt without usage makes cost unknown
        gate_failures = 0
        max_attempts = int(self.config.get("max_attempts", 2))
        gate_cmd = [sys.executable if part in ("python", "{python}") else part.replace("{base}", self._ref(base_branch))
                    for part in self.config.get("gate_command", [])]
        lane_cmd = [part.replace("{prompt}", LANE_INSTRUCTION) for part in lane["command"]]
        fix_cmds = [[sys.executable if part == "{python}" else part for part in shlex.split(check["fix"])]
                    for check in stack_profile(self.config)["checks"] if check.get("fix")]
        timeout = int(lane.get("timeout_minutes", 30)) * 60

        for attempts in range(1, max_attempts + 1):
            task = path / ".factory" / "task.md"
            task.parent.mkdir(exist_ok=True)
            task.write_text(build_prompt(ticket, covered, last_failure, self.tests_dir, resumed_from), encoding="utf-8")
            if lane.get("isolation") == "docker":
                container = container_name(lane_name, ticket.key)
                self.runner(["docker", "rm", "-f", container], path, 60)  # leftover from a crash
                code, out = self.runner(docker_command(lane_cmd, path, lane, container), path, timeout)
                if code == 124:  # the docker client timed out; the container itself keeps running
                    self.runner(["docker", "rm", "-f", container], path, 60)
            else:
                code, out = self.runner(lane_cmd, path, timeout)
            attempt_usage = lane_usage(out, lane)
            usage = attempt_usage if usage is None else usage + attempt_usage
            if matches_limit(limit_text(out, lane.get("usage_format")), lane.get("limit_patterns") or []):
                minutes = float(lane.get("cooldown_minutes", 60))
                self.cooldown_until[lane_name] = time.monotonic() + minutes * 60
                outcome = "quota"
                self.log(lane_name, f"hit its usage limit; cooling down {minutes:g} min")
                if self._save_unfinished(ticket, lane_name, branch, path):
                    self.log(lane_name, f"{ticket.key}: saved its unfinished work on {branch} for the next lane")
                    resume_branch = branch
                break
            for fix in fix_cmds:  # formatting is fixed here for 0 tokens instead of by a paid retry
                self.runner(fix, path, 300)
            self._git(["add", "-A"], path)
            if self._git(["diff", "--cached", "--quiet"], path)[0] == 0:
                last_failure = f"The lane made no file changes (exit {code}). Output tail:\n{out[-800:]}"
                self.log(lane_name, f"{ticket.key} attempt {attempts}: no changes")
                continue
            self._git(["commit", "-q", "-m", self._commit_message(ticket, lane_name, ticket.summary)], path)
            gcode, gout = self.runner(gate_cmd, path, 900)
            if gcode == 0:
                outcome = "passed"
                self.log(lane_name, f"{ticket.key} attempt {attempts}: gates passed")
                break
            last_failure = gout[-2000:]
            gate_failures += 1
            why = gate_failure_summary(gout)
            self.log(lane_name, f"{ticket.key} attempt {attempts}: gates failed" + (f": {why}" if why else ""))

        result = self._hand_off(ticket, lane_name, branch, outcome, last_failure, covered, tickets, resume_branch)
        self._git(["worktree", "remove", "--force", str(path)], self.root)
        self._record({"at": now_iso(), "worker": self.worker, "lane": lane_name, "ticket": ticket.key,
                      "kind": ticket.kind, "difficulty": ticket.difficulty, "attempts": attempts,
                      "outcome": result, "seconds": round(time.monotonic() - started),
                      "gate_failures": gate_failures, "resumed_from": resumed_from or None,
                      **(usage or Usage()).as_record()})
        return result

    def _commit_message(self, ticket: Ticket, lane_name: str, subject: str) -> str:
        """Trailers name the lane and the kind, so the protect gate checks each commit by its own kind."""
        return (f"{ticket.key}: {subject}\n\nAgent-Lane: {lane_name}\n"
                f"Agent-Kind: {ticket.kind}\nAgent-Worker: {self.worker}")

    def _save_unfinished(self, ticket: Ticket, lane_name: str, branch: str, path: Path) -> bool:
        """Commits whatever the lane wrote before its limit hit, and pushes it, so the next lane can
        continue instead of starting over. False when the lane changed nothing."""
        self._git(["add", "-A"], path)
        if self._git(["diff", "--cached", "--quiet"], path)[0] == 0:
            return False
        subject = f"unfinished, {lane_name} hit its usage limit"
        self._git(["commit", "-q", "-m", self._commit_message(ticket, lane_name, subject)], path)
        if self.has_remote:
            self._git(["push", "-q", "-u", "--force-with-lease", self.remote, branch], self.root)
        return True

    def _hand_off(self, ticket: Ticket, lane_name: str, branch: str, outcome: str, failure: str,
                  covered: Ticket | None, tickets: list[Ticket], resume_branch: str = "") -> str:
        if outcome == "quota":
            note = f"{lane_name} hit its usage limit; back in the queue."
            if resume_branch:
                note += f" Its unfinished work is on {resume_branch}; the next lane continues it."
            self.queue.release(ticket, "todo", note=note, resume_branch=resume_branch)
            return "quota"
        if outcome != "passed":
            note = f"Gates still failing after retries on {lane_name}. Last output:\n{failure[-1500:]}"
            self.queue.release(ticket, "needs_human", note=note, branch=branch, resume_branch="")
            self.log(lane_name, f"{ticket.key} -> needs_human")
            return "needs_human"
        if self.has_remote:
            self._git(["push", "-q", "-u", "--force-with-lease", self.remote, branch], self.root)
        if ticket.kind == "impl" and covering_ticket(ticket, tickets):
            self.queue.release(ticket, "built", branch=branch, built_lane=lane_name, resume_branch="")
            self.log(lane_name, f"{ticket.key} built; waiting for its tests ticket")
            return "built"
        pr_note = self._open_pr(ticket, branch, covered)
        self.queue.release(ticket, "review", note=pr_note, branch=branch, resume_branch="")
        if covered:
            self.queue.release(covered, "review", note=f"Reviewed together with {ticket.key}: {pr_note}")
        self.log(lane_name, f"{ticket.key} -> review ({pr_note})")
        return "review"

    def _open_pr(self, ticket: Ticket, branch: str, covered: Ticket | None) -> str:
        if not (self.has_remote and shutil.which("gh")):
            return f"branch {branch} ready; open the PR manually"
        title = f"{covered.key} + {ticket.key}: {covered.summary}" if covered else f"{ticket.key}: {ticket.summary}"
        body = "Opened by the factory dispatcher.\n\nAcceptance:\n" + "\n".join(
            f"- {a}" for a in (covered.acceptance if covered else []) + ticket.acceptance)
        self.runner(["gh", "label", "create", "agent", "--force", "--color", "5319e7"], self.root, 60)
        code, out = self.runner(["gh", "pr", "create", "--head", branch, "--base", self.main, "--title", title,
                                 "--body", body, "--label", "agent"], self.root, 120)
        return out.strip().splitlines()[-1] if code == 0 and out.strip() else f"branch {branch} pushed; PR failed"

    # ------------------------------------------------------------------ loops
    def lane_loop(self, lane_name: str, once: bool) -> None:
        poll = int(self.config.get("poll_seconds", 60))
        wake = self.wake[lane_name]
        while not self.stop.is_set():
            wake.clear()
            try:
                result = self.step(lane_name)
            except Exception as exc:  # one broken step must not kill the lane
                self.log(lane_name, f"error: {exc}")
                result = "error"
            if once and result in ("idle", "pr-cap", "cooling", "error"):
                # leaving: tickets routed to this lane must be routed again among the lanes still running
                with self._routing_lock:
                    self.running_lanes.discard(lane_name)
                self._wake_all()
                return
            if result in ("idle", "pr-cap", "cooling", "error", "routed-away"):
                # a ticket routed here, or a lane leaving, ends the wait early
                wake.wait(poll)

    def run(self, once: bool = False, only: list[str] | None = None) -> None:
        names = [n for n in self.lanes if not only or n in only]
        self.running_lanes = set(names)
        if not names:
            raise SystemExit("No lanes enabled. Enable lanes in lanes.local.yaml (python tools/doctor.py).")
        threads = [threading.Thread(target=self.lane_loop, args=(n, once), name=n, daemon=True) for n in names]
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
