"""Loads factory.yaml (shared, committed) merged with lanes.local.yaml (per person, gitignored)."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
# Never copied into a demo, bench or test project: the desktop app's packages and build output
# (gigabytes, and nothing an agent needs).
BUILD_OUTPUT = ("node_modules", "target", "dist", "dist-engine")
SHARED_FILE = "factory.yaml"
LOCAL_FILE = "lanes.local.yaml"

# The project's contract with Handoff: how to set it up, check it and try it, and which files are its
# tests and its check settings. Used when factory.yaml has no `contract` block.
DEFAULT_CONTRACT: dict[str, Any] = {
    "name": "",
    "setup": [],  # commands that install what the checks need
    "checks": [],  # [{name, run: [program, args...], fix: "optional command", timeout: seconds}]
    "try": [],  # a command that starts the project so a person can try it
    "tests": ["tests/*"],  # patterns: only a tests ticket may edit these
    "check_settings": [],  # patterns: files that change how the checks run; no agent may edit them
    "error_markers": [],  # lines that mean a check failed even when it exits 0
}
RETIRED_PLACEHOLDER = "{python}"
APP_FOLDER_NAME = "Handoff"
HOME_VARIABLE = "HANDOFF_HOME"  # points the settings folder elsewhere, for tests or a portable copy
SET_UP_FOLDER = "projects"  # under the settings folder: the settings of projects set up in the app


class ContractError(ValueError):
    """factory.yaml describes the project's checks in a way Handoff cannot use."""


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def settings_folder() -> Path:
    """Where Handoff keeps its own files: AppData on Windows, Application Support on macOS,
    the XDG config folder elsewhere."""
    override = os.environ.get(HOME_VARIABLE)
    if override:
        return Path(override)
    if sys.platform == "win32":
        app_data = os.environ.get("APPDATA")
        base = Path(app_data) if app_data else Path.home() / "AppData" / "Roaming"
        return base / APP_FOLDER_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_FOLDER_NAME
    config_home = os.environ.get("XDG_CONFIG_HOME")
    base = Path(config_home) if config_home else Path.home() / ".config"
    return base / APP_FOLDER_NAME.lower()


def set_up_settings_file(root: Path) -> Path:
    """Where Handoff keeps the settings of a project that was set up in the app, so that nothing is
    added to the project itself. One folder per project, named from its full path."""
    key = os.path.normcase(str(root.resolve()))
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return settings_folder() / SET_UP_FOLDER / digest / SHARED_FILE


def settings_file(root: Path) -> Path | None:
    """The project's settings: its factory.yaml, else the one Handoff keeps for it, else None."""
    for candidate in (root / SHARED_FILE, set_up_settings_file(root)):
        if candidate.is_file():
            return candidate
    return None


def load_config(root: Path = ROOT) -> dict[str, Any]:
    path = settings_file(root) or root / SHARED_FILE  # a missing file fails here, saying which
    shared = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    local_path = root / LOCAL_FILE
    local = (yaml.safe_load(local_path.read_text(encoding="utf-8")) or {}) if local_path.exists() else {}
    # The contract defines how agents are graded, so a personal file may not change it.
    local.pop("contract", None)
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


def _commands(contract: dict[str, Any]) -> list[str]:
    """Every command text in the contract, for the checks that read them."""
    texts = [str(part) for command in contract["setup"] for part in _as_list(command)]
    texts += [str(part) for part in _as_list(contract["try"])]
    for check in contract["checks"]:
        texts += [str(part) for part in _as_list(check.get("run"))] + [str(check.get("fix") or "")]
    return texts


def _as_list(value: Any) -> list[Any]:
    if value in (None, ""):
        return []
    return list(value) if isinstance(value, (list, tuple)) else [value]


def project_contract(config: dict[str, Any]) -> dict[str, Any]:
    """The project's contract from factory.yaml, checked so a mistake fails here with a clear message
    instead of in the middle of a ticket."""
    if config.get("stack"):
        raise ContractError(
            "factory.yaml has a `stack:` block, which Handoff no longer reads. Rename it to `contract:`,"
            " replace `tests_dir: tests/` with `tests: [\"tests/*\"]`, rename `protected` to"
            " `check_settings` and drop `source_dir`."
        )
    contract = _merge(DEFAULT_CONTRACT, config.get("contract") or {})
    if contract["checks"] is None:
        contract["checks"] = []
    for key in ("tests", "check_settings", "error_markers"):
        contract[key] = [str(item) for item in _as_list(contract[key])]
    contract["setup"] = [_as_list(command) for command in _as_list(contract["setup"])]
    for check in contract["checks"]:
        if not check.get("name") or not _as_list(check.get("run")):
            raise ContractError(f"Every check needs a `name` and a `run` command: {check}")
    if any(RETIRED_PLACEHOLDER in text for text in _commands(contract)):
        raise ContractError(
            "A command in factory.yaml uses `{python}`, which Handoff no longer fills in. Write `python`:"
            " the project's own Python, found on PATH, runs it."
        )
    return contract


def enabled_lanes(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {name: lane for name, lane in (config.get("lanes") or {}).items() if lane.get("enabled")}
