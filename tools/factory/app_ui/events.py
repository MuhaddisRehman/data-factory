"""Engine log lines as structured events, so the workshop scene can act on them.

The Dispatcher and the Controller write lines like `[12:01:02] [claude#2] DEMO-5 attempt 1: coding`.
`parse_event` turns one into a dict: when, who (the session label), its lane and slot, what kind of
thing happened, the ticket, and the details that kind carries. A line it does not know becomes a
`note`, so new log lines never break the stream; they only show as text.
"""

from __future__ import annotations

import re
from typing import Any

LINE = re.compile(r"^\[(?P<time>[\d:]+)\] \[(?P<who>[^\]]+)\] (?P<message>.*)$", re.DOTALL)
KEY = r"(?P<ticket>[A-Za-z][\w.]*-\d+)"
APP = "app"

# (kind, pattern) in the order they are tried; the first match wins.
PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("claimed", re.compile(rf"^claimed {KEY}: (?P<summary>.*)$")),
    ("routed", re.compile(rf"^routed {KEY} ")),
    ("resumed", re.compile(rf"^{KEY} continues the unfinished work of (?P<source>\S+)$")),
    ("coding", re.compile(rf"^{KEY} attempt (?P<attempt>\d+): coding$")),
    ("gates", re.compile(rf"^{KEY} attempt (?P<attempt>\d+): running gates$")),
    ("passed", re.compile(rf"^{KEY} attempt (?P<attempt>\d+): gates passed$")),
    ("failed", re.compile(rf"^{KEY} attempt (?P<attempt>\d+): gates failed(?:: (?P<why>.*))?$")),
    ("no_changes", re.compile(rf"^{KEY} attempt (?P<attempt>\d+): no changes$")),
    ("unavailable", re.compile(r"^(?P<why>is not (?:installed|signed in)); ")),
    ("limit", re.compile(r"^hit its usage limit; (?P<why>.*)$")),
    ("stopping", re.compile(rf"^{KEY}: stopping, (?P<account>\S+) is resting$")),
    ("saved", re.compile(rf"^{KEY}: saved its unfinished work on (?P<branch>\S+)")),
    ("needs_human", re.compile(rf"^{KEY} -> needs_human$")),
    ("built", re.compile(rf"^{KEY} built; ")),
    ("review", re.compile(rf"^{KEY} -> review")),
    ("worktree_failed", re.compile(rf"^{KEY} worktree failed")),
    ("released", re.compile(rf"^{KEY} (?:claimed by someone else first|overlaps )")),
    ("error", re.compile(r"^error: (?P<why>.*)$")),
    ("drafting", re.compile(r"^drafting an? ")),
]
APP_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("shop_open", re.compile(r"^started$")),
    ("shop_closing", re.compile(r"^stopping after the current work finishes$")),
    ("shop_closing", re.compile(r"^stopping now; ")),
    ("shop_stopped", re.compile(r"^factory stopped")),
    ("created", re.compile(r"^created (?P<tickets>.+)$")),
    ("approved", re.compile(rf"^{KEY} approved and (?:sent|added) \((?P<address>.*)\)$")),
    ("put_back", re.compile(rf"^{KEY} put back in the queue$")),
]


def split_label(who: str) -> tuple[str, int]:
    """`claude#2` -> ("claude", 2).

    A lane with one session has no number: `codex` -> ("codex", 1)."""
    lane, _, slot = who.partition("#")
    return lane, int(slot) if slot.isdigit() else 1


def parse_event(line: str) -> dict[str, Any]:
    """One log line as an event. Always has `kind`, `who`, `lane`, `slot`, `time` and `text`."""
    match = LINE.match(line.strip())
    if not match:
        return {"kind": "note", "who": "", "lane": "", "slot": 0, "time": "", "text": line}
    who, message = match["who"], match["message"]
    lane, slot = split_label(who) if who != APP else ("", 0)
    event: dict[str, Any] = {
        "kind": "note",
        "who": who,
        "lane": lane,
        "slot": slot,
        "time": match["time"],
        "text": message,
    }
    for kind, pattern in APP_PATTERNS if who == APP else PATTERNS:
        found = pattern.match(message)
        if not found:
            continue
        event["kind"] = kind
        for name, value in found.groupdict().items():
            if value is None:
                continue
            if name == "attempt":
                event[name] = int(value)
            elif name == "tickets":
                event[name] = [part.strip() for part in value.split(" and ")]
            else:
                event[name] = value
        break
    return event
