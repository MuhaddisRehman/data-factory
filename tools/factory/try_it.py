"""Try it: runs the project's approved `try` command in the project's own folder, so a person can see
their project working (HO-1, E10).

Only the words the person approved run: the contract's `try` command, and before it the contract's
`setup` commands, which the checks ran only on a throwaway copy. Setup runs again only when the
folder's commit changed since the last Try. Commands are lists of words started without a shell.
One run at a time. Stop ends the whole process tree (a dev server and what it started), and so do
switching projects and closing Handoff. Only the end of the output is kept.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

from .engine import end_process_tree
from .paths import refresh_path

STATE_FILE = Path(".factory") / "try.json"  # Handoff's working files, never committed
SETUP_TIMEOUT_SECONDS = 1800
GIT_TIMEOUT_SECONDS = 30
MAX_OUTPUT_LINES = 200
MAX_LINE_CHARACTERS = 500

IDLE, SETTING_UP, RUNNING, STOPPED, EXITED, FAILED = (
    "idle", "setting_up", "running", "stopped", "exited", "failed"
)
ACTIVE_STATES = (SETTING_UP, RUNNING)


def _words(command: Any) -> list[str]:
    if isinstance(command, str):
        return [command] if command else []
    return [str(word) for word in command or []]


def command_text(words: list[str]) -> str:
    return " ".join(f'"{word}"' if not word or any(c.isspace() for c in word) else word for word in words)


class TryRunner:
    """The project's Try command and what it printed. Safe to call from the server's threads."""

    def __init__(self, root: Path, contract: dict[str, Any]) -> None:
        self.root = Path(root)
        self.command = _words(contract.get("try"))
        self.setup = [_words(command) for command in contract.get("setup") or [] if _words(command)]
        self._lock = threading.Lock()
        self._process: subprocess.Popen[str] | None = None
        self._output: deque[str] = deque(maxlen=MAX_OUTPUT_LINES)
        self._state = IDLE
        self._message = ""
        self._exit_code: int | None = None
        self._started_at = 0.0
        self._is_stopping = False

    # ------------------------------------------------------------ what the page sees
    def view(self) -> dict[str, Any]:
        with self._lock:
            return {
                "can_try": bool(self.command),
                "command": command_text(self.command),
                "state": self._state,
                "message": self._message,
                "is_active": self._state in ACTIVE_STATES,
                "exit_code": self._exit_code,
                "output": "\n".join(self._output),
                "started_at": self._started_at,
            }

    # ------------------------------------------------------------ starting and stopping
    def start(self) -> dict[str, Any]:
        if not self.command:
            raise ValueError("This project has no Try command. Add one in its settings to use Try it.")
        with self._lock:
            if self._state in ACTIVE_STATES:
                raise ValueError("It is already running. Stop it first.")
            self._state, self._message = SETTING_UP, "Getting it ready…"
            self._output.clear()
            self._exit_code = None
            self._started_at = time.time()
            self._is_stopping = False
        threading.Thread(target=self._run, daemon=True, name="try-it").start()
        return self.view()

    def stop(self) -> dict[str, Any]:
        """Ends the run and everything it started. Safe to call when nothing runs."""
        with self._lock:
            self._is_stopping = True
            process = self._process
        if process is not None and process.poll() is None:
            end_process_tree(process)
        return self.view()

    close = stop

    # ------------------------------------------------------------ the run itself
    def _say(self, state: str, message: str, exit_code: int | None = None) -> None:
        with self._lock:
            self._state, self._message = state, message
            if exit_code is not None:
                self._exit_code = exit_code

    def _add(self, line: str) -> None:
        line = line.rstrip("\r\n")
        if len(line) > MAX_LINE_CHARACTERS:
            line = line[:MAX_LINE_CHARACTERS] + "…"
        with self._lock:
            self._output.append(line)

    def _stopped(self) -> bool:
        with self._lock:
            return self._is_stopping

    def _run(self) -> None:
        try:
            refresh_path()  # a program installed since Handoff started is found
            commit = self._commit()
            if self.setup and commit != self._last_setup_commit():
                for words in self.setup:
                    if self._stopped():
                        self._say(STOPPED, "Stopped.")
                        return
                    self._add(f"$ {command_text(words)}")
                    self._say(SETTING_UP, f"Setting it up: {command_text(words)}")
                    code = self._follow(words, SETUP_TIMEOUT_SECONDS)
                    if self._stopped():
                        self._say(STOPPED, "Stopped.")
                        return
                    if code != 0:
                        self._say(FAILED, f"Setting it up failed: {command_text(words)} ended with {code}.",
                                  code)
                        return
                self._save_setup_commit(commit)
            if self._stopped():
                self._say(STOPPED, "Stopped.")
                return
            self._add(f"$ {command_text(self.command)}")
            self._say(RUNNING, "Running. Press Stop when you are done.")
            code = self._follow(self.command, None)
            if self._stopped():
                self._say(STOPPED, "Stopped.", code)
            else:
                self._say(EXITED, f"It finished with exit code {code}.", code)
        except Exception as error:  # every failure reaches the page as a message
            self._say(FAILED, f"Handoff couldn't run it: {error}")

    def _follow(self, words: list[str], timeout: float | None) -> int:
        """Runs one command in the project folder, keeping the end of what it prints. Returns its
        exit code (127 when the program isn't installed, 124 when it ran out of time)."""
        program = shutil.which(words[0]) or words[0]  # finds .cmd and .exe shims on Windows
        options: dict[str, Any] = {}
        if os.name == "nt":
            options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
        else:
            options["start_new_session"] = True  # Stop ends the whole group
        try:
            process = subprocess.Popen(
                [program, *words[1:]], cwd=self.root, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                errors="replace", bufsize=1, **options,
            )
        except FileNotFoundError:
            self._add(f"{words[0]} isn't installed on this computer, or Handoff can't find it.")
            return 127
        with self._lock:
            self._process = process
        timer = None
        if timeout:
            timer = threading.Timer(timeout, end_process_tree, args=(process,))
            timer.daemon = True
            timer.start()
        try:
            for line in process.stdout or ():
                self._add(line)
            code = process.wait()
        finally:
            if timer:
                timer.cancel()
            end_process_tree(process)  # what it left running would outlive the run otherwise
            if process.stdout:
                process.stdout.close()
            with self._lock:
                self._process = None
        return code

    # ------------------------------------------------------------ remembering the last setup
    def _commit(self) -> str:
        try:
            result = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=self.root, capture_output=True, text=True,
                stdin=subprocess.DEVNULL, timeout=GIT_TIMEOUT_SECONDS, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return result.stdout.strip() if result.returncode == 0 else ""

    def _last_setup_commit(self) -> str:
        try:
            data = json.loads((self.root / STATE_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ""
        saved = data.get("setup_commit") if isinstance(data, dict) else ""
        return saved if isinstance(saved, str) and saved and data.get("setup") == self.setup else ""

    def _save_setup_commit(self, commit: str) -> None:
        if not commit:
            return  # no commit to compare with: set up again next time
        path = self.root / STATE_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"setup_commit": commit, "setup": self.setup}), encoding="utf-8")
