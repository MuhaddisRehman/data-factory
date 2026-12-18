"""Loads factory.yaml (shared, committed) merged with lanes.local.yaml (per person, gitignored)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
# Never copied into a demo, bench or test project: the desktop app's packages and build output
# (gigabytes, and nothing an agent needs).
BUILD_OUTPUT = ("node_modules", "target", "dist")
SHARED_FILE = "factory.yaml"
LOCAL_FILE = "lanes.local.yaml"

# Used when factory.yaml has no `stack` block. The real profile lives in factory.yaml.
DEFAULT_STACK: dict[str, Any] = {
    "name": "python",
    "source_dir": "app/",
    "tests_dir": "tests/",
    "error_markers": ["Traceback (most recent call last)"],
    "checks": [],
    "protected": [],  # files that change how the checks run, e.g. test and lint settings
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


LANE_INDENT = "  "       # a lane's name under `lanes:` in lanes.local.yaml
SETTING_INDENT = "    "   # a lane's own settings


def _is_top_level(line: str) -> bool:
    return bool(line.strip()) and not line.startswith(" ")


def _ends_lane(line: str) -> bool:
    """A line that starts the next lane: indented like a lane name, and not a comment."""
    is_comment = line.lstrip().startswith("#")
    return bool(line.strip()) and not line.startswith(SETTING_INDENT) and not is_comment


def save_lane_enabled(root: Path, lane_name: str, is_enabled: bool) -> None:
    """Writes `enabled:` for one lane into lanes.local.yaml, so an on/off switch survives a restart.

    Edits only that line (or adds it), keeping the person's comments and every other setting.
    """
    path = root / LOCAL_FILE
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    enabled_line = f"{SETTING_INDENT}enabled: {'true' if is_enabled else 'false'}"
    lane_line = f"{LANE_INDENT}{lane_name}:"
    lanes_start = next((i for i, line in enumerate(lines) if line.rstrip() == "lanes:"), None)
    if lanes_start is None:
        lines += ["", "lanes:", lane_line, enabled_line]
    else:
        lanes_end = next(
            (i for i in range(lanes_start + 1, len(lines)) if _is_top_level(lines[i])), len(lines)
        )
        lane_start = next(
            (i for i in range(lanes_start + 1, lanes_end) if lines[i].rstrip() == lane_line), None
        )
        if lane_start is None:
            lines[lanes_end:lanes_end] = [lane_line, enabled_line]
        else:
            lane_end = next(
                (i for i in range(lane_start + 1, lanes_end) if _ends_lane(lines[i])), lanes_end
            )
            enabled_at = next(
                (i for i in range(lane_start + 1, lane_end)
                 if lines[i].strip().startswith("enabled:")),
                None,
            )
            if enabled_at is None:
                lines.insert(lane_start + 1, enabled_line)
            else:
                lines[enabled_at] = enabled_line
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def save_setting(root: Path, key: str, value: str) -> None:
    """Writes one top-level text setting into lanes.local.yaml, keeping every other line."""
    path = root / LOCAL_FILE
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    setting_line = f"{key}: {json.dumps(value)}"
    found_at = next((i for i, line in enumerate(lines) if line.startswith(f"{key}:")), None)
    if found_at is not None:
        lines[found_at] = setting_line
    else:
        lanes_at = next((i for i, line in enumerate(lines) if line.rstrip() == "lanes:"), None)
        if lanes_at is None:
            lines.append(setting_line)
        else:  # above the comment that belongs to `lanes:`
            while lanes_at > 0 and lines[lanes_at - 1].startswith("#"):
                lanes_at -= 1
            lines[lanes_at:lanes_at] = [setting_line, ""]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def stack_profile(config: dict[str, Any]) -> dict[str, Any]:
    """The project's stack: where code and tests live and which checks the gate runs."""
    profile = _merge(DEFAULT_STACK, config.get("stack") or {})
    for key in ("source_dir", "tests_dir"):
        profile[key] = profile[key].rstrip("/") + "/"
    return profile


def enabled_lanes(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {name: lane for name, lane in (config.get("lanes") or {}).items() if lane.get("enabled")}
