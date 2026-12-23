"""What the app can do, as plain methods the server calls. No HTTP here, so it is unit-tested.

Ported from Game Factory's app, but backed by data-factory's own parts: the real Dispatcher runs the
lanes (Start / Stop), the ticket queue holds the board, .factory/runs.jsonl and routing.py give the
History tab its numbers. Only one project at a time and only the YAML queue can take new tickets.
"""

from __future__ import annotations

import collections
import json
import random
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from .. import approval
from ..config import ContractError, enabled_lanes, load_config, project_contract, save_lane_enabled, settings_file
from ..engine import (
    CUT_SHORT,
    Dispatcher,
    docker_command,
    find_main_branch,
    no_push_environment,
    read_runs,
    run_cmd,
    session_count,
    stop_commands,
)
from ..model import ACTIVE, Ticket, blockers, eligible_lanes, lane_may_take
from ..queues import YamlQueue, make_queue
from ..routing import LaneRecord, expected_cost_per_success, lane_records
from ..setup import (
    SetupJobs,
    add_shortcut,
    ensure_local_settings,
    explain_failure,
    missing_program,
    output_tail,
    read_tests,
    save_publishing,
    setup_view,
    tool_view,
)
from ..try_it import TryRunner
from .drafting import (
    DRAFT_FILE,
    DRAFT_INSTRUCTION,
    TEMPLATES,
    draft_prompt,
    draft_to_form,
    find_json,
    new_tickets,
    template_named,
)

LOG_LINES_KEPT = 400
RECENT_RUNS_SHOWN = 60
PASSING_OUTCOMES = ("review", "built")
DRAFT_TIMEOUT_SECONDS = 600
TOOL_CHECK_SECONDS = 300.0  # how old what we know about the AIs (signed in or not) may get
CLOSE_WAIT_SECONDS = 15.0  # for saving the work of agents that are ended when Handoff closes


