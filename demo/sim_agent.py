"""A simulated coding agent for `data-factory demo`: no AI, no network, no subscription.

The factory runs it exactly like a real lane CLI, inside the ticket's git worktree:

    python demo/sim_agent.py claude|codex

It reads the ticket from .factory/task.md and copies the prepared files from demo/solutions/<KEY>/.
If demo/solutions/<KEY>.first-try/ exists, the first attempt uses that (buggy) version instead, so
the demo shows a gate catching a bug and the retry fixing it. If demo/solutions/<KEY>.cut-off/
exists, the first lane to take the ticket writes those half-done files and then stops with a usage-limit
message, so the demo shows another lane continuing the unfinished work. Asked to draft a ticket
(the app's "Draft it"), it writes the prepared demo/drafts/ticket.json instead. It then prints token usage in the
same format as the real CLI it imitates. The numbers are made up and the output says so.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

SOLUTIONS_DIR = Path(__file__).resolve().parent / "solutions"
DRAFT_SOURCE = Path(__file__).resolve().parent / "drafts" / "ticket.json"
DRAFT_TARGET = Path(".factory/ticket.json")
DRAFT_MARKER = "# Write a"  # first line of the app's draft prompt (tools/factory/app_ui/drafting.py)
TASK_FILE = Path(".factory/task.md")
TICKET_KEY = re.compile(r"^# Ticket (\S+):", re.MULTILINE)
RETRY_MARKER = "Your previous attempt failed"
RESUME_MARKER = "hit its usage limit"  # in the task when another lane left unfinished work
LIMIT_MESSAGE = "[simulated] usage limit reached, try again later"
# `data-factory serve --demo --pace N` slows the simulated agents down, so the scene can be watched
THINKING_SECONDS = float(os.environ.get("DF_SIM_THINKING_SECONDS") or 1.0)
SIMULATED_CONTEXT_TOKENS = 24_000  # roughly what a real agent reads before it starts
CHARACTERS_PER_TOKEN = 4
SIMULATED_PRICE_PER_OUTPUT_TOKEN = 0.000_075


def copy_solution(source: Path) -> list[str]:
    written = []
    for path in sorted(source.rglob("*")):
        if path.is_file():
            target = path.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            written.append(str(target))
    return written


def usage_report(vendor: str, task_text: str, written: list[str]) -> str:
    output_tokens = sum(Path(name).stat().st_size for name in written) // CHARACTERS_PER_TOKEN
    input_tokens = SIMULATED_CONTEXT_TOKENS + len(task_text) // CHARACTERS_PER_TOKEN
    message = f"[simulated] wrote {', '.join(written) or 'nothing'}"
    if vendor == "claude":
        return json.dumps({
            "type": "result", "is_error": False, "result": message,
            "total_cost_usd": round(output_tokens * SIMULATED_PRICE_PER_OUTPUT_TOKEN, 6),
            "modelUsage": {"simulated-claude": {}},
            "usage": {"input_tokens": 12, "cache_read_input_tokens": input_tokens - 2_000,
                      "cache_creation_input_tokens": 2_000, "output_tokens": output_tokens},
        })
    return "\n".join(json.dumps(event) for event in (
        {"type": "item.completed", "item": {"type": "agent_message", "text": message}},
        {"type": "turn.completed", "usage": {"input_tokens": input_tokens,
                                             "cached_input_tokens": input_tokens // 2,
                                             "output_tokens": output_tokens}},
    ))


def main() -> int:
    vendor = sys.argv[1] if len(sys.argv) > 1 else "claude"
    task_text = TASK_FILE.read_text(encoding="utf-8")
    if task_text.startswith(DRAFT_MARKER):
        time.sleep(THINKING_SECONDS)
        shutil.copyfile(DRAFT_SOURCE, DRAFT_TARGET)
        print(usage_report(vendor, task_text, [str(DRAFT_TARGET)]))
        return 0
    match = TICKET_KEY.search(task_text)
    if match is None:
        print("[simulated] no ticket found in .factory/task.md", file=sys.stderr)
        return 1
    key = match.group(1)
    cut_off = SOLUTIONS_DIR / f"{key}.cut-off"
    if cut_off.is_dir() and RESUME_MARKER not in task_text:
        time.sleep(THINKING_SECONDS)
        written = copy_solution(cut_off)
        print(usage_report(vendor, task_text, written))  # tokens spent before the limit still count
        print(LIMIT_MESSAGE, file=sys.stderr)
        return 1
    first_try = SOLUTIONS_DIR / f"{key}.first-try"
    is_retry = RETRY_MARKER in task_text
    source = first_try if first_try.is_dir() and not is_retry else SOLUTIONS_DIR / key
    time.sleep(THINKING_SECONDS)
    written = copy_solution(source) if source.is_dir() else []
    print(usage_report(vendor, task_text, written))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
