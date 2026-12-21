"""Finding programs the person installed while Handoff was open.

An installer changes the PATH for programs started later, not for Handoff itself: on Windows it writes
the PATH into the registry, and the desktop shell that starts the engine keeps the old one even after
a restart. On Linux, apps started from the desktop often lack the user's own bin folders, where the AI
installers and `npm -g` with a user prefix put their programs. So before Handoff looks for a program,
it adds what is missing: the registry's PATH on Windows and the usual user folders everywhere. It only
adds folders, never removes or reorders one, so what was found before is still found first.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from pathlib import Path

# Where the official installers put their programs, per user. Checked in this order.
USER_BIN_FOLDERS_POSIX = (".local/bin", ".npm-global/bin", "bin")
USER_BIN_FOLDERS_WINDOWS = (r".local\bin", r"AppData\Local\agy\bin", r"AppData\Roaming\npm")
FIXED_PATH_VARIABLE = "HANDOFF_FIXED_PATH"  # set: keep the PATH as it is (the tests use their own)
REGISTRY_KEYS = (  # (hive name, key path): the user's PATH, then the computer's
    ("HKEY_CURRENT_USER", "Environment"),
    ("HKEY_LOCAL_MACHINE", r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
)


def _registry_paths() -> list[str]:
    """The PATH entries saved in the Windows registry, with %VARIABLES% filled in."""
    try:
        import winreg  # only on Windows
    except ImportError:
        return []
    entries: list[str] = []
    for hive_name, key_path in REGISTRY_KEYS:
        try:
            with winreg.OpenKey(getattr(winreg, hive_name), key_path) as key:
                value, _ = winreg.QueryValueEx(key, "Path")
        except OSError:
            continue
        entries += [os.path.expandvars(entry) for entry in str(value).split(";") if entry.strip()]
    return entries


def _user_bin_folders(home: Path, is_windows: bool) -> list[str]:
    names = USER_BIN_FOLDERS_WINDOWS if is_windows else USER_BIN_FOLDERS_POSIX
    return [str(home / name) for name in names if (home / name).is_dir()]


def fresh_path(
    current: str,
    home: Path,
    *,
    is_windows: bool = sys.platform == "win32",
    registry: Callable[[], list[str]] = _registry_paths,
) -> str:
    """`current` with every folder from the registry (Windows) and the user's bin folders added at
    the end, each once."""
    separator = ";" if is_windows else ":"

    def key(entry: str) -> str:  # Windows folder names ignore case and a trailing backslash
        stripped = entry.rstrip("\\/")
        return stripped.lower() if is_windows else stripped

    entries = [entry for entry in current.split(separator) if entry]
    seen = {key(entry) for entry in entries}
    extra = (registry() if is_windows else []) + _user_bin_folders(home, is_windows)
    for entry in extra:
        if key(entry) and key(entry) not in seen:
            seen.add(key(entry))
            entries.append(entry)
    return separator.join(entries)


def refresh_path() -> None:
    """Brings this process's PATH up to date, so `shutil.which` and every command Handoff starts
    find what was installed since it started."""
    if os.environ.get(FIXED_PATH_VARIABLE):
        return
    os.environ["PATH"] = fresh_path(os.environ.get("PATH", ""), Path.home())
