"""Loads factory.yaml (shared, committed) merged with lanes.local.yaml (per person, gitignored)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
SHARED_FILE = "factory.yaml"
LOCAL_FILE = "lanes.local.yaml"

# Used when factory.yaml has no `stack` block. The real profile lives in factory.yaml.
DEFAULT_STACK: dict[str, Any] = {
    "name": "python",
    "source_dir": "app/",
    "tests_dir": "tests/",
    "error_markers": ["Traceback (most recent call last)"],
    "checks": [],
}


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(root: Path = ROOT) -> dict[str, Any]:
    shared = yaml.safe_load((root / SHARED_FILE).read_text(encoding="utf-8")) or {}
    local_path = root / LOCAL_FILE
    local = (yaml.safe_load(local_path.read_text(encoding="utf-8")) or {}) if local_path.exists() else {}
    # The stack profile defines how agents are graded, so a personal file may not change it.
    local.pop("stack", None)
    config = _merge(shared, local)
    config["root"] = str(root)
    return config


def stack_profile(config: dict[str, Any]) -> dict[str, Any]:
    """The project's stack: where code and tests live and which checks the gate runs."""
    profile = _merge(DEFAULT_STACK, config.get("stack") or {})
    for key in ("source_dir", "tests_dir"):
        profile[key] = profile[key].rstrip("/") + "/"
    return profile


def enabled_lanes(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {name: lane for name, lane in (config.get("lanes") or {}).items() if lane.get("enabled")}
