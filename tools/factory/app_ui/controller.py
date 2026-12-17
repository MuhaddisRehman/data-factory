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

from ..config import enabled_lanes, load_config, save_lane_enabled, stack_profile
from ..engine import Dispatcher, docker_command, no_push_environment, run_cmd, session_count
from ..model import ACTIVE, Ticket, blockers, lane_may_take, matches_limit
from ..queues import YamlQueue, make_queue
from ..routing import LaneRecord, expected_cost_per_success, lane_records
from ..setup import SetupJobs, add_shortcut, ensure_local_settings, save_publishing, setup_view
from ..usage import limit_text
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


class Controller:
    def __init__(self, config: dict[str, Any], rng: random.Random | None = None) -> None:
        self.config = config
        self.root = Path(config["root"])
        self.queue = make_queue(config)
        self.rng = rng
        self.log_lines: collections.deque[str] = collections.deque(maxlen=LOG_LINES_KEPT)
        self.log_count = 0  # lines ever logged, so the event stream knows which ones are new
        self.dispatcher: Dispatcher | None = None
        self.thread: threading.Thread | None = None
        self.drafts: dict[str, dict[str, Any]] = {}
        self.drafting_lanes: set[str] = set()
        self._lock = threading.Lock()
        self.setup_jobs = SetupJobs(config)
        self.sending: set[str] = set()  # tickets being approved right now
        self._remote_found: dict[str, bool] = {}  # remote name -> whether git knows it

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
                return
            if not enabled_lanes(self.config):
                raise RuntimeError("Turn on at least one AI first.")
            previous = self.dispatcher
            self.dispatcher = Dispatcher(self.config, self.queue, log=self.log, rng=self.rng)
            if previous:  # a lane resting from a usage limit is still resting after Stop / Start
                self.dispatcher.cooldown_until.update(previous.cooldown_until)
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

    def set_lane_enabled(self, name: str, is_enabled: bool) -> None:
        if name not in self.config.get("lanes", {}):
            raise ValueError(f"Unknown AI {name}")
        if self.is_running:
            raise RuntimeError("Stop the factory before turning AIs on or off.")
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
        return setup_view(self.config)

    def set_publishing(self, is_pushing: bool) -> None:
        if self.is_running:
            raise RuntimeError("Stop the factory before changing where finished work goes.")
        save_publishing(self.config, is_pushing)

    def add_shortcut(self) -> None:
        add_shortcut(self.root)

    def close(self) -> None:
        self.stop()
        self.setup_jobs.close()

    # ------------------------------------------------------------------ views
    def lanes_view(self) -> list[dict[str, Any]]:
        tickets = self._tickets()
        by_key = {t.key: t for t in tickets}
        worker = self.config.get("worker", "")
        now = time.monotonic()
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
            out.append(
                {
                    "name": name,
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
        lanes = enabled_lanes(self.config)
        rows = []
        for ticket in tickets:
            row = {**ticket.to_dict(), "status": ticket.status}
            if ticket.status == "todo":
                takers = [name for name, lane in lanes.items() if lane_may_take(ticket, name, lane)]
                per_lane = [blockers(ticket, by_key, name) for name in takers]
                reasons = (
                    [] if not all(per_lane) else sorted({r for found in per_lane for r in found})
                )
                if not takers:
                    reasons.append(f"no AI that is on takes {ticket.difficulty} tickets")
                row["blocked"] = reasons
            row["can_approve"] = self._can_approve(ticket)
            rows.append(row)
        return rows

    def _runs(self) -> list[dict[str, Any]]:
        path = self.root / ".factory" / "runs.jsonl"
        if not path.exists():
            return []
        lines = path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]

    def history(self) -> dict[str, Any]:
        """Per lane totals, the routing scorecard per kind of ticket, and the latest runs."""
        runs = self._runs()
        per_lane: dict[str, dict[str, Any]] = {}
        for row in runs:
            lane = per_lane.setdefault(
                row["lane"], {"lane": row["lane"], "runs": 0, "passed": 0, "limits": 0, "cost": 0.0}
            )
            lane["runs"] += 1
            lane["passed"] += row["outcome"] in PASSING_OUTCOMES
            lane["limits"] += row["outcome"] == "quota"
            lane["cost"] += row.get("cost_usd") or 0.0
        for lane in per_lane.values():
            lane["cost_per_pass"] = lane["cost"] / lane["passed"] if lane["passed"] else None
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

    def state(self) -> dict[str, Any]:
        return {
            "is_running": self.is_running,
            "project": self.root.name,
            "lanes": self.lanes_view(),
            "board": self.board(),
            "log": list(self.log_lines),
            "setup_jobs": self.setup_jobs.view(),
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
        if ticket.status not in ("needs_human", ACTIVE) or (
            ticket.status == ACTIVE and self.is_running
        ):
            raise ValueError(f"{key} is {ticket.status}; only stuck tickets can be put back")
        # the next run continues the earlier attempt; a ticket stuck in progress keeps what it was resuming
        resume_branch = (ticket.branch if ticket.status == "needs_human" else "") or ticket.resume_branch
        self.queue.release(ticket, "todo", note="Put back in the queue from the app.", resume_branch=resume_branch)
        self.note("", f"{key} put back in the queue")

    def _can_approve(self, ticket: Ticket) -> bool:
        if ticket.status != "review" or not ticket.ready_commit or ticket.published:
            return False
        remote = str(self.config.get("remote", "origin"))
        if remote not in self._remote_found:  # the board is read every second; ask git once
            code, _ = run_cmd(["git", "remote", "get-url", remote], self.root, 30)
            self._remote_found[remote] = code == 0
        return self._remote_found[remote]

    def approve(self, key: str) -> str:
        """A person approved this ticket: only now is its branch pushed and a pull request opened."""
        tickets = {t.key: t for t in self._tickets()}
        ticket = tickets.get(key)
        if ticket is None:
            raise ValueError(f"{key} not found")
        with self._lock:
            if key in self.sending or not self._can_approve(ticket):
                raise ValueError(f"{key} cannot be approved now")
            self.sending.add(key)
        try:
            covered = tickets.get(ticket.covers) if ticket.covers else None
            published = Dispatcher(self.config, self.queue, log=self.log).publish(ticket, covered)
            for sent in (ticket, covered):  # a feature goes out together with its tests
                if sent:
                    self.queue.update(sent, published=published)
        finally:
            self.sending.discard(key)
        self.note("", f"{key} approved and sent ({published})")
        return published

    # ------------------------------------------------------------------ drafting
    def draft_ticket(self, template_name: str, lane_name: str, idea: str) -> str:
        """Asks an AI to write a ticket. Runs in the background; poll draft_status with the id."""
        if not idea.strip():
            raise ValueError("Describe what you want first.")
        template = template_named(template_name)
        lane = (self.config.get("lanes") or {}).get(lane_name)
        if not lane:
            raise ValueError(f"Unknown AI {lane_name}")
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
        main = self.config.get("main_branch", "main")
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
            profile = stack_profile(self.config)
            prompt = draft_prompt(
                template, idea, profile.get("source_dir", ""), profile["tests_dir"]
            )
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
            if data:
                result = {
                    "state": "done",
                    "ticket": draft_to_form(data, template),
                    "message": f"{name} drafted it. Check it, change anything, then create it.",
                }
            elif matches_limit(
                limit_text(out, lane.get("usage_format")), lane.get("limit_patterns") or []
            ):
                result["message"] = f"{name} hit its usage limit. Try another AI."
            else:
                result["message"] = (
                    f"{name} did not write a ticket. Last output: {out.strip()[-300:]}"
                )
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
