"""Try it: the project's approved Try command runs in its own folder, after its setup, with the end of
its output kept, and Stop, switching projects and closing Handoff end everything it started.
Run: python -m unittest tools.tests.test_try_it -v
"""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory import try_it  # noqa: E402
from tools.factory.app_ui.controller import Controller  # noqa: E402
from tools.factory.try_it import EXITED, FAILED, RUNNING, STOPPED, TryRunner  # noqa: E402
from tools.tests.support.projects import GIT_IDENTITY  # noqa: E402

PYTHON = sys.executable
WAIT_SECONDS = 30


def is_alive(pid: int) -> bool:
    if os.name == "nt":
        found = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True)
        return str(pid) in found.stdout
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    # a child that ended but whose parent has not collected it is a zombie: as good as gone
    status = Path(f"/proc/{pid}/stat")
    return not (status.is_file() and status.read_text().split(") ")[-1].startswith("Z"))


class TryIt(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="handoff-try-")).resolve()
        patcher = mock.patch.dict(os.environ, GIT_IDENTITY)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.git("init", "-q", "-b", "main")
        self.commit("first")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.folder, check=True, capture_output=True, text=True)

    def commit(self, text):
        (self.folder / "version.txt").write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", text)

    def runner(self, command, setup=()):
        runner = TryRunner(self.folder, {"try": command, "setup": list(setup)})
        self.addCleanup(runner.stop)
        return runner

    def wait(self, runner, until=lambda view: not view["is_active"]):
        deadline = time.monotonic() + WAIT_SECONDS
        while time.monotonic() < deadline:
            view = runner.view()
            if until(view):
                return view
            time.sleep(0.05)
        self.fail(f"Try never got there: {runner.view()}")

    def test_without_a_try_command_there_is_nothing_to_try(self):
        runner = self.runner([])
        self.assertFalse(runner.view()["can_try"])
        with self.assertRaisesRegex(ValueError, "no Try command"):
            runner.start()

    def test_runs_the_approved_command_in_the_project_folder(self):
        runner = self.runner([PYTHON, "-c", "import os; print('here:', os.getcwd())"])
        runner.start()
        view = self.wait(runner)
        self.assertEqual(view["state"], EXITED)
        self.assertEqual(view["exit_code"], 0)
        self.assertIn(f"here: {self.folder}", view["output"])

    def test_words_are_never_read_by_a_shell(self):
        script = "import sys; print(sys.argv[1:])"
        runner = self.runner([PYTHON, "-c", script, "a; touch pwned", "&&", "echo", "x"])
        runner.start()
        view = self.wait(runner)
        self.assertIn("'a; touch pwned', '&&'", view["output"])
        self.assertFalse((self.folder / "pwned").exists())

    def test_setup_runs_first_and_again_only_after_a_new_commit(self):
        count = self.folder / "setups.txt"
        setup = [[PYTHON, "-c", f"open({str(count)!r}, 'a').write('x')"]]
        runner = self.runner([PYTHON, "-c", "print('tried')"], setup)
        for expected in ("x", "x"):  # the second try reuses the first setup
            runner.start()
            self.assertEqual(self.wait(runner)["state"], EXITED)
            self.assertEqual(count.read_text(), expected)
        self.commit("second")
        runner.start()
        self.wait(runner)
        self.assertEqual(count.read_text(), "xx")

    def test_a_failed_setup_does_not_start_it(self):
        marker = self.folder / "started.txt"
        runner = self.runner([PYTHON, "-c", f"open({str(marker)!r}, 'w')"],
                             [[PYTHON, "-c", "import sys; print('no libraries'); sys.exit(3)"]])
        runner.start()
        view = self.wait(runner)
        self.assertEqual(view["state"], FAILED)
        self.assertEqual(view["exit_code"], 3)
        self.assertIn("no libraries", view["output"])
        self.assertFalse(marker.exists())

    def test_a_missing_program_is_said_plainly(self):
        runner = self.runner(["handoff-test-no-such-program"])
        runner.start()
        view = self.wait(runner)
        self.assertEqual(view["exit_code"], 127)
        self.assertIn("isn't installed", view["output"])

    def test_one_run_at_a_time(self):
        runner = self.runner([PYTHON, "-c", "import time; print('u' + 'p', flush=True); time.sleep(60)"])
        runner.start()
        self.wait(runner, lambda view: view["state"] == RUNNING and "up" in view["output"].splitlines())
        with self.assertRaisesRegex(ValueError, "already running"):
            runner.start()

    def test_stop_ends_the_command_and_what_it_started(self):
        child_pid = self.folder / "child.pid"
        server = (
            "import subprocess, sys, time;"
            f"child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']);"
            f"open({str(child_pid)!r}, 'w').write(str(child.pid));"
            "print('serv' + 'ing', flush=True); time.sleep(60)"
        )
        runner = self.runner([PYTHON, "-c", server])
        runner.start()
        # its own line, not the "$ command" line that echoes the script
        self.wait(runner, lambda view: "serving" in view["output"].splitlines())
        pid = int(child_pid.read_text())
        self.assertTrue(is_alive(pid))
        runner.stop()
        self.assertEqual(self.wait(runner)["state"], STOPPED)
        deadline = time.monotonic() + WAIT_SECONDS
        while is_alive(pid) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertFalse(is_alive(pid))

    def test_only_the_end_of_the_output_is_kept(self):
        lines = try_it.MAX_OUTPUT_LINES + 50
        script = f"for n in range({lines}): print(n, 'x' * {try_it.MAX_LINE_CHARACTERS + 10})"
        runner = self.runner([PYTHON, "-c", script])
        runner.start()
        output = self.wait(runner)["output"].splitlines()
        self.assertEqual(len(output), try_it.MAX_OUTPUT_LINES)
        self.assertTrue(output[-1].startswith(f"{lines - 1} "))
        self.assertTrue(all(len(line) <= try_it.MAX_LINE_CHARACTERS + 1 for line in output))

    def test_closing_handoff_stops_it(self):
        (self.folder / "tickets.yaml").write_text("tickets: []\n")
        command = [PYTHON, "-c", "import time; print('u' + 'p', flush=True); time.sleep(60)"]
        controller = Controller({"root": str(self.folder), "queue": "yaml", "lanes": {},
                                 "contract": {"try": command, "checks": []}})
        self.assertTrue(controller.state()["try"]["can_try"])
        controller.trial.start()
        self.wait(controller.trial, lambda view: "up" in view["output"].splitlines())
        controller.close()
        self.assertEqual(self.wait(controller.trial)["state"], STOPPED)


if __name__ == "__main__":
    unittest.main()
