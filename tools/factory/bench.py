"""`data-factory bench A|B|C`: the experiment. Same goal, same start, same judge; only the setup changes.

    A  one agent, one session: Claude gets the whole goal as one prompt, no factory, no retry.
    B  the factory with one vendor: the tickets on two Claude lanes (tests by the other lane).
    C  the factory with two vendors: the tickets on a Claude lane and a Codex lane.

The goal is demo/tickets.yaml; condition A's prompt is generated from those same tickets, so every
condition is asked for exactly the same thing. The judge is bench/hidden_tests/, written before any
run and never copied into a workspace (neither are the demo's prepared solutions). After a run the
finished branches are merged and the hidden tests run on the result. One row per run goes to
data/bench/results.jsonl, and the run's per-ticket log to data/bench/runs/<run id>.jsonl.

--dry-run swaps the AI CLIs for demo/sim_agent.py: no subscription, no tokens. It exists to test
this pipeline; dry-run rows are written to a separate file and marked `dry_run: true`.
"""

from __future__ import annotations

import json
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ElementTree
from pathlib import Path
from typing import Any

import yaml

from .config import BUILD_OUTPUT, ROOT, load_config, stack_profile
from .engine import Dispatcher, run_cmd
from .queues import YamlQueue, now_iso
from .usage import Usage, lane_usage

CONDITIONS = ("A", "B", "C")
TICKETS_FILE = ROOT / "demo" / "tickets.yaml"
HIDDEN_TESTS = ROOT / "bench" / "hidden_tests"
SIM_AGENT = ROOT / "demo" / "sim_agent.py"
RESULTS_DIR = ROOT / "data" / "bench"
# Never visible to an agent: the judge, the prepared answers, earlier results, the ticket queue.
COPY_IGNORE = shutil.ignore_patterns(
    ".git", ".factory", "__pycache__", ".venv", "*_cache", "lanes.local.yaml", "tickets.yaml*",
    "bench", "solutions", "data", "docs", *BUILD_OUTPUT,
)
# Pinned so every condition uses the same models; Codex does not print its model name otherwise.
BENCH_MODELS = {"claude": "claude-opus-5-5", "codex": "gpt-6-luna"}
LANE_TIMEOUT_MINUTES = 15
MAX_ROUNDS = 6
JUDGE_TIMEOUT_SECONDS = 300


def _git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def load_tickets() -> list[dict[str, Any]]:
    """The benchmark tickets: the demo tickets without their lane pins, so lanes compete for them."""
    tickets = yaml.safe_load(TICKETS_FILE.read_text(encoding="utf-8"))["tickets"]
    return [{key: value for key, value in ticket.items() if key != "lane"} for ticket in tickets]


def goal_prompt(tickets: list[dict[str, Any]]) -> str:
    """Condition A's single prompt, built from the same tickets the factory gets."""
    lines = ["Build all of the following in this repository, following AGENTS.md.",
             "Write the code and the tests. Before finishing, run: python tools/gate.py all", ""]
    for ticket in tickets:
        lines.append(f"## {ticket['key']} ({ticket.get('kind', 'impl')}): {ticket['summary']}")
        lines += [f"- file: {name}" for name in ticket.get("files", [])]
        lines += [f"- {item}" for item in ticket.get("acceptance", [])]
        lines.append("")
    return "\n".join(lines)


def make_workspace(parent: Path, tickets: list[dict[str, Any]]) -> Path:
    project = parent / "project"
    shutil.copytree(ROOT, project, ignore=COPY_IGNORE)
    (project / "tickets.yaml").write_text(yaml.safe_dump({"tickets": tickets}, sort_keys=False),
                                          encoding="utf-8")
    for args in (["init", "-q", "-b", "main"], ["config", "user.name", "data-factory bench"],
                 ["config", "user.email", "bench@localhost"], ["add", "-A"],
                 ["commit", "-q", "-m", "bench: starting point"]):
        _git(args, project)
    return project


