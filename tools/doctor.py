#!/usr/bin/env python3
"""One-time setup check for each person. Safe to re-run.

    python tools/doctor.py

Creates lanes.local.yaml (your personal, gitignored settings) if it does not exist,
then checks every tool the factory needs and prints what to fix.
"""
from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCAL = ROOT / "lanes.local.yaml"

LOCAL_TEMPLATE = """# Your personal settings. Gitignored: never committed, never shared.
# Anything here overrides factory.yaml (except `stack`, which only factory.yaml sets).

worker: "{worker}"

# "yaml" to work solo from tickets.yaml; "jira" once a second person joins (see docs/TEAM.md).
queue: yaml

# Turn on the lanes you have subscriptions or hardware for.
lanes:
  claude:
    enabled: false
  gemini:
    enabled: false
  codex:
    enabled: false
  antigravity:
    enabled: false
  local:
    enabled: false
"""


def check(label: str, ok: bool, fix: str = "") -> bool:
    print(f"  [{'ok' if ok else '!!'}] {label}" + ("" if ok else f"\n       -> {fix}"))
    return ok


def version_of(cmd: list[str]) -> str:
    exe = shutil.which(cmd[0]) or cmd[0]
    try:
        out = subprocess.run([exe] + cmd[1:], capture_output=True, text=True, timeout=30)
        return (out.stdout or out.stderr).strip().splitlines()[0] if (out.stdout or out.stderr).strip() else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def main() -> int:
    print("Factory doctor\n")
    if not LOCAL.exists():
        name = version_of(["git", "config", "user.name"]) or "my-machine"
        LOCAL.write_text(LOCAL_TEMPLATE.format(worker=name), encoding="utf-8")
        print(f"Created {LOCAL.name}. Edit it: enable your lanes, then re-run this.\n")

    sys.path.insert(0, str(ROOT))
    from tools.factory.config import enabled_lanes, load_config, stack_profile

    config = load_config(ROOT)
    problems = 0

    print("Basics")
    problems += not check(f"Python {sys.version.split()[0]}", sys.version_info >= (3, 10), "Install Python 3.10+")
    problems += not check("git", bool(shutil.which("git")), "Install Git: https://git-scm.com")
    have_yaml = importlib.util.find_spec("yaml") is not None
    problems += not check("PyYAML", have_yaml, "uv sync   (installs the project and dev dependencies)")
    hook = (ROOT / ".git" / "hooks" / "pre-commit").exists()
    check("pre-commit hook installed", hook, "uv run pre-commit install   (runs gates on every commit)")
    check("GitHub CLI (gh) for PRs", bool(shutil.which("gh")), "Optional: https://cli.github.com, then: gh auth login")

    profile = stack_profile(config)
    print(f"\nStack: {profile['name']} (checks from factory.yaml)")
    for gate_check in profile["checks"]:
        run = [str(part) for part in gate_check["run"]]
        if run[0] == "{python}" and len(run) > 2 and run[1] == "-m":
            module = run[2]
            problems += not check(f"{gate_check['name']}: python -m {module}",
                                  importlib.util.find_spec(module.split(".")[0]) is not None,
                                  f"Install {module.split('.')[0]}: uv sync")
        elif run[0] != "{python}":
            problems += not check(f"{gate_check['name']}: {run[0]}", bool(shutil.which(run[0])),
                                  f"Install {run[0]} and put it on PATH")

    print("\nLanes on this machine")
    lanes = enabled_lanes(config)
    if not lanes:
        check("at least one lane enabled", False, "Set enabled: true for your lanes in lanes.local.yaml")
        problems += 1
    for name, lane in lanes.items():
        exe = lane["command"][0]
        if lane.get("isolation") == "docker":
            image = str((lane.get("docker") or {}).get("image", "factory-lane"))
            has_image = bool(shutil.which("docker")) and subprocess.run(
                ["docker", "image", "inspect", image], capture_output=True).returncode == 0
            problems += not check(f"{name}: {exe} in docker image {image}", has_image,
                                  "Start Docker Desktop, then: docker build -t factory-lane -f docker/Dockerfile .  (docs/DOCKER.md)")
        else:
            problems += not check(f"{name}: {exe}", bool(shutil.which(exe)), f"Install the {exe} CLI and log in once")
    if "local" in lanes:
        check("ollama", bool(shutil.which("ollama")), "Install Ollama; for an AMD RX 6000 GPU see docs/TEAM.md")

    print("\nQueue")
    if config.get("queue") == "jira":
        import os

        has = bool(os.environ.get("JIRA_EMAIL") and os.environ.get("JIRA_API_TOKEN"))
        problems += not check("JIRA_EMAIL and JIRA_API_TOKEN env vars", has,
                              "Create a token at id.atlassian.com > Security > API tokens")
    else:
        check(f"solo queue: {config.get('yaml_queue_path', 'tickets.yaml')}", True)

    print("\n" + ("All set. Try: data-factory gate all, then data-factory plan"
                  if not problems else f"{problems} thing(s) to fix above."))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
