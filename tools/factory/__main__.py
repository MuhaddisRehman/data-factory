"""Factory dispatcher CLI.

    python -m tools.factory plan             # what each lane would do now, and why tickets are blocked
    python -m tools.factory run              # run all enabled lanes until Ctrl+C
    python -m tools.factory run --once       # work until every lane is idle, then exit
    python -m tools.factory run --lanes claude,gemini
    python -m tools.factory status           # ticket board
    python -m tools.factory stats            # pass rate per lane (use it to decide which subscriptions earn their keep)
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from .config import enabled_lanes, load_config
from .engine import Dispatcher
from .model import blockers, pick_ticket
from .queues import make_queue


def cmd_plan(config: dict) -> None:
    queue = make_queue(config)
    tickets = queue.tickets()
    by_key = {t.key: t for t in tickets}
    lanes = enabled_lanes(config)
    print(f"worker: {config.get('worker')}   lanes: {', '.join(lanes) or 'none enabled'}\n")
    for name, lane in lanes.items():
        pick = pick_ticket(tickets, name, lane)
        print(f"  {name:8} -> {pick.key + ': ' + pick.summary if pick else 'nothing ready'}")
    print()
    for t in tickets:
        if t.status != "todo":
            continue
        reasons = sorted({r for name in (list(lanes) or [""]) for r in blockers(t, by_key, name)})
        print(f"  {t.key:10} {'ready' if not reasons else 'blocked: ' + '; '.join(reasons)}")


def cmd_status(config: dict) -> None:
    for t in make_queue(config).tickets():
        who = f"  ({t.claimed_by}/{t.claimed_lane})" if t.claimed_by else ""
        print(f"  {t.key:10} {t.status:12} {t.kind:6} {t.difficulty:7} {t.summary}{who}")


def cmd_stats(config: dict) -> None:
    path = Path(config["root"]) / ".factory" / "runs.jsonl"
    if not path.exists():
        print("No runs recorded yet.")
        return
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    by_lane: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_lane[row["lane"]].append(row)
    print(f"  {'lane':8} {'runs':>5} {'passed':>7} {'rate':>6} {'avg tries':>10} {'quota hits':>11}")
    for lane, items in sorted(by_lane.items()):
        passed = sum(1 for r in items if r["outcome"] in ("review", "built"))
        quota = sum(1 for r in items if r["outcome"] == "quota")
        worked = [r for r in items if r["outcome"] != "quota"]
        rate = f"{passed / len(worked):.0%}" if worked else "-"
        tries = f"{sum(r['attempts'] for r in worked) / len(worked):.1f}" if worked else "-"
        print(f"  {lane:8} {len(items):>5} {passed:>7} {rate:>6} {tries:>10} {quota:>11}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--once", action="store_true")
    run.add_argument("--lanes", default="")
    sub.add_parser("plan")
    sub.add_parser("status")
    sub.add_parser("stats")
    args = parser.parse_args()
    config = load_config()
    if args.command == "run":
        only = [n.strip() for n in args.lanes.split(",") if n.strip()]
        Dispatcher(config, make_queue(config)).run(once=args.once, only=only or None)
    else:
        {"plan": cmd_plan, "status": cmd_status, "stats": cmd_stats}[args.command](config)


if __name__ == "__main__":
    main()
