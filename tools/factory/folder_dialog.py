"""The system's own folder picker, shown by the engine for the desktop app's Browse button.

The Handoff page is served by the engine, so it cannot ask the desktop shell for a dialog. The
engine runs on the same computer, so it shows one itself with Tk, which Python ships with. One
dialog at a time. On macOS Tk must run on the main thread, which serves pages, so there the person
pastes a path.
"""

from __future__ import annotations

import sys
import threading

from .projects import ProjectError

_ONE_AT_A_TIME = threading.Lock()
CANNOT_SHOW = "This computer can't show a folder dialog here. Paste the folder's path instead."


def ask_for_folder(title: str) -> str:
    """The folder the person chose, or "" if they cancelled."""
    if sys.platform == "darwin":
        raise ProjectError(CANNOT_SHOW)
    if not _ONE_AT_A_TIME.acquire(blocking=False):
        raise ProjectError("A folder dialog is already open.")
    try:
        try:
            import tkinter
            from tkinter import filedialog
        except ImportError as error:
            raise ProjectError(CANNOT_SHOW) from error
        try:
            root = tkinter.Tk()
        except tkinter.TclError as error:  # no display to show it on
            raise ProjectError(CANNOT_SHOW) from error
        try:
            root.withdraw()
            root.attributes("-topmost", True)  # in front of the app's window, not behind it
            chosen = filedialog.askdirectory(parent=root, title=title, mustexist=True)
        finally:
            root.destroy()
        return str(chosen or "")
    finally:
        _ONE_AT_A_TIME.release()