def lane_settings(condition: str, is_dry_run: bool) -> dict[str, dict[str, Any]]:
    """The lanes for B or C, taken from factory.yaml so the commands match real use."""
    configured = load_config(ROOT)["lanes"]
    base = {"enabled": True, "takes": ["easy", "medium", "hard"], "timeout_minutes": LANE_TIMEOUT_MINUTES}

    def lane(vendor: str) -> dict[str, Any]:
        real = configured[vendor]
        settings = {**base, "command": real["command"], "usage_format": real.get("usage_format"),
                    "limit_patterns": real.get("limit_patterns", []),
                    "cooldown_minutes": real.get("cooldown_minutes", 60), "prices": real.get("prices")}
        if is_dry_run:
            settings["command"] = [sys.executable, str(SIM_AGENT), vendor]
        else:  # the model flag goes just before the prompt: both CLIs accept it there
            flag = "--model" if vendor == "claude" else "-m"
            prompt_at = settings["command"].index("{prompt}")
            settings["command"] = (settings["command"][:prompt_at] + [flag, BENCH_MODELS[vendor]]
                                   + settings["command"][prompt_at:])
        return settings

    second = "claude" if condition == "B" else "codex"
    return {"claude": lane("claude"), f"{second}-2" if condition == "B" else second: lane(second)}


def run_factory(project: Path, condition: str, is_dry_run: bool) -> list[dict[str, Any]]:
    config = load_config(project)
    config.update({"worker": f"bench-{condition}", "queue": "yaml", "yaml_queue_path": "tickets.yaml",
                   "worktrees_dir": "../worktrees", "max_open_agent_prs": 0,
                   "lanes": lane_settings(condition, is_dry_run)})
    queue = YamlQueue(project / "tickets.yaml")
    dispatcher = Dispatcher(config, queue, claim_jitter=0)
    for _ in range(MAX_ROUNDS):
        if not any(ticket.status == "todo" for ticket in queue.tickets()):
            break
        dispatcher.run(once=True)
    for ticket in queue.tickets():  # finished work becomes main, as merging the PRs would
        if ticket.status in ("review", "built") and ticket.branch:
            _git(["merge", "-q", "--no-edit", ticket.branch], project)
    log = project / ".factory" / "runs.jsonl"
    rows = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    for row in rows:  # codex prints no model name; the pinned one is the truth
        if not row.get("model") and row["lane"].startswith("codex") and not is_dry_run:
            row["model"] = BENCH_MODELS["codex"]
    return rows


def run_single_agent(project: Path, tickets: list[dict[str, Any]], is_dry_run: bool) -> list[dict[str, Any]]:
    """Condition A: one session with the whole goal. No factory, no gate feedback, no retry."""
    started = time.monotonic()
    lane = lane_settings("C", is_dry_run)["claude"]
    if is_dry_run:  # the simulated agent works one ticket at a time; give it each in turn
        usage: Usage | None = None
        for ticket in tickets:
            task = project / ".factory" / "task.md"
            task.parent.mkdir(exist_ok=True)
            task.write_text(f"# Ticket {ticket['key']}: {ticket['summary']}\n", encoding="utf-8")
            code, output = run_cmd(lane["command"], project, LANE_TIMEOUT_MINUTES * 60)
            this_run = lane_usage(output, lane)
            usage = this_run if usage is None else usage + this_run
        shutil.rmtree(project / ".factory", ignore_errors=True)
    else:
        command = [part.replace("{prompt}", goal_prompt(tickets)) for part in lane["command"]]
        code, output = run_cmd(command, project, LANE_TIMEOUT_MINUTES * 60)
        usage = lane_usage(output, lane)
    for fix in stack_profile(load_config(project))["checks"]:  # same free formatting as the factory
        if fix.get("fix"):
            run_cmd([sys.executable if part == "{python}" else part for part in shlex.split(fix["fix"])],
                    project, 300)
    _git(["add", "-A"], project)
    _git(["commit", "-q", "-m", "condition A: single agent"], project)
    gate_code, _ = run_cmd([sys.executable, "tools/gate.py", "all", "--base", "main"], project, 900)
    return [{"lane": "claude", "ticket": "ALL", "attempts": 1, "exit_code": code,
             "outcome": "passed" if gate_code == 0 else "gates_failed", "gate_failures": int(gate_code != 0),
             "seconds": round(time.monotonic() - started), **(usage or Usage()).as_record()}]