class Controller:
    def __init__(self, config: dict[str, Any], rng: random.Random | None = None, *, is_demo: bool = False) -> None:
        self.config = config
        self.root = Path(config["root"])
        self.queue = make_queue(config)
        self.rng = rng
        self.is_demo = is_demo
        self.log_lines: collections.deque[str] = collections.deque(maxlen=LOG_LINES_KEPT)
        self.log_count = 0  # lines ever logged, so the event stream knows which ones are new
        self.dispatcher: Dispatcher | None = None
        self.thread: threading.Thread | None = None
        self.drafts: dict[str, dict[str, Any]] = {}
        self.drafting_lanes: set[str] = set()
        self._lock = threading.Lock()
        self.setup_jobs = SetupJobs(config)
        try:
            contract = project_contract(config)
        except ValueError:
            contract = {}
        self.try_runner = TryRunner(self.root, contract)  # Try it: the project in its own folder
        self.sending: set[str] = set()  # tickets being approved, merged or sent right now
        self._remote_found: dict[str, bool] = {}  # remote name -> whether git knows it
        self.tools: dict[str, dict[str, Any]] = {}  # AI -> what the last check found (tool_view)
        self._tools_checked_at = 0.0
        self._is_checking_tools = False
        self.started_at = 0.0

    # ------------------------------------------------------------------ log
    def log(self, line: str) -> None:
        self.log_lines.append(line)
        self.log_count += 1

    def note(self, lane: str, message: str) -> None:
        """A line in the same format the Dispatcher writes."""
        self.log(f"[{time.strftime('%H:%M:%S')}] [{lane or 'app'}] {message}")

    # ------------------------------------------------------------------ run
    @property
    def is_running(self) -> bool:
        return bool(self.thread and self.thread.is_alive())

    def start(self) -> None:
        with self._lock:
            if self.is_running:
                if self.is_stopping:
                    raise RuntimeError("The AIs are still finishing. Press Start again in a moment.")
                return
            lanes = enabled_lanes(self.config)
            if not lanes:
                raise RuntimeError("Turn on at least one AI first.")
            problems = {name: self._fresh_problem(name) for name in lanes}
            if all(problems.values()):
                raise RuntimeError(f"No AI can work yet. {' '.join(problems.values())}")
            if run_cmd(["git", "rev-parse", "--verify", "--quiet", "HEAD"], self.root, 30)[0] != 0:
                raise RuntimeError(
                    "This project has no saved version in git yet. Make its first commit, then press Start."
                )
            self._reload_contract()  # work is checked against the checks in factory.yaml now
            previous = self.dispatcher
            self.dispatcher = Dispatcher(self.config, self.queue, log=self.log, rng=self.rng)
            if previous:  # a lane resting from a usage limit is still resting after Stop / Start
                self.dispatcher.cooldown_until.update(previous.cooldown_until)
            self.dispatcher.unavailable.update({n: why for n, why in problems.items() if why})
            self.started_at = time.time()
            self.thread = threading.Thread(target=self._run, daemon=True, name="factory")
            self.thread.start()
            self.note("", "started")

    def _run(self) -> None:
        assert self.dispatcher is not None
        try:
            self.dispatcher.run()
        except Exception as exc:  # shown in the app instead of killing it
            self.note("", f"factory stopped: {exc}")

    def stop(self) -> None:
        if self.dispatcher and self.is_running:
            self.dispatcher.stop.set()
            self.dispatcher._wake_all()
            self.note("", "stopping after the current work finishes")

    @property
    def is_stopping(self) -> bool:
        return bool(self.dispatcher and self.is_running and self.dispatcher.stop.is_set())

    def stop_now(self) -> None:
        """Ends the agents at work. What they did is saved and their tickets go back in the queue."""
        if self.dispatcher and self.is_running and not self.dispatcher.halted.is_set():
            self.note("", "stopping now; unfinished work is saved")
            self.dispatcher.halt()

    def set_lane_enabled(self, name: str, is_enabled: bool) -> None:
        if name not in self.config.get("lanes", {}):
            raise ValueError(f"Unknown AI {name}")
        if self.is_running:
            raise RuntimeError("Stop the factory before turning AIs on or off.")
        if is_enabled:
            self._check_tool(name)
            if problem := self.lane_problem(name)[1]:
                raise RuntimeError(problem)
        self.config["lanes"][name]["enabled"] = bool(is_enabled)
        save_lane_enabled(self.root, name, bool(is_enabled))

    # ------------------------------------------------------------------ setup
    def prepare_settings(self) -> None:
        """First run: write the personal settings file. New people start with work kept on this
        computer; pushing to GitHub is something they choose."""
        if ensure_local_settings(self.root):
            self.config["worker"] = load_config(self.root).get("worker", "")
            save_publishing(self.config, is_pushing=False)

    def setup(self) -> dict[str, Any]:
        view = setup_view(self.config)
        self._remote_found.clear()
        self._remember_tools({tool["name"]: tool for tool in view["tools"]})
        return view

    def _remember_tools(self, tools: dict[str, dict[str, Any]]) -> None:
        self.tools.update(tools)
        self._tools_checked_at = time.monotonic()
        if self.dispatcher:  # an AI that was just fixed may take tickets again
            for name, tool in tools.items():
                if not tool["problem"] and self.dispatcher.unavailable.pop(name, ""):
                    self.dispatcher._wake_all()

    def _check_tools_in_background(self) -> None:
        """Asking each tool whether it is signed in takes seconds, so the page never waits for it."""
        is_fresh = time.monotonic() - self._tools_checked_at < TOOL_CHECK_SECONDS
        if self._is_checking_tools or (self.tools and is_fresh):
            return
        self._is_checking_tools = True

        def check() -> None:
            try:
                tests = read_tests(self.root)
                lanes = dict(self.config.get("lanes") or {})
                tools = {n: tool_view(self.root, n, lane, tests) for n, lane in lanes.items()}
                self.tools.update(tools)  # a running AI that failed is only let back in by Set up
                self._tools_checked_at = time.monotonic()
            finally:
                self._is_checking_tools = False

        threading.Thread(target=check, daemon=True, name="check-tools").start()

    def _check_tool(self, name: str) -> None:
        lane = self.config["lanes"][name]
        self.tools[name] = tool_view(self.root, name, lane, read_tests(self.root))

    def _fresh_problem(self, name: str) -> str:
        """A known problem is checked again: the person may have just fixed it outside the app."""
        if self.lane_problem(name)[0]:
            self._check_tool(name)
        return self.lane_problem(name)[1]

    def lane_problem(self, name: str) -> tuple[str, str]:
        """Why this AI cannot work, short and in full, or two empty strings."""
        missing = missing_program(name, self.config["lanes"][name])  # quick, so always asked again
        if missing:
            return "Not installed", missing
        found = self.dispatcher.unavailable.get(name) if self.dispatcher and self.is_running else ""
        if found:
            return found.removeprefix("is ").capitalize(), f"{name} {found}."
        known = self.tools.get(name) or {}
        if known.get("problem") == "Not installed":  # it has been installed since
            return "", ""
        return known.get("problem", ""), known.get("problem_detail", "")

    def set_publishing(self, is_pushing: bool) -> None:
        if self.is_running:
            raise RuntimeError("Stop the factory before changing where finished work goes.")
        save_publishing(self.config, is_pushing)

    def add_shortcut(self) -> None:
        add_shortcut(self.root)

    def close(self) -> None:
        """Ends everything Handoff started: no agent keeps working, or spending, without it."""
        self.stop_now()
        self.setup_jobs.close()
        self.try_runner.stop()
        if self.thread:
            self.thread.join(CLOSE_WAIT_SECONDS)
        stop_commands()

    # ------------------------------------------------------------------ views
    def lanes_view(self) -> list[dict[str, Any]]:
        tickets = self._tickets()
        by_key = {t.key: t for t in tickets}
        worker = self.config.get("worker", "")
        now = time.monotonic()
        self._check_tools_in_background()
        cooldowns = self.dispatcher.cooldown_until if self.dispatcher else {}
        session_work = dict(self.dispatcher.session_work) if self.dispatcher else {}
        phases = dict(self.dispatcher.session_phase) if self.dispatcher else {}
        out = []
        for name, lane in (self.config.get("lanes") or {}).items():
            account = str(lane.get("account") or name)
            count = session_count(lane)
            active = [
                t
                for t in tickets
                if t.status == ACTIVE and t.claimed_lane == name and t.claimed_by == worker
            ]
            sessions = self._sessions_view(name, count, active, session_work, by_key, phases, now)
            current = active[0] if active else None
            rest_seconds = max(0.0, cooldowns.get(account, 0.0) - now)
            if not lane.get("enabled"):
                state = "off"
            elif current:
                state = "working"
            elif name in self.drafting_lanes:
                state = "drafting"
            elif rest_seconds:
                state = "resting"
            else:
                state = "waiting" if self.is_running else "stopped"
            problem, problem_detail = self.lane_problem(name)
            is_pile_full = bool(self.dispatcher and self.dispatcher.is_review_pile_full)
            out.append(
                {
                    "name": name,
                    "problem": problem,
                    "problem_detail": problem_detail,
                    "is_tested": bool(self.tools.get(name, {}).get("is_tested")) and not problem,
                    "is_checked": name in self.tools,
                    "is_waiting_for_review": state == "waiting" and is_pile_full,
                    "is_enabled": bool(lane.get("enabled")),
                    "takes": lane.get("takes") or [],
                    "state": state,
                    "ticket": f"{current.key}: {current.summary}" if current else "",
                    "rest_seconds": round(rest_seconds),
                    "account": account,
                    "sessions": sessions,
                }
            )
        return out

    @staticmethod
    def _sessions_view(
        name: str,
        count: int,
        active: list[Ticket],
        session_work: dict[str, str],
        by_key: dict[str, Ticket],
        phases: dict[str, dict[str, Any]] | None = None,
        now: float = 0.0,
    ) -> list[dict[str, Any]]:
        """One row per session: which ticket it works on, if any, and what it is doing with it
        (phase, attempt, seconds at work). Without a running dispatcher the lane's claimed tickets
        fill its sessions in order."""
        unplaced = [t for t in active if t.key not in session_work.values()]
        rows = []
        for slot in range(1, count + 1):
            label = name if count == 1 else f"{name}#{slot}"
            key = session_work.get(label)
            ticket = by_key.get(key) if key else (unplaced.pop(0) if unplaced else None)
            phase = (phases or {}).get(label, {}) if ticket else {}
            rows.append(
                {
                    "slot": slot,
                    "label": label,
                    "ticket": f"{ticket.key}: {ticket.summary}" if ticket else "",
                    "phase": phase.get("phase", "starting" if ticket else ""),
                    "attempt": phase.get("attempt", 0),
                    "working_seconds": round(now - phase["since"]) if "since" in phase else 0,
                }
            )
        return rows

    def _tickets(self) -> list[Ticket]:
        try:
            return self.queue.tickets()
        except FileNotFoundError:
            return []

    def board(self) -> list[dict[str, Any]]:
        tickets = self._tickets()
        by_key = {t.key: t for t in tickets}
        enabled = enabled_lanes(self.config)
        lanes = {name: lane for name, lane in enabled.items() if not self.lane_problem(name)[0]}
        is_alone = (
            self.config.get("queue") != "jira" and self.config.get("push_before_approval") is not True
        )
        rows = []
        contract = self._current_contract() if any(t.status == "review" for t in tickets) else None
        for ticket in tickets:
            row = {**ticket.to_dict(), "status": ticket.status}
            if ticket.status == "todo":
                takers = (
                    eligible_lanes(ticket, by_key, lanes)
                    if is_alone
                    else [name for name, lane in lanes.items() if lane_may_take(ticket, name, lane)]
                )
                per_lane = [blockers(ticket, by_key, name, is_alone) for name in takers]
                reasons = (
                    [] if not all(per_lane) else sorted({r for found in per_lane for r in found})
                )
                if not takers:
                    reasons.append(self._why_nobody(ticket, lanes))
                row["blocked"] = reasons
            row.update(self._approval_view(ticket, by_key, contract))
            rows.append(row)
        return rows

    def _why_nobody(self, ticket: Ticket, lanes: dict[str, Any]) -> str:
        if ticket.lane:
            if ticket.lane not in (self.config.get("lanes") or {}):
                return f"it is set for {ticket.lane}, which this project does not have"
            problem = self.lane_problem(ticket.lane)[0].lower()
            return f"it is set for {ticket.lane}, which is {problem or 'off'}"
        if not lanes:
            return "no AI is on and able to work"
        return f"no AI that is on takes {ticket.difficulty} tickets"

    def history(self) -> dict[str, Any]:
        """Per lane totals, the routing scorecard per kind of ticket, and the latest runs."""
        runs = read_runs(self.root)
        per_lane: dict[str, dict[str, Any]] = {}
        for row in runs:
            lane = per_lane.setdefault(
                row["lane"], {"lane": row["lane"], "runs": 0, "passed": 0, "limits": 0,
                              "cost": 0.0, "unknown_costs": 0, "judged": 0}
            )
            lane["runs"] += 1
            lane["passed"] += row["outcome"] in PASSING_OUTCOMES
            lane["judged"] += row["outcome"] not in CUT_SHORT  # a run cut short neither passed nor failed
            lane["limits"] += row["outcome"] == "quota"
            lane["cost"] += row.get("cost_usd") or 0.0
            lane["unknown_costs"] += row.get("cost_usd") is None  # not free: the tool did not say
        for lane in per_lane.values():
            if lane["unknown_costs"] == lane["runs"]:
                lane["cost"] = None
            is_known = lane["passed"] and not lane["unknown_costs"]
            lane["cost_per_pass"] = lane["cost"] / lane["passed"] if is_known else None
        scorecard = []
        lanes = list((self.config.get("lanes") or {}).keys())
        for kind, difficulty in sorted({(r["kind"], r["difficulty"]) for r in runs}):
            records = lane_records(runs, kind, difficulty)
            expected = expected_cost_per_success(lanes, records)
            for name in sorted(lanes, key=lambda lane_name: expected[lane_name]):
                record = records.get(name, LaneRecord())
                scorecard.append(
                    {
                        "kind": kind,
                        "difficulty": difficulty,
                        "lane": name,
                        "runs": record.runs,
                        "passes": record.passes,
                        "pass_rate": round(record.posterior_pass_rate, 2),
                        "mean_cost": record.mean_cost,
                        "cost_per_success": expected[name]
                        if record.mean_cost is not None
                        else None,
                    }
                )
        return {
            "lanes": sorted(per_lane.values(), key=lambda lane: lane["lane"]),
            "scorecard": scorecard,
            "runs": list(reversed(runs[-RECENT_RUNS_SHOWN:])),
        }

    def checkout_label(self) -> str:
        status, branch = run_cmd(["git", "symbolic-ref", "--quiet", "--short", "HEAD"], self.root)
        if status == 0:
            return branch.strip()
        if status == 1:
            status, revision = run_cmd(["git", "rev-parse", "--short", "HEAD"], self.root)
            if status == 0:
                return f"Detached at {revision.strip()}"
        return "Branch unavailable"

    def state(self) -> dict[str, Any]:
        return {
            "is_running": self.is_running,
            "is_stopping": self.is_stopping,
            "started_at": self.started_at if self.is_running else 0,
            "project": self.root.name,
            "project_path": str(self.root.resolve()),
            "checkout": self.checkout_label(),
            "is_demo": self.is_demo,
            "lanes": self.lanes_view(),
            "board": self.board(),
            "log": list(self.log_lines),
            "setup_jobs": self.setup_jobs.view(),
            "try": self.try_runner.view(),
            "templates": [template["name"] for template in TEMPLATES],
            "max_attempts": int(self.config.get("max_attempts", 2)),
        }

    # ------------------------------------------------------------------ tickets
    def add_ticket(self, form: dict[str, Any]) -> list[str]:
        if not isinstance(self.queue, YamlQueue):
            raise RuntimeError("New tickets go straight into Jira with this queue.")
        if not self.queue.path.exists():
            self.queue.path.write_text("tickets: []\n", encoding="utf-8")
        created = new_tickets(form, [t.key for t in self._tickets()])
        self.queue.add(created)
        keys = [ticket["key"] for ticket in created]
        self.note("", f"created {' and '.join(keys)}")
        if self.dispatcher:
            self.dispatcher._wake_all()
        return keys

    def retry(self, key: str) -> None:
        ticket = next((t for t in self._tickets() if t.key == key), None)
        if ticket is None:
            raise ValueError(f"{key} not found")
        is_waiting = ticket.status == "review" and not ticket.published  # main moved under it
        if is_waiting:
            # Work waiting for review is redone from the new main, so what is approved is checked as
            # it is. A feature and its tests were checked together, so both are redone.
            pair = [t for t in self._tickets() if t.key in (ticket.covers, key) or t.covers == key]
            for each in pair:
                note = "Put back in the queue to redo it on the new version."
                self.queue.release(each, "todo", note=note, resume_branch="", ready_commit="", branch="")
            self.note("", f"{' and '.join(t.key for t in pair)} put back in the queue")
            return
        if ticket.status not in ("needs_human", ACTIVE) or (
            ticket.status == ACTIVE and self.is_running
        ):
            raise ValueError(f"{key} is {ticket.status}; only stuck tickets can be put back")
        # the next run continues the earlier attempt; a ticket stuck in progress keeps what it was resuming
        resume_branch = (ticket.branch if ticket.status == "needs_human" else "") or ticket.resume_branch
        self.queue.release(ticket, "todo", note="Put back in the queue from the app.", resume_branch=resume_branch)
        self.note("", f"{key} put back in the queue")

    # ------------------------------------------------------------------ approval
    def _git(self, args: list[str], cwd: Path) -> tuple[int, str]:
        return run_cmd(["git", *args], cwd, 120)

    def _reload_contract(self) -> None:
        """Reads the checks from the project's settings file again, in case they were edited."""
        if settings_file(self.root) is None:
            return  # settings given in code, as tests do: nothing on disk to read
        self.config["contract"] = load_config(self.root).get("contract")

    def _current_contract(self) -> dict[str, Any] | None:
        """The checks as the project's settings say now; None when they can't be read."""
        try:
            config = load_config(self.root) if settings_file(self.root) is not None else self.config
            return project_contract(config)
        except (OSError, ValueError, ContractError):
            return None

    def _has_remote(self) -> bool:
        remote = str(self.config.get("remote", "origin"))
        if remote not in self._remote_found:  # the board is read every second; ask git once
            code, _ = run_cmd(["git", "remote", "get-url", remote], self.root, 30)
            self._remote_found[remote] = code == 0
        return self._remote_found[remote]

    def _problem(self, ticket: Ticket, record: approval.Verification | None, contract: dict[str, Any] | None,
                 is_merging: bool = True) -> str:
        if contract is None:
            return "The checks in factory.yaml can't be read, so nothing can be approved until they are fixed."
        found = approval.problem(record, self._git, self.root, contract, ticket.ready_commit)
        if found == approval.MAIN_MOVED and not is_merging:
            return ""  # GitHub shows whether a pull request still fits main
        return found

    def _approval_view(self, ticket: Ticket, by_key: dict[str, Ticket], contract: dict[str, Any] | None
                       ) -> dict[str, Any]:
        """What the card shows about approving: what was checked, and what can be done now."""
        view: dict[str, Any] = {"can_merge": False, "can_send": False, "can_check_again": False,
                                "can_reject": False, "verification": None, "approval_problem": ""}
        if ticket.status != "review" or ticket.published:
            return view
        tests_ticket = next((t for t in by_key.values() if t.covers == ticket.key and t.status == "review"), None)
        if tests_ticket and not ticket.ready_commit:
            view["approved_with"] = tests_ticket.key  # a feature is approved together with its tests
            return view
        record = approval.load(self.root, ticket.key)
        if record and record.candidate == ticket.ready_commit:
            view["verification"] = record.to_dict()
        problem = self._problem(ticket, record, contract)
        view["approval_problem"] = problem
        view["can_merge"] = not problem and isinstance(self.queue, YamlQueue)
        view["can_send"] = self._has_remote() and not self._problem(ticket, record, contract, is_merging=False)
        view["can_check_again"] = bool(problem) and bool(ticket.branch)
        view["can_reject"] = True
        return view

    def _ticket_for_approval(self, key: str) -> tuple[Ticket, Ticket | None, dict[str, Ticket]]:
        tickets = {t.key: t for t in self._tickets()}
        ticket = tickets.get(key)
        if ticket is None:
            raise ValueError(f"{key} not found")
        if ticket.status != "review" or ticket.published:
            raise ValueError(f"{key} is not waiting for approval")
        return ticket, tickets.get(ticket.covers) if ticket.covers else None, tickets

    def _checked_record(self, ticket: Ticket, verification: str, is_merging: bool) -> approval.Verification:
        """The record of what was checked, if it still describes this ticket exactly. Raises
        ApprovalRefused saying why when it does not."""
        record = approval.load(self.root, ticket.key)
        problem = self._problem(ticket, record, self._current_contract(), is_merging)
        if problem:
            raise approval.ApprovalRefused(problem)
        assert record is not None
        if verification != record.id:  # the person looked at an older check of this ticket
            raise approval.ApprovalRefused(approval.OUT_OF_DATE)
        return record

    def _begin(self, key: str) -> None:
        with self._lock:
            if key in self.sending:
                raise ValueError(f"{key} is already being approved")
            self.sending.add(key)

    def approve(self, key: str, verification: str = "") -> str:
        """A person approved exactly what they were shown: `verification` names that check. Main moves
        to the checked commit, on this computer only. Returns the commit main is now at."""
        self._begin(key)
        try:
            ticket, covered, _ = self._ticket_for_approval(key)
            if not isinstance(self.queue, YamlQueue):
                raise RuntimeError("With a Jira queue, approved work is sent to GitHub instead.")
            record = approval.load(self.root, key)
            if record and record.id == verification and approval.is_merged(record, self._git, self.root):
                merged = record.candidate  # merged before a crash or restart; only the bookkeeping is left
            else:
                record = self._checked_record(ticket, verification, is_merging=True)
                merged = approval.merge(record, self._git, self.root)
            note = f"Approved and merged into {record.target} at {merged[:7]}."
            for done in (ticket, covered):  # a feature is merged together with its tests
                if done:
                    self.queue.release(done, "done", note=note, merged=merged, ready_commit="")
            approval.forget(self.root, key)
        finally:
            self.sending.discard(key)
        self.note("", f"{key} approved and merged into {record.target} ({merged[:7]})")
        if self.dispatcher:
            self.dispatcher._wake_all()  # tickets that depend on this one may start now
        return merged

    def send(self, key: str, verification: str = "") -> str:
        """A person chose to send exactly what they were shown to GitHub: the checked commit is pushed
        and a pull request opened. Main on this computer is not changed."""
        self._begin(key)
        try:
            ticket, covered, _ = self._ticket_for_approval(key)
            if not self._has_remote():
                raise RuntimeError("This project is not set to send work to GitHub.")
            self._checked_record(ticket, verification, is_merging=False)
            published = Dispatcher(self.config, self.queue, log=self.log).publish(ticket, covered)
            for sent in (ticket, covered):  # a feature goes out together with its tests
                if sent:
                    self.queue.update(sent, published=published)
        finally:
            self.sending.discard(key)
        self.note("", f"{key} approved and sent ({published})")
        return published

    def reject(self, key: str) -> None:
        """A person turned the work down. It stays on its branch, and Put back continues from it."""
        self._begin(key)
        try:
            ticket, covered, _ = self._ticket_for_approval(key)
            for turned_down in (ticket, covered):
                if turned_down:
                    self.queue.release(turned_down, "needs_human", ready_commit="",
                                       note=f"You rejected this. Its work is kept on {turned_down.branch}; "
                                            "put it back in the queue and an AI continues from it.")
            approval.forget(self.root, key)
        finally:
            self.sending.discard(key)
        self.note("", f"{key} rejected")

    def check_again(self, key: str) -> None:
        """Puts finished work back in the queue to be checked against the newest main and the current
        checks. Work that still passes needs no AI; work that fails goes to one, like any retry."""
        self._begin(key)
        try:
            ticket, covered, _ = self._ticket_for_approval(key)
            for again in (covered, ticket):  # a feature first: its tests are checked on top of it
                if again:
                    self.queue.release(again, "todo", ready_commit="", resume_branch=again.branch,
                                       note="Back in the queue to be checked again against the newest main.")
            approval.forget(self.root, key)
        finally:
            self.sending.discard(key)
        self.note("", f"{key} back in the queue to be checked again")
        if self.dispatcher:
            self.dispatcher._wake_all()

    # ------------------------------------------------------------------ drafting
    def draft_ticket(self, template_name: str, lane_name: str, idea: str) -> str:
        """Asks an AI to write a ticket. Runs in the background; poll draft_status with the id."""
        if not idea.strip():
            raise ValueError("Describe what you want first.")
        template = template_named(template_name)
        lane = (self.config.get("lanes") or {}).get(lane_name)
        if not lane:
            raise ValueError(f"Unknown AI {lane_name}")
        if problem := self._fresh_problem(lane_name):
            raise RuntimeError(f"{problem} Pick another AI, or fill the ticket in yourself.")
        draft_id = f"d{int(time.time() * 1000)}"
        self.drafts[draft_id] = {
            "state": "working",
            "message": f"{lane_name} is reading the project",
        }
        threading.Thread(
            target=self._draft, args=(draft_id, template, lane_name, lane, idea), daemon=True
        ).start()
        return draft_id

    def draft_status(self, draft_id: str) -> dict[str, Any]:
        if draft_id not in self.drafts:
            raise ValueError("Unknown draft")
        return self.drafts[draft_id]

    def _draft(
        self, draft_id: str, template: dict[str, Any], name: str, lane: dict[str, Any], idea: str
    ) -> None:
        """A throwaway worktree of main, so the AI can read the code; its edits are discarded."""
        worktrees = (self.root / self.config.get("worktrees_dir", "../worktrees")).resolve()
        folder = worktrees / f"draft-{draft_id}"
        main = find_main_branch(
            self.root, self.config.get("main_branch", "main"), str(self.config.get("remote", "origin"))
        )
        result: dict[str, Any] = {"state": "failed"}
        self.drafting_lanes.add(name)
        self.note(name, f"drafting a {template['name'].lower()} ticket")
        try:
            worktrees.mkdir(parents=True, exist_ok=True)
            code, out = run_cmd(
                ["git", "worktree", "add", "--detach", str(folder), main], self.root, 120
            )
            if code != 0:
                raise RuntimeError(f"Could not make a copy of {main}: {out.strip()[-300:]}")
            task_dir = folder / ".factory"
            task_dir.mkdir(exist_ok=True)
            prompt = draft_prompt(template, idea, project_contract(self.config)["tests"])
            (task_dir / "task.md").write_text(prompt, encoding="utf-8")
            command = [part.replace("{prompt}", DRAFT_INSTRUCTION) for part in lane["command"]]
            if lane.get("isolation") == "docker":
                command = docker_command(command, folder, lane, f"df-draft-{name}")
            timeout = min(int(lane.get("timeout_minutes", 30)) * 60, DRAFT_TIMEOUT_SECONDS)
            remotes = run_cmd(["git", "remote"], self.root, 30)[1].split()
            code, out = run_cmd(command, folder, timeout, env=no_push_environment(remotes))
            written = task_dir / DRAFT_FILE
            data = find_json(written.read_text(encoding="utf-8")) if written.is_file() else None
            data = data or find_json(reply_text(out))
            if data and str(data.get("summary") or "").strip():
                result = {
                    "state": "done",
                    "ticket": draft_to_form(data, template),
                    "message": f"{name} drafted it. Check it, change anything, then create it.",
                }
            elif reason := explain_failure(code, out, lane):
                result["message"] = (
                    f"{name} did not write a ticket. {reason} Pick another AI, or fill it in yourself."
                )
            else:
                result["message"] = f"{name} did not write a ticket. Last output: {output_tail(out)}"
        except Exception as exc:
            result["message"] = str(exc)
        finally:
            run_cmd(["git", "worktree", "remove", "--force", str(folder)], self.root, 120)
            shutil.rmtree(folder, ignore_errors=True)
            self.drafting_lanes.discard(name)
            self.note(name, result.get("message", ""))
            self.drafts[draft_id] = result


def reply_text(output: str) -> str:
    """The AI's own words from a lane's output: the `result` of claude's JSON, codex's agent
    messages, the `response` of agy's JSON, or the output as it is for a plain-text lane."""
    parts = []
    for line in output.splitlines():
        stripped = line.strip()
        if not stripped.startswith("{"):
            continue
        try:
            event = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        if isinstance(event.get("result"), str):
            parts.append(event["result"])
        if isinstance(event.get("response"), str) and "conversation_id" in event:
            parts.append(event["response"])
        item = event.get("item") or {}
        if isinstance(item, dict) and item.get("type") == "agent_message":
            parts.append(str(item.get("text", "")))
    return "\n".join(parts) if parts else output
