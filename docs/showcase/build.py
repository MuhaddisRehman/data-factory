"""Builds the replay page: docs/showcase/page.html + a recording of a real app run -> index.html.

The recording holds the app's /api/state snapshots, taken every 0.25 s during one run of
`data-factory demo --app` (draft, create, Start, until both tickets reached review).

Usage: python docs/showcase/build.py docs/showcase/recording.json docs/showcase/site/index.html
Deploy the site/ folder alone (e.g. `vercel deploy --prod` inside it): one static file.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIMIT_LINE = "hit its usage limit"
SAVED_LINE = "saved its unfinished work"


def split_handoff(frames: list[dict]) -> list[dict]:
    """A snapshot can catch the limit and the takeover together (they are milliseconds apart).
    Insert the moment between them, cut at the real log line: the lane that ran out is resting
    and its ticket is back in the queue with its unfinished branch; the other lane has not
    claimed it yet."""
    out: list[dict] = []
    for index, frame in enumerate(frames):
        before = frames[index - 1]["state"]["log"] if index else []
        fresh = frame["state"]["log"][len(before):]
        cut = next((k for k, line in enumerate(fresh) if SAVED_LINE in line), None)
        has_takeover = any("continues the unfinished work" in line for line in fresh)
        if cut is not None and has_takeover and any(LIMIT_LINE in line for line in fresh):
            middle = copy.deepcopy(frames[index - 1])
            middle["event"] = None
            middle["t"] = round((middle["t"] + frame["t"]) / 2, 2)
            middle["state"]["log"] = before + fresh[: cut + 1]
            resting = next(line for line in fresh if LIMIT_LINE in line).split("] [")[1].split("]")[0]
            branch = fresh[cut].split(" on ")[1].split(" ")[0]
            for lane in middle["state"]["lanes"]:
                if lane["name"] == resting:
                    lane.update(state="resting", ticket="", rest_seconds=3)
            for ticket in middle["state"]["board"]:
                if ticket.get("claimed_lane") == resting:
                    ticket.update(status="todo", resume_branch=branch)
                    ticket.pop("claimed_lane", None)
            out.append(middle)
        out.append(frame)
    return out


def main(recording_path: str, output_path: str) -> None:
    recording = json.loads(Path(recording_path).read_text(encoding="utf-8"))
    recording["frames"] = split_handoff(recording["frames"])
    data = json.dumps(recording, separators=(",", ":")).replace("</", "<\\/")
    page = (HERE / "page.html").read_text(encoding="utf-8")
    Path(output_path).write_text(page.replace("/*RECORDING*/null", data), encoding="utf-8")
    print(f"{output_path}: {len(recording['frames'])} frames")


if __name__ == "__main__":
    main(*sys.argv[1:3])
