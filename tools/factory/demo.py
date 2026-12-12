"""`data-factory demo`: the whole factory on a throwaway copy, with simulated lanes.

Nothing is faked except the agents. The real dispatcher claims tickets, makes git worktrees,
runs the real gates (ruff, pytest, smoke, protect), sends a failure back for a retry, and logs
every run to .factory/runs.jsonl. The two lanes run demo/sim_agent.py instead of Claude or Codex,
so the demo needs no subscription and spends no tokens. It never touches this repository: it
works on a copy in a new folder and prints where that folder is.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from .config import ROOT, load_config
from .engine import Dispatcher
from .queues import YamlQueue

COPY_IGNORE = shutil.ignore_patterns(
    ".git", ".factory", "__pycache__", ".venv", "*_cache", "lanes.local.yaml", "tickets.yaml*"
)
MAX_ROUNDS = 6  # each round runs every lane until it is idle; covering tests tickets need a 2nd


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
    sim_lane = {"enabled": True, "takes": ["easy", "medium", "hard"], "cooldown_minutes": 1,
                "limit_patterns": ["usage limit"], "timeout_minutes": 5}
    config.update({
        "worker": "demo", "queue": "yaml", "yaml_queue_path": "tickets.yaml",
        "worktrees_dir": "../worktrees", "max_open_agent_prs": 0, "poll_seconds": 1,
        "lanes": {
            "sim-claude": {**sim_lane, "command": [sys.executable, agent, "claude"],
                           "usage_format": "claude-json"},
            "sim-codex": {**sim_lane, "command": [sys.executable, agent, "codex"],
                          "usage_format": "codex-jsonl"},
        },
    })
    return config


def run_demo(target: Path | None = None) -> Path:
    """Runs the demo and returns the project folder it built."""
    parent = Path(tempfile.mkdtemp(prefix="data-factory-demo-")) if target is None else target
    parent.mkdir(parents=True, exist_ok=True)
    if (parent / "project").exists():
        raise SystemExit(f"{parent / 'project'} already exists; pick an empty folder with --dir")
    print(f"Building a throwaway copy in {parent}\n")
    project = make_workspace(parent)
    config = demo_config(project)
    queue = YamlQueue(project / "tickets.yaml")
    dispatcher = Dispatcher(config, queue, claim_jitter=0)
    for _ in range(MAX_ROUNDS):
        if not any(ticket.status == "todo" for ticket in queue.tickets()):
            break
        dispatcher.run(once=True)
    return project
