"""Try it: starts the project in its own folder so the person can use what was made.

It runs only the commands the person approved for the project: its `setup` commands, then its `try`
command, word for word and without a shell. The checks set the project up in a throwaway copy, so
the project's own folder may have none of what it needs (installed libraries, say): the setup
commands run there first, and again only after the project's commit changed. One run at a time;
Stop, closing Handoff and opening another project end it and everything it started.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from .config import settings_folder
from .engine import SETUP_TIMEOUT_SECONDS, end_process_tree, run_cmd, stop_commands
from .paths import refresh_path

TRY_FOLDER = "try"  # under Handoff's settings folder: which commit each project was set up for
OUTPUT_KEPT_CHARACTERS = 4000
GIT_TIMEOUT_SECONDS = 30
STOP_WAIT_SECONDS = 2.0  # how long a stopped project's output may take to end

IDLE, SETTING_UP, RUNNING, ENDED, FAILED = "idle", "setting_up", "running", "ended", "failed"


def _setup_record(root: Path) -> Path:
    key = os.path.normcase(str(root.resolve()))
    return settings_folder() / TRY_FOLDER / f"{hashlib.sha256(key.encode()).hexdigest()[:16]}.json"


def _head(root: Path) -> str:
    code, out = run_cmd(["git", "rev-parse", "HEAD"], root, GIT_TIMEOUT_SECONDS)
    return out.strip() if code == 0 else ""


class TryRunner:
    """The one running copy of a project, started from the app."""

    def __init__(self, root: Path, contract: dict[str, Any]) -> None:
        self.root = root
        self.setup: list[list[str]] = [list(command) for command in contract.get("setup") or []]
        self.command: list[str] = [str(word) for word in contract.get("try") or []]
        self.state = IDLE
        self.message = ""
        self.output = ""
        self.started_at = 0.0
        self.process: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._is_stopping = False
        self._worker: threading.Thread | None = None

    @property
    def can_try(self) -> bool:
        return bool(self.command)

    def view(self) -> dict[str, Any]:
        return {
            "can_try": self.can_try,
            "command": " ".join(self.command),
            "state": self.state,
            "message": self.message,
            "output": self.output[-OUTPUT_KEPT_CHARACTERS:],
            "started_at": self.started_at,
        }

    def start(self) -> None:
        if not self.can_try:
            raise RuntimeError("This project has no command to try it. Add one in its settings.")
        with self._lock:
            if self.state in (SETTING_UP, RUNNING):
                raise RuntimeError("It is already running. Stop it first.")
            self.state, self.output, self.started_at = SETTING_UP, "", time.time()
            self.message, self._is_stopping = "Getting it ready…", False
            self._worker = threading.Thread(target=self._run, daemon=True, name="try-it")
            self._worker.start()

    def _run(self) -> None:
        refresh_path()  # the person may have just installed what it needs
        try:
            if not self._set_up():
                return
            self._launch()
        except Exception as error:  # every failure reaches the page
            self._finish(FAILED, f"It couldn't start: {error}")

    def _set_up(self) -> bool:
        """Runs the approved setup commands here when this commit hasn't been set up yet."""
        head = _head(self.root)
        record = _setup_record(self.root)
        try:
            done_for = json.loads(record.read_text(encoding="utf-8")).get("commit", "")
        except (OSError, ValueError, AttributeError):
            done_for = ""
        if not self.setup or (head and done_for == head):
            return True
        for command in self.setup:
            if self._is_stopping:
                self._finish(ENDED, "Stopped.")
                return False
            self.message = f"Setting it up: {' '.join(command)}"
            code, out = run_cmd(command, self.root, SETUP_TIMEOUT_SECONDS)
            self.output += out
            if code != 0:
                if not self._is_stopping:
                    self._finish(FAILED, f"The setup command {' '.join(command)} failed.")
                else:
                    self._finish(ENDED, "Stopped.")
                return False
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(json.dumps({"commit": head}), encoding="utf-8")
        return True

    def _launch(self) -> None:
        import shutil

        program = shutil.which(self.command[0]) or self.command[0]
        options: dict[str, Any] = {}
        if os.name == "nt":
            options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            options["start_new_session"] = True  # so Stop ends everything it started
        with self._lock:
            if self._is_stopping:
                self._finish(ENDED, "Stopped.")
                return
            self.process = subprocess.Popen(
                [program, *self.command[1:]],
                cwd=self.root,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                **options,
            )
            process = self.process
            self.state, self.message = RUNNING, f"Running {' '.join(self.command)}"
        assert process.stdout is not None
        with process.stdout:
            while chunk := process.stdout.read1(4096):  # type: ignore[attr-defined]
                if self._worker is not threading.current_thread():
                    return  # Stop let go of this one: its output is no longer shown
                text = chunk.decode("utf-8", errors="replace")
                self.output = (self.output + text)[-OUTPUT_KEPT_CHARACTERS:]
        code = process.wait()
        if self._worker is not threading.current_thread():
            return
        if self._is_stopping:
            self._finish(ENDED, "Stopped.")
        elif code == 0:
            self._finish(ENDED, "It finished.")
        else:
            self._finish(FAILED, f"It stopped with exit code {code}.")

    def _finish(self, state: str, message: str) -> None:
        self.state, self.message = state, message

    def stop(self) -> None:
        """Ends the running copy and everything it started. Safe to call when nothing runs."""
        with self._lock:
            self._is_stopping = True
            process, worker, state = self.process, self._worker, self.state
        if state == SETTING_UP:
            stop_commands({self.root})
        if state != RUNNING or process is None or worker is None:
            return
        # Also when the program itself has ended: a launcher exits at once and leaves the app
        # running in its process group, still holding the output open.
        end_process_tree(process)
        worker.join(STOP_WAIT_SECONDS)
        with self._lock:
            if worker.is_alive() and self._worker is worker:
                self._worker = None  # the app left the process group: stop following it
                self._finish(ENDED, "Stopped. If its window is still open, close it yourself.")
