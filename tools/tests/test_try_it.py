"""Try it: the approved setup and try commands run in the project's own folder, one copy at a time,
and Stop or closing Handoff ends everything it started.
Run: python -m unittest tools.tests.test_try_it -v
"""

import os
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory.app_ui.controller import Controller  # noqa: E402
from tools.factory.try_it import ENDED, FAILED, RUNNING, TryRunner  # noqa: E402
from tools.tests.support.projects import GIT_IDENTITY, WithSettingsFolder, make_project  # noqa: E402

PYTHON = sys.executable
SETUP = [PYTHON, "-c", "open('installed.txt', 'a').write('x')"]
TRY = [PYTHON, "-c", "print('using ' + open('installed.txt').read())"]
FOREVER = [PYTHON, "-c", "import time; print('up', flush=True); time.sleep(600)"]


def wait_for(condition, seconds=20.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return False


class TryingIt(WithSettingsFolder):
    def setUp(self):
        super().setUp()
        self.project = make_project(self.scratch, "game")

    def runner(self, command=TRY, setup=(SETUP,)):
        runner = TryRunner(self.project, {"setup": list(setup), "try": command})
        self.addCleanup(runner.stop)
        return runner

    def run_once(self, runner):
        runner.start()
        self.assertTrue(wait_for(lambda: runner.state in (ENDED, FAILED)))
        return runner.view()

    def test_sets_up_the_real_folder_then_runs_the_approved_command(self):
        view = self.run_once(self.runner())
        self.assertEqual(view["state"], ENDED, view)
        self.assertIn("using x", view["output"])
        self.assertTrue((self.project / "installed.txt").is_file())

    def test_sets_up_again_only_after_the_commit_changed(self):
        runner = self.runner()
        self.run_once(runner)
        self.run_once(runner)
        self.assertEqual((self.project / "installed.txt").read_text(), "x")
        (self.project / "more.txt").write_text("more\n")
        for args in (["add", "more.txt"], ["commit", "-q", "-m", "more"]):
            environment = os.environ | GIT_IDENTITY
            subprocess.run(["git", *args], cwd=self.project, check=True, env=environment)
        self.run_once(runner)
        self.assertEqual((self.project / "installed.txt").read_text(), "xx")

    def test_a_failed_setup_is_reported_and_nothing_starts(self):
        view = self.run_once(self.runner(setup=[[PYTHON, "-c", "raise SystemExit(3)"]]))
        self.assertEqual(view["state"], FAILED)
        self.assertIn("setup command", view["message"])

    def test_one_copy_at_a_time_and_stop_ends_it(self):
        runner = self.runner(FOREVER, setup=())
        runner.start()
        self.assertTrue(wait_for(lambda: "up" in runner.output))
        self.assertEqual(runner.state, RUNNING)
        with self.assertRaisesRegex(RuntimeError, "already running"):
            runner.start()
        process = runner.process
        runner.stop()
        self.assertTrue(wait_for(lambda: process.poll() is not None))
        self.assertTrue(wait_for(lambda: runner.state == ENDED))
        self.assertEqual(runner.message, "Stopped.")

    @unittest.skipIf(os.name == "nt", "process groups are a POSIX idea; Windows uses taskkill /T")
    def test_stop_also_ends_what_it_started(self):
        child_file = self.scratch / "child.pid"
        script = (
            "import subprocess, sys, time; "
            "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)']); "
            f"open({str(child_file)!r}, 'w').write(str(child.pid)); print('up', flush=True); "
            "time.sleep(600)"
        )
        runner = self.runner([PYTHON, "-c", script], setup=())
        runner.start()
        self.assertTrue(wait_for(lambda: child_file.is_file() and child_file.read_text()))
        child = int(child_file.read_text())
        runner.stop()

        def is_gone():
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                return True
            status = Path(f"/proc/{child}/stat")
            return status.is_file() and status.read_text().split()[2] == "Z"

        self.assertTrue(wait_for(is_gone))

    @unittest.skipIf(os.name == "nt", "taskkill can't follow a launcher that has already gone")
    def test_stop_ends_an_app_whose_launcher_has_already_gone(self):
        script = (
            "import subprocess, sys; "
            "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)']); "
            "print('up', flush=True)"
        )
        runner = self.runner([PYTHON, "-c", script], setup=())
        runner.start()
        self.assertTrue(wait_for(lambda: runner.process and runner.process.poll() is not None))
        self.assertEqual(runner.state, RUNNING)
        runner.stop()
        self.assertTrue(wait_for(lambda: runner.state == ENDED, seconds=5))

    @unittest.skipIf(os.name == "nt", "sessions are a POSIX idea")
    def test_an_app_that_left_handoffs_reach_does_not_block_the_next_try(self):
        pid_file = self.scratch / "app.pid"
        script = (
            "import subprocess, sys; "
            "app = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'], "
            f"start_new_session=True); open({str(pid_file)!r}, 'w').write(str(app.pid))"
        )
        runner = self.runner([PYTHON, "-c", script], setup=())
        runner.start()
        self.assertTrue(wait_for(lambda: runner.process and runner.process.poll() is not None))
        self.addCleanup(os.kill, int(pid_file.read_text()), signal.SIGKILL)
        runner.stop()
        self.assertEqual(runner.state, ENDED)
        self.assertIn("close it yourself", runner.message)
        runner.command = FOREVER
        runner.start()
        self.assertTrue(wait_for(lambda: "up" in runner.output))
        self.assertEqual(runner.state, RUNNING)

    def test_a_project_without_a_try_command_offers_none(self):
        runner = self.runner(command=[])
        self.assertFalse(runner.view()["can_try"])
        with self.assertRaisesRegex(RuntimeError, "no command to try"):
            runner.start()

    def test_closing_handoff_stops_it(self):
        config = {"root": str(self.project), "queue": "yaml", "lanes": {},
                  "contract": {"checks": [{"name": "test", "run": ["python", "-c", "pass"]}],
                               "try": FOREVER}}
        controller = Controller(config)
        controller.try_runner.start()
        self.assertTrue(wait_for(lambda: controller.try_runner.state == RUNNING))
        process = controller.try_runner.process
        with mock.patch.object(controller, "stop_now"):
            controller.close()
        self.assertTrue(wait_for(lambda: process.poll() is not None))
        self.assertEqual(controller.state()["try"]["state"], ENDED)


if __name__ == "__main__":
    unittest.main()
