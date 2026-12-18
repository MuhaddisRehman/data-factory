"""Ticket queues. Every queue offers the same four calls: tickets, claim, update, release.

YamlQueue: tickets.yaml in the repo, for one person. A lock file makes it safe for several
           lanes (threads or processes) on one machine.
JiraQueue: Jira Cloud REST API, for teams. Claims are visible to everyone; the
           dispatcher's claim-race check settles two people claiming at the same moment.
"""
from __future__ import annotations

import base64
import json
import os
import time
import urllib.parse
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import yaml

from .model import Ticket


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


STALE_LOCK_SECONDS = 10.0  # the lock is held for milliseconds; an older one was left by a crash


class YamlQueue:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.lock_path = path.with_suffix(path.suffix + ".lock")

    @contextmanager
    def _locked(self, timeout: float = 30.0) -> Iterator[None]:
        deadline = time.monotonic() + timeout
        while True:
            try:
                fd = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.close(fd)
                break
            except (FileExistsError, PermissionError) as exc:
                # Windows answers PermissionError while another thread is deleting the lock
                if isinstance(exc, PermissionError) and os.name != "nt":
                    raise
                if self._is_lock_stale():
                    self.lock_path.unlink(missing_ok=True)
                    continue
                if time.monotonic() > deadline:
                    raise TimeoutError(f"queue locked: {self.lock_path} (delete it if no dispatcher is running)")
                time.sleep(0.05)
        try:
            yield
        finally:
            self.lock_path.unlink(missing_ok=True)

    def _is_lock_stale(self) -> bool:
        try:
            return time.time() - self.lock_path.stat().st_mtime > STALE_LOCK_SECONDS
        except OSError:  # released in the meantime
            return False

    def _read(self) -> dict[str, Any]:
        """The queue file; a file that does not exist yet is an empty queue."""
        if not self.path.exists():
            return {"tickets": []}
        return yaml.safe_load(self.path.read_text(encoding="utf-8")) or {"tickets": []}

    def _write(self, data: dict[str, Any]) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
        tmp.replace(self.path)

    def tickets(self) -> list[Ticket]:
        with self._locked():
            return [Ticket.from_dict(t) for t in self._read().get("tickets", [])]

    def add(self, raw_tickets: list[dict[str, Any]]) -> None:
        """Appends tickets (as written in tickets.yaml) to the end of the queue."""
        with self._locked():
            data = self._read()
            data.setdefault("tickets", []).extend(raw_tickets)
            self._write(data)

    def _modify(self, key: str, changes: dict[str, Any], require_status: str | None = None) -> bool:
        with self._locked():
            data = self._read()
            for raw in data.get("tickets", []):
                if raw.get("key") == key:
                    if require_status and raw.get("status", "todo") != require_status:
                        return False
                    for field_name, value in changes.items():
                        if value in ("", None):
                            raw.pop(field_name, None)
                        else:
                            raw[field_name] = value
                    self._write(data)
                    return True
        return False

    def claim(self, ticket: Ticket, worker: str, lane: str) -> Ticket | None:
        stamp = now_iso()
        changes = {"status": "in_progress", "claimed_by": worker, "claimed_lane": lane, "claimed_at": stamp}
        if not self._modify(ticket.key, changes, require_status="todo"):
            return None
        ticket.status, ticket.claimed_by, ticket.claimed_lane, ticket.claimed_at = "in_progress", worker, lane, stamp
        return ticket

    def update(self, ticket: Ticket, **changes: Any) -> None:
        self._modify(ticket.key, changes)

    def release(self, ticket: Ticket, status: str, note: str = "", **extra: Any) -> None:
        changes = {"status": status, "claimed_by": "", "claimed_lane": "", "claimed_at": "", "note": note}
        changes.update(extra)
        self._modify(ticket.key, changes)


# ---------------------------------------------------------------------------- Jira

FACTORY_TAG = "[factory]"
CLEARED = "-"  # comment values are latest-wins and empty ones are skipped, so "-" stands for "none"