def judge(project: Path) -> tuple[int, int]:
    """Hidden tests passed and total, run on the project's final code."""
    target = project / "hidden_tests"
    shutil.copytree(HIDDEN_TESTS, target)
    report = project / "hidden-report.xml"
    run_cmd([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(target),
             f"--junitxml={report}"], project, JUDGE_TIMEOUT_SECONDS)
    total = _count_tests(HIDDEN_TESTS)
    if not report.exists():
        return 0, total
    suite = ElementTree.parse(report).getroot()
    suite = suite.find("testsuite") if suite.tag == "testsuites" else suite
    failed = sum(int(suite.get(kind, 0)) for kind in ("failures", "errors", "skipped"))
    ran = int(suite.get("tests", 0))
    # An import error (missing module) collects zero tests: every hidden test counts as failed.
    return max(ran - failed, 0), total


def _count_tests(folder: Path) -> int:
    return sum(text.count("\ndef test_") for text in
               (path.read_text(encoding="utf-8") for path in folder.glob("test_*.py")))


def summarise(condition: str, rows: list[dict[str, Any]], passed: int, total: int, seconds: int,
              run_id: str, is_dry_run: bool) -> dict[str, Any]:
    def total_of(field: str, vendor: str | None = None) -> int:
        return sum(r.get(field) or 0 for r in rows if vendor is None or r["lane"].startswith(vendor))

    costs = [r.get("cost_usd") for r in rows]
    summary: dict[str, Any] = {
        "run_id": run_id, "condition": condition, "at": now_iso(), "dry_run": is_dry_run,
        "hidden_passed": passed, "hidden_total": total, "seconds": seconds,
        "ticket_runs": len(rows), "attempts": total_of("attempts"),
        "gate_failures": total_of("gate_failures"),
        "outcomes": sorted(str(r.get("outcome")) for r in rows),
        "models": sorted({r["model"] for r in rows if r.get("model")}),
        "cost_usd": round(sum(c for c in costs if c is not None), 6) if any(c is not None for c in costs) else None,
        "runs_without_cost": sum(1 for c in costs if c is None),
    }
    for vendor in ("claude", "codex"):
        for field in ("input_tokens", "cached_tokens", "cache_write_tokens", "output_tokens"):
            summary[f"{vendor}_{field}"] = total_of(field, vendor)
    return summary


def run_condition(condition: str, is_dry_run: bool = False, results_dir: Path = RESULTS_DIR) -> dict[str, Any]:
    if condition not in CONDITIONS:
        raise SystemExit(f"condition must be one of {', '.join(CONDITIONS)}")
    run_id = f"{time.strftime('%Y%m%d-%H%M%S')}-{condition}" + ("-dry" if is_dry_run else "")
    parent = Path(tempfile.mkdtemp(prefix=f"data-factory-bench-{condition}-"))
    tickets = load_tickets()
    project = make_workspace(parent, tickets)
    print(f"Condition {condition}{' (dry run)' if is_dry_run else ''}: workspace {project}\n")
    started = time.monotonic()
    rows = (run_single_agent(project, tickets, is_dry_run) if condition == "A"
            else run_factory(project, condition, is_dry_run))
    seconds = round(time.monotonic() - started)
    passed, total = judge(project)
    summary = summarise(condition, rows, passed, total, seconds, run_id, is_dry_run)
    summary["workspace"] = str(project)  # kept for inspection: branches, worktrees, the agent's files
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "runs").mkdir(exist_ok=True)
    (results_dir / "runs" / f"{run_id}.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    results_file = results_dir / ("results-dry.jsonl" if is_dry_run else "results.jsonl")
    with results_file.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(summary) + "\n")
    print(f"\nHidden tests passed: {passed}/{total}   time: {seconds}s   cost: {summary['cost_usd']}")
    print(f"Logged to {results_file.relative_to(ROOT) if results_file.is_relative_to(ROOT) else results_file}")
    return summary
