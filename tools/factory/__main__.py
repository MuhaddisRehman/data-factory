"""data-factory: hand coding tickets to your own AI subscriptions, check the work, measure the cost.

    data-factory demo                 # try it: simulated lanes on a throwaway copy, no subscription
    data-factory doctor               # one-time setup check; creates your lanes.local.yaml
    data-factory setup                # for your AI: what this computer has, then set a project up
    data-factory plan                 # what each lane would do now, and why tickets are blocked
    data-factory run                  # run all enabled lanes until Ctrl+C
    data-factory run --once           # work until every lane is idle, then exit
    data-factory run --lanes claude,codex
    data-factory status               # ticket board
    data-factory stats                # pass rate, tokens and cost per lane
    data-factory gate [all|test|...]  # the deterministic checks (0 tokens)
    data-factory bench A|B|C          # the experiment (uses your subscriptions; --dry-run does not)
    data-factory dashboard            # the results in the browser (Streamlit)
    data-factory app                  # the app: live lanes, tickets (Draft it), history
    data-factory demo --app           # the app over the demo's simulated lanes
    data-factory serve                # the engine for the desktop app (no page; prints a handshake)
    data-factory serve --demo         # the same over a fresh demo project with simulated lanes

`python -m tools.factory ...` works the same way.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path

from .config import enabled_lanes, load_config
from .engine import Dispatcher, read_runs
from .model import blockers, eligible_lanes, lane_may_take, ready_tickets
from .queues import make_queue
from .routing import describe, lane_records

APP_PORT = 8591


def _run_history(config: dict) -> list[dict]:
    return read_runs(Path(config["root"]))


def cmd_plan(config: dict) -> None:
    queue = make_queue(config)
    tickets = queue.tickets()
    by_key = {t.key: t for t in tickets}
    lanes = enabled_lanes(config)
    is_alone = config.get("queue") != "jira" and config.get("push_before_approval") is not True
    print(f"worker: {config.get('worker')}   lanes: {', '.join(lanes) or 'none enabled'}\n")
    for name, lane in lanes.items():
        pick = next(iter(ready_tickets(tickets, name, lane, lanes if is_alone else None)), None)
        print(f"  {name:8} -> {pick.key + ': ' + pick.summary if pick else 'nothing ready'}")
    print()
    for t in tickets:
        if t.status != "todo":
            continue
        reasons = sorted({r for name in (list(lanes) or [""]) for r in blockers(t, by_key, name, is_alone)})
        print(f"  {t.key:10} {'ready' if not reasons else 'blocked: ' + '; '.join(reasons)}")
        names = (eligible_lanes(t, by_key, lanes) if is_alone
                 else [name for name, lane in lanes.items() if lane_may_take(t, name, lane)])
        candidates = [name for name in names if not blockers(t, by_key, name, is_alone)]
        if config.get("routing") == "learned" and not t.lane and len(candidates) > 1:
            records = lane_records(_run_history(config), t.kind, t.difficulty)
            print(f"  {'':10} routing ({t.kind}, {t.difficulty}): {describe(candidates, records)}")


def cmd_status(config: dict) -> None:
    for t in make_queue(config).tickets():
        who = f"  ({t.claimed_by}/{t.claimed_lane})" if t.claimed_by else ""
        print(f"  {t.key:10} {t.status:12} {t.kind:6} {t.difficulty:7} {t.summary}{who}")


def _total_tokens(row: dict) -> int:
    return sum(row.get(field) or 0 for field in ("input_tokens", "cached_tokens", "cache_write_tokens",
                                                  "output_tokens"))


def _cost(rows: list[dict]) -> str:
    costs = [r["cost_usd"] for r in rows if r.get("cost_usd") is not None]
    if not costs:
        return "-"
    unknown = len(rows) - len(costs)
    return f"${sum(costs):.2f}" + (f" (+{unknown} unknown)" if unknown else "")


def cmd_stats(config: dict) -> None:
    rows = _run_history(config)
    if not rows:
        print("No runs recorded yet.")
        return
    by_lane: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_lane[row["lane"]].append(row)
    print(f"  {'lane':10} {'runs':>5} {'passed':>7} {'rate':>6} {'avg tries':>10} {'gate fails':>11} "
          f"{'quota hits':>11} {'tokens':>10}  cost")
    for lane, items in sorted(by_lane.items()):
        passed = sum(1 for r in items if r["outcome"] in ("review", "built"))
        quota = sum(1 for r in items if r["outcome"] == "quota")
        worked = [r for r in items if r["outcome"] != "quota"]
        rate = f"{passed / len(worked):.0%}" if worked else "-"
        tries = f"{sum(r['attempts'] for r in worked) / len(worked):.1f}" if worked else "-"
        gate_fails = sum(r.get("gate_failures") or 0 for r in items)
        tokens = sum(_total_tokens(r) for r in items)
        print(f"  {lane:10} {len(items):>5} {passed:>7} {rate:>6} {tries:>10} {gate_fails:>11} "
              f"{quota:>11} {tokens:>10,}  {_cost(items)}")


def cmd_demo(target: Path | None) -> None:
    from .demo import demo_config, run_demo

    project = run_demo(target)
    config = demo_config(project)
    print("\nTicket board:")
    cmd_status(config)
    print("\nPer lane (token counts and costs are simulated in the demo):")
    cmd_stats(config)
    print(f"\nEverything the factory did is in {project}")
    print("  git -C <that folder> log --all --oneline --graph   # one branch per ticket")
    print("  .factory/runs.jsonl                                 # one row per ticket run")
    print("\nTo use your own subscriptions: data-factory doctor (see README.md).")


def cmd_app(config: dict, port: int, should_open_browser: bool) -> None:
    from .app_ui.controller import Controller
    from .app_ui.server import serve

    controller = Controller(config)
    controller.prepare_settings()
    serve(controller, port, should_open_browser)


def cmd_demo_app(target: Path | None, port: int, should_open_browser: bool) -> None:
    """Part 1 of the demo runs first, so the app opens with a run history to route by."""
    import random

    from .app_ui.controller import Controller
    from .app_ui.server import serve
    from .demo import ROUTING_SEED, demo_config, run_demo

    project = run_demo(target, should_run_part_two=False)
    print("\nPart 1 is done. In the app: Tickets > New ticket, describe it, Draft it, Create, then Start.\n")
    serve(Controller(demo_config(project), rng=random.Random(ROUTING_SEED), is_demo=True), port, should_open_browser)


def cmd_serve(project: Path | None, is_demo: bool, port: int, origins: list[str],
              sessions: int | None = None, pace: float | None = None) -> None:
    """The desktop app's engine. Everything except the handshake line goes to stderr, so the
    desktop shell can read stdout without the demo's or the lanes' chatter in the way."""
    import os
    import random
    import sys
    import tempfile

    from .app_ui.controller import Controller
    from .app_ui.server import NoProject, serve_headless
    from .config import ROOT
    from .demo import ROUTING_SEED, demo_config, make_workspace
    from .projects import ProjectError, ProjectSwitcher, choose_at_start, remember_project

    handshake_out = sys.stdout
    sys.stdout = sys.stderr  # for the rest of this process
    switcher = None
    controller: Controller | NoProject
    if is_demo:
        if pace:  # the simulated agents think this long per attempt, so the scene can be watched
            os.environ["DF_SIM_THINKING_SECONDS"] = str(pace)
        parent = Path(tempfile.mkdtemp(prefix="workshop-demo-"))
        config = demo_config(make_workspace(parent))
        controller = Controller(config, rng=random.Random(ROUTING_SEED), is_demo=True)
    else:
        # A checkout may fall back to its own folder; the installed app has none, so it asks.
        fallback = None if getattr(sys, "frozen", False) else ROOT
        try:
            choice = choose_at_start(project, fallback)
        except ProjectError as error:
            raise SystemExit(f"Can't open {project}: {error}") from error
        if choice.project is None:
            controller = NoProject()
        else:
            remember_project(choice.project)
            controller = Controller(load_config(choice.project))
        current = controller
        switcher = ProjectSwitcher(choice.project, choice.notice, lambda: current.is_running)
    if sessions and isinstance(controller, Controller):  # several sessions per lane, for trying it
        for lane in (controller.config.get("lanes") or {}).values():
            lane["sessions"] = sessions
    exit_code = serve_headless(
        controller, port, tuple(origins), handshake_out=handshake_out, projects=switcher
    )
    if exit_code:
        raise SystemExit(exit_code)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--once", action="store_true")
    run.add_argument("--lanes", default="")
    sub.add_parser("plan")
    sub.add_parser("status")
    sub.add_parser("stats")
    sub.add_parser("doctor")
    setup = sub.add_parser("setup", help="set a project up from the command line, e.g. by your own AI")
    setup.add_argument("--project", type=Path, help="project folder (none: only say what this computer has)")
    for option, text in (("--check", "a command that checks the project, such as 'npm test'"),
                         ("--prepare", "a command a fresh copy needs first, such as 'npm ci'"),
                         ("--tests", "pattern for its test files, such as 'tests/*'"),
                         ("--protect", "pattern for files that change how the checks run"),
                         ("--use", "an AI to turn on, such as claude")):
        setup.add_argument(option, action="append", default=[], help=f"{text} (can be repeated)")
    demo = sub.add_parser("demo", help="simulated lanes on a throwaway copy; no subscription needed")
    demo.add_argument("--dir", type=Path, default=None, help="empty folder to build the demo in")
    demo.add_argument("--app", action="store_true", help="open the app over the demo")
    app = sub.add_parser("app", help="the app in your browser (local only)")
    app.add_argument("--project", type=Path, help="project folder containing factory.yaml")
    for command in (demo, app):
        command.add_argument("--port", type=int, default=APP_PORT)
        command.add_argument("--no-browser", action="store_true", help="print the address only")
    bench = sub.add_parser("bench", help="run one experiment condition and score it with the hidden tests")
    bench.add_argument("condition", choices=["A", "B", "C"])
    bench.add_argument("--dry-run", action="store_true", help="simulated agents: no subscription, no tokens")
    sub.add_parser("dashboard", help="open the results dashboard in your browser")
    serve_parser = sub.add_parser("serve", help="the engine for the desktop app")
    serve_parser.add_argument("--project", type=Path, default=None,
                              help="project folder (default: the last one opened, else ask)")
    serve_parser.add_argument("--demo", action="store_true", help="a fresh demo project instead")
    serve_parser.add_argument("--port", type=int, default=0, help="0 picks a free port")
    serve_parser.add_argument("--allow-origin", action="append", default=[],
                              help="another page origin to accept, e.g. the dev server's")
    serve_parser.add_argument("--sessions", type=int, default=None,
                              help="run this many sessions of every lane (for trying it out)")
    serve_parser.add_argument("--pace", type=float, default=None,
                              help="with --demo: seconds each simulated attempt takes (default 1)")
    gate = sub.add_parser("gate", add_help=False)
    gate.add_argument("gate_args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.command == "doctor":
        from tools import doctor
        raise SystemExit(doctor.main())
    if args.command == "setup":
        import sys

        from .setup_command import run as run_setup

        if hasattr(sys.stdout, "reconfigure"):  # a check may print what a Windows console can't show
            sys.stdout.reconfigure(errors="replace")
        raise SystemExit(run_setup(args.project, args.check, args.prepare, args.tests, args.protect, args.use))
    if args.command == "gate":
        from tools import gate as gate_module
        raise SystemExit(gate_module.main(args.gate_args))
    if args.command == "dashboard":
        import subprocess
        import sys

        from .config import ROOT

        dashboard = ROOT / "analytics" / "dashboard.py"
        # Light theme: the chart colours are validated against a light surface.
        raise SystemExit(subprocess.call([sys.executable, "-m", "streamlit", "run", str(dashboard),
                                          "--theme.base", "light", "--browser.gatherUsageStats", "false"]))
    if args.command == "bench":
        from .bench import run_condition

        run_condition(args.condition, is_dry_run=args.dry_run)
        return
    if args.command == "serve":
        cmd_serve(args.project, args.demo, args.port, args.allow_origin, args.sessions, args.pace)
        return
    if args.command == "demo":
        if args.app:
            cmd_demo_app(args.dir, args.port, not args.no_browser)
        else:
            cmd_demo(args.dir)
        return
    if args.command == "app":
        if args.project and not (args.project / "factory.yaml").is_file():
            parser.error("Choose a project folder containing factory.yaml")
        config = load_config(args.project.resolve()) if args.project else load_config()
        cmd_app(config, args.port, not args.no_browser)
        return
    config = load_config()
    if args.command == "run":
        only = [n.strip() for n in args.lanes.split(",") if n.strip()]
        Dispatcher(config, make_queue(config)).run(once=args.once, only=only or None)
    else:
        {"plan": cmd_plan, "status": cmd_status, "stats": cmd_stats}[args.command](config)


if __name__ == "__main__":
    main()