def adf_to_text(node: Any) -> str:
    """Flatten Atlassian Document Format (Jira Cloud descriptions/comments) to plain text."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(adf_to_text(n) for n in node)
    kind = node.get("type")
    if kind == "text":
        return node.get("text", "")
    if kind == "hardBreak":
        return "\n"
    inner = adf_to_text(node.get("content", []))
    if kind in ("paragraph", "heading", "listItem", "codeBlock"):
        prefix = "- " if kind == "listItem" else ""
        return prefix + inner.strip("\n") + "\n"
    return inner


def text_to_adf(text: str) -> dict[str, Any]:
    paragraphs = [{"type": "paragraph", "content": [{"type": "text", "text": line}]} for line in text.splitlines() if line]
    return {"type": "doc", "version": 1, "content": paragraphs or [{"type": "paragraph", "content": []}]}


def parse_description(text: str) -> dict[str, list[str]]:
    """Reads 'Files:' and 'Acceptance:' sections from a ticket description."""
    sections: dict[str, list[str]] = {"files": [], "acceptance": []}
    current = None
    for raw in text.splitlines():
        line = raw.strip()
        lowered = line.lower()
        if lowered.startswith("files:"):
            current = "files"
            rest = line[len("files:"):].strip()
            if rest:
                sections["files"] += [p.strip() for p in rest.split(",") if p.strip()]
            continue
        if lowered.startswith("acceptance:"):
            current = "acceptance"
            continue
        if not line:
            continue
        if current and line.startswith(("-", "*")):
            sections[current].append(line.lstrip("-* ").strip())
        elif line.endswith(":"):
            current = None
    return sections


def parse_factory_comments(comments: list[str]) -> dict[str, str]:
    """Reads '[factory] key=value ...' comments, oldest first.

    Claims (comments with worker=) are earliest-wins since the last '[factory] released',
    so two people claiming the same ticket at once agree on one owner.
    Other values (branch, built_lane) are latest-wins."""
    state: dict[str, str] = {}
    claim: dict[str, str] = {}
    for body in comments:
        body = body.strip()
        if not body.startswith(FACTORY_TAG):
            continue
        rest = body[len(FACTORY_TAG):].split()
        if rest == ["released"]:
            claim = {}
            continue
        values = dict(part.split("=", 1) for part in rest if "=" in part)
        if "worker" in values:
            if not claim:
                claim = {k: values[k] for k in ("worker", "lane", "at") if k in values}
        else:
            state.update(values)
    state.update(claim)
    return state


def ticket_from_issue(issue: dict[str, Any], statuses: dict[str, str]) -> Ticket:
    fields = issue.get("fields", {})
    labels = fields.get("labels") or []

    def label(prefix: str) -> list[str]:
        return [lab.split(":", 1)[1] for lab in labels if lab.startswith(prefix + ":")]

    status_name = (fields.get("status") or {}).get("name", "")
    category = ((fields.get("status") or {}).get("statusCategory") or {}).get("key", "")
    comments = [adf_to_text(c.get("body")) for c in ((fields.get("comment") or {}).get("comments") or [])]
    state = parse_factory_comments(comments)
    if category == "done":
        status = "done"
    elif "factory-needs-human" in labels:
        status = "needs_human"
    elif "factory-built" in labels:
        status = "built"
    elif status_name == statuses["review"]:
        status = "review"
    elif status_name == statuses["in_progress"]:
        status = "in_progress"
    elif status_name == statuses["todo"]:
        status = "todo"
    else:
        status = "other"  # e.g. Idea or Backlog: never picked up
    desc = parse_description(adf_to_text(fields.get("description")))
    return Ticket(
        key=issue["key"],
        summary=fields.get("summary", ""),
        status=status,
        difficulty=(label("difficulty") or ["medium"])[0],
        kind=(label("kind") or ["impl"])[0],
        lane=(label("lane") or [""])[0],
        covers=(label("covers") or [""])[0],
        depends_on=label("depends"),
        files=desc["files"],
        acceptance=desc["acceptance"],
        claimed_by=state.get("worker", "") if status == "in_progress" else "",
        claimed_lane=state.get("lane", "") if status == "in_progress" else "",
        claimed_at=state.get("at", "") if status == "in_progress" else "",
        branch=state.get("branch", ""),
        built_lane=state.get("built_lane", ""),
        ready_commit=state.get("ready_commit", ""),
        published=state.get("published", ""),
        resume_branch="" if state.get("resume_branch") == CLEARED else state.get("resume_branch", ""),
    )


class JiraQueue:
    """Jira Cloud adapter. Credentials from JIRA_EMAIL and JIRA_API_TOKEN env vars."""

    def __init__(self, config: dict[str, Any]) -> None:
        jira = config["jira"]
        self.base = jira["base_url"].rstrip("/")
        self.project = jira["project"]
        self.statuses = {
            "todo": jira.get("status_todo", "To Do"),
            "in_progress": jira.get("status_in_progress", "In Progress"),
            "review": jira.get("status_review", "In Review"),
        }
        email, token = os.environ.get("JIRA_EMAIL"), os.environ.get("JIRA_API_TOKEN")
        if not (email and token):
            raise SystemExit("Set JIRA_EMAIL and JIRA_API_TOKEN to use the Jira queue.")
        self.auth = "Basic " + base64.b64encode(f"{email}:{token}".encode()).decode()

    def _call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        req = urllib.request.Request(
            self.base + path,
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": self.auth, "Accept": "application/json", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else None

    def tickets(self) -> list[Ticket]:
        jql = f'project = "{self.project}" AND labels = factory ORDER BY Rank ASC'
        params = urllib.parse.urlencode(
            {"jql": jql, "fields": "summary,status,labels,description,comment", "maxResults": 100}
        )
        data = self._call("GET", f"/rest/api/3/search/jql?{params}")
        return [ticket_from_issue(issue, self.statuses) for issue in data.get("issues", [])]

    def _comment(self, key: str, text: str) -> None:
        self._call("POST", f"/rest/api/3/issue/{key}/comment", {"body": text_to_adf(text)})

    def _transition(self, key: str, status_name: str) -> None:
        options = self._call("GET", f"/rest/api/3/issue/{key}/transitions").get("transitions", [])
        match = next((t for t in options if t["to"]["name"] == status_name), None)
        if match is None:
            raise RuntimeError(f"{key}: no transition to '{status_name}'. Check status names in lanes config.")
        self._call("POST", f"/rest/api/3/issue/{key}/transitions", {"transition": {"id": match["id"]}})

    def _labels(self, key: str, add: list[str] = (), remove: list[str] = ()) -> None:
        ops = [{"add": a} for a in add] + [{"remove": r} for r in remove]
        if ops:
            self._call("PUT", f"/rest/api/3/issue/{key}", {"update": {"labels": ops}})

    def claim(self, ticket: Ticket, worker: str, lane: str) -> Ticket | None:
        fresh = next((t for t in self.tickets() if t.key == ticket.key), None)
        if fresh is None or fresh.status != "todo":
            return None
        stamp = now_iso()
        self._transition(ticket.key, self.statuses["in_progress"])
        self._comment(ticket.key, f"{FACTORY_TAG} worker={worker} lane={lane} at={stamp}")
        ticket.status, ticket.claimed_by, ticket.claimed_lane, ticket.claimed_at = "in_progress", worker, lane, stamp
        return ticket

    def update(self, ticket: Ticket, **changes: Any) -> None:
        parts = [f"{k}={v}" for k, v in changes.items() if v]
        if parts:
            self._comment(ticket.key, f"{FACTORY_TAG} " + " ".join(parts))

    def release(self, ticket: Ticket, status: str, note: str = "", **extra: Any) -> None:
        if "resume_branch" in extra and not extra["resume_branch"]:
            if ticket.resume_branch:
                extra["resume_branch"] = CLEARED  # the handed-over work is now part of this ticket's branch
            else:
                del extra["resume_branch"]  # nothing to clear; skip the extra comment
        if extra:
            self.update(ticket, **extra)
        if note:
            self._comment(ticket.key, note)
        self._comment(ticket.key, f"{FACTORY_TAG} released")
        if status == "todo":
            self._transition(ticket.key, self.statuses["todo"])
        elif status == "built":
            self._labels(ticket.key, add=["factory-built"])
        elif status == "review":
            self._labels(ticket.key, remove=["factory-built"])
            self._transition(ticket.key, self.statuses["review"])
        elif status == "needs_human":
            self._labels(ticket.key, add=["factory-needs-human"])


def make_queue(config: dict[str, Any]):
    if config.get("queue") == "jira":
        return JiraQueue(config)
    return YamlQueue(Path(config["root"]) / config.get("yaml_queue_path", "tickets.yaml"))
