"""`data-factory demo`: the whole factory on a throwaway copy, with simulated lanes.

Nothing is faked except the agents. The real dispatcher claims tickets, makes git worktrees,
runs the real gates (ruff, pytest, smoke, protect), sends a failure back for a retry, and logs
every run to .factory/runs.jsonl. The two lanes run demo/sim_agent.py instead of Claude or Codex,
so the demo needs no subscription and spends no tokens. It never touches this repository: it
works on a copy in a new folder and prints where that folder is.

It runs in two parts. Part 1: four tickets, each pinned to a lane. Part 2: two new tickets with no
lane, which learned routing hands out using the runs part 1 just logged (tools/factory/routing.py).
In part 2 the first lane hits a (simulated) usage limit halfway through, and the other lane
continues its unfinished file instead of starting over.
"""

from __future__ import annotations

import random
import shutil
import time
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import yaml

from .config import BUILD_OUTPUT, ROOT, load_config
from .engine import Dispatcher
from .queues import YamlQueue

COPY_IGNORE = shutil.ignore_patterns(
    ".git", ".factory", "__pycache__", ".venv", "*_cache", "lanes.local.yaml", "tickets.yaml*",
    *BUILD_OUTPUT,
)
MAX_ROUNDS = 6  # each round runs every lane until it is idle; covering tests tickets need a 2nd
ROUTING_SEED = 591  # fixed, so the demo routes the same way every time it is shown
# Simulated per-million-token prices for sim-codex, which (like the real Codex CLI) prints no cost:
# the factory estimates its cost from these, so both lanes have a cost to route by.
SIMULATED_CODEX_PRICES = {"input": 0.10, "cached_input": 0.01, "cache_write": 0.0, "output": 0.50}
LEARNED_TICKETS = "tickets-learned.yaml"
COOLDOWN_MINUTES = 0.05  # a lane that hits the simulated limit rests 3 seconds, not an hour


def _git(args: list[str], cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def make_workspace(parent: Path) -> Path:
    """A git repo holding a copy of this project plus the demo tickets, ready for the factory."""
    project = parent / "project"
    shutil.copytree(ROOT, project, ignore=COPY_IGNORE)
    shutil.copyfile(ROOT / "demo" / "tickets.yaml", project / "tickets.yaml")
    for args in (
        ["init", "-q", "-b", "main"],
        ["config", "user.name", "data-factory demo"],
        ["config", "user.email", "demo@localhost"],
        ["add", "-A"],
        ["commit", "-q", "-m", "demo: starting point"],
    ):
        _git(args, project)
    return project


def demo_config(project: Path) -> dict[str, Any]:
    """The project's own factory.yaml with the real lanes swapped for two simulated ones."""
    config = load_config(project)
    agent = str(project / "demo" / "sim_agent.py")
    sim_lane = {"enabled": True, "takes": ["easy", "medium", "hard"], "cooldown_minutes": COOLDOWN_MINUTES,
                "limit_patterns": ["usage limit"], "timeout_minutes": 5}
    config.update({
        "worker": "demo", "queue": "yaml", "yaml_queue_path": "tickets.yaml",
        "worktrees_dir": "../worktrees", "max_open_agent_prs": 0, "poll_seconds": 1,
        "routing": "learned",
        "lanes": {
            "sim-claude": {**sim_lane, "command": [sys.executable, agent, "claude"],
                           "usage_format": "claude-json"},
            "sim-codex": {**sim_lane, "command": [sys.executable, agent, "codex"],
                          "usage_format": "codex-jsonl", "prices": SIMULATED_CODEX_PRICES},
        },
    })
    return config


def run_demo(target: Path | None = None, should_run_part_two: bool = True) -> Path:
    """Runs the demo and returns the project folder it built. Without part two, the app takes over
    from there (`data-factory demo --app`): you draft DEMO-5 yourself and press Start."""
    parent = Path(tempfile.mkdtemp(prefix="data-factory-demo-")) if target is None else target
    parent.mkdir(parents=True, exist_ok=True)
    if (parent / "project").exists():
        raise SystemExit(f"{parent / 'project'} already exists; pick an empty folder with --dir")
    print(f"Building a throwaway copy in {parent}\n")
    project = make_workspace(parent)
    config = demo_config(project)
    queue = YamlQueue(project / "tickets.yaml")
    dispatcher = Dispatcher(config, queue, claim_jitter=0, rng=random.Random(ROUTING_SEED))
    print("Part 1: four tickets, each assigned to a lane\n")
    _run_until_done(dispatcher, queue)
    if not should_run_part_two:
        return project
    learned = yaml.safe_load((project / "demo" / LEARNED_TICKETS).read_text(encoding="utf-8"))
    queue.add(learned["tickets"])
    print("\nPart 2: two new tickets with no lane. Learned routing picks a lane from the runs above;"
          "\nthat lane hits its usage limit halfway, and the other one takes over its unfinished file\n")
    _run_until_done(dispatcher, queue)
    return project


def _run_until_done(dispatcher: Dispatcher, queue: YamlQueue) -> None:
    for _ in range(MAX_ROUNDS):
        if not any(ticket.status == "todo" for ticket in queue.tickets()):
            break
        runs_before = len(dispatcher._run_history())
        dispatcher.run(once=True)
        if len(dispatcher._run_history()) == runs_before:
            _wait_for_resting_lanes(dispatcher)


def _wait_for_resting_lanes(dispatcher: Dispatcher) -> None:
    """A round did nothing: the tickets left are ones only a resting lane may take (tests by a
    different lane than the one that built them). Wait until that lane may work again."""
    rest = max(dispatcher.cooldown_until.values(), default=0.0) - time.monotonic()
    if rest > 0:
        time.sleep(rest)
