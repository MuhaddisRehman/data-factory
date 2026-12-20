"""The app only says an AI can work when it can, and no ticket is stuck or lost because one cannot.
Fake agents on throwaway projects: no network, no subscription.
Run: python -m unittest tools.tests.test_working_ais -v
"""
import json
import os
import subprocess
import sys
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

from tools.factory import setup
from tools.factory.app_ui.controller import Controller
from tools.factory.app_ui.drafting import clean_paths, find_json
from tools.factory.engine import Dispatcher, only_dispatcher_here, run_cmd
from tools.factory.model import Ticket, eligible_lanes
from tools.tests.fake_tools import add_tool, path_with_only
from tools.tests.support.repository import BRANCH, LIMIT, WRITE, SavingWorkCase

WAIT_SECONDS = 20
SIGNED_OUT = "import sys; print('Not logged in. Please run /login'); sys.exit(1)"
WRITE_TESTS = "import re; t = open('.factory/task.md').read(); " \
              "__import__('os').makedirs('tests', exist_ok=True); open('tests/t.txt' if 'Kind: tests' in t else 'feature.txt', 'a').write('work\\n')"
TESTS_TICKET = "  - {key: T-2, summary: Tests, difficulty: easy, kind: tests, covers: T-1, files: [tests/t.txt], status: todo}\n"


def wait_until(is_ready) -> bool:
    deadline = time.monotonic() + WAIT_SECONDS
    while not is_ready() and time.monotonic() < deadline:
        time.sleep(0.02)
    return is_ready()


def is_alive(process_id: int) -> bool:
    """Whether a process still runs (a zombie has ended)."""
    if os.name == "nt":
        listed = subprocess.run(["tasklist", "/FI", f"PID eq {process_id}"], capture_output=True, text=True).stdout
        return str(process_id) in listed
    stat = Path(f"/proc/{process_id}/stat")
    if stat.parent.parent.joinpath("self").exists():
        return stat.exists() and stat.read_text().rsplit(")", 1)[1].split()[0] != "Z"
    try:
        os.kill(process_id, 0)
    except ProcessLookupError:
        return False
    return True


class WorkingAis(SavingWorkCase):
    def setUp(self):
        super().setUp()
        self.set_identity()
        self.log = []

    def settings(self, **lanes: dict) -> dict:
        return {
            "root": str(self.project), "worker": "me", "queue": "yaml", "worktrees_dir": "../worktrees",
            "max_attempts": 2, "poll_seconds": 1, "contract": {"checks": [{"name": "diff", "run": ["git", "-c", "core.whitespace=cr-at-eol", "diff", "--check", "HEAD^", "HEAD"]}]},
            "lanes": lanes,
        }

    def lane(self, script: str = WRITE, takes: tuple = ("hard", "medium"), **extra) -> dict:
        return {"enabled": True, "takes": list(takes), "limit_patterns": ["usage limit"],
                "command": [sys.executable, "-c", script]} | extra

    def dispatcher(self, **lanes: dict) -> Dispatcher:
        return Dispatcher(self.settings(**lanes), self.queue, log=self.log.append, claim_jitter=0)

    def controller(self, **lanes: dict) -> Controller:
        controller = Controller(self.settings(**lanes))
        self.addCleanup(controller.close)
        return controller

    def tickets(self) -> dict[str, Ticket]:
        return {ticket.key: ticket for ticket in self.queue.tickets()}

    def add_tests_ticket(self) -> None:
        with self.queue.path.open("a") as file:
            file.write(TESTS_TICKET)

    # ------------------------------------------------------------------ one AI is enough
    def test_one_ai_also_gets_tickets_outside_its_usual_difficulty(self):
        self.queue.update(self.tickets()["T-1"], difficulty="easy")
        self.assertEqual(self.dispatcher(claude=self.lane()).step("claude"), "review")

    def test_one_ai_finishes_a_feature_and_its_tests_and_says_so(self):
        self.add_tests_ticket()
        dispatcher = self.dispatcher(claude=self.lane(WRITE_TESTS))
        self.assertEqual([dispatcher.step("claude"), dispatcher.step("claude")], ["built", "review"])
        self.assertIn("also wrote its tests", self.tickets()["T-2"].note)

    def test_another_ai_writes_the_tests_whenever_there_is_one(self):
        built = Ticket("T-1", "x", status="built", built_lane="claude")
        tests = Ticket("T-2", "y", kind="tests", difficulty="hard", covers="T-1")
        lanes = {"claude": {"takes": ["hard"]}, "codex": {"takes": ["easy"]}}
        self.assertEqual(eligible_lanes(tests, {"T-1": built}, lanes), ["codex"])
        self.assertEqual(eligible_lanes(tests, {"T-1": built}, {"claude": lanes["claude"]}), ["claude"])

    def test_people_sharing_a_queue_keep_the_strict_rules(self):
        self.queue.update(self.tickets()["T-1"], difficulty="easy")
        dispatcher = self.dispatcher(claude=self.lane())
        dispatcher.is_alone_on_queue = False
        self.assertEqual(dispatcher.step("claude"), "idle")

    # ------------------------------------------------------------------ an AI that cannot work
    def test_a_signed_out_ai_does_not_use_up_tickets(self):
        dispatcher = self.dispatcher(claude=self.lane(SIGNED_OUT))
        self.assertEqual(dispatcher.step("claude"), "unavailable")
        self.assertEqual((self.tickets()["T-1"].status, dispatcher.step("claude")), ("todo", "unavailable"))
        self.assertIn("is not signed in", self.tickets()["T-1"].note)

    def test_an_ai_that_is_not_installed_does_not_use_up_tickets(self):
        dispatcher = self.dispatcher(claude=self.lane(command=["no-such-ai"]))
        self.assertEqual(dispatcher.step("claude"), "unavailable")
        self.assertEqual(self.tickets()["T-1"].status, "todo")

    def test_work_goes_to_the_ai_that_can_do_it(self):
        dispatcher = self.dispatcher(claude=self.lane(SIGNED_OUT), codex=self.lane(takes=("easy",)))
        self.assertEqual(dispatcher.step("claude"), "unavailable")
        self.assertEqual(dispatcher.step("codex"), "review")

    def test_the_app_does_not_call_a_missing_ai_ready(self):
        controller = self.controller(local=self.lane(command=["no-such-ai"]))
        view = controller.lanes_view()[0]
        self.assertEqual((view["problem"], view["is_tested"]), ("Not installed", False))
        self.assertEqual(controller.board()[0]["blocked"], ["no AI is on and able to work"])
        with self.assertRaisesRegex(RuntimeError, "isn't installed"):
            controller.start()
        with self.assertRaisesRegex(RuntimeError, "isn't installed"):
            controller.set_lane_enabled("local", True)
        with self.assertRaisesRegex(RuntimeError, "isn't installed"):
            controller.draft_ticket("Feature", "local", "an idea")
        controller.set_lane_enabled("local", False)  # turning it off always works

    def test_a_ticket_set_for_an_ai_that_is_off_says_so(self):
        self.queue.update(self.tickets()["T-1"], lane="codex")
        controller = self.controller(claude=self.lane(), codex=self.lane(enabled=False))
        self.assertEqual(controller.board()[0]["blocked"], ["it is set for codex, which is off"])

    def test_the_local_model_needs_ollama_and_its_model(self):
        tools = self.temporary / "bin"
        tools.mkdir()
        lane = self.lane(command=["codex", "exec", "--oss", "-m", "qwen:9b", "{prompt}"])

        def problem() -> str:
            return setup.tool_view(self.project, "local", lane, {})["problem_detail"]

        with unittest.mock.patch.dict(os.environ, {"PATH": path_with_only(tools)}):
            add_tool(tools, "codex", "")
            self.assertEqual(problem(), "Local model needs Ollama, which isn't installed.")
            add_tool(tools, "ollama", "raise SystemExit(1)")
            self.assertIn("not running", problem())
            add_tool(tools, "ollama", "print('NAME ID'); print('other:1b 1')")
            self.assertIn("qwen:9b", problem())
            add_tool(tools, "ollama", "print('NAME ID'); print('qwen:9b 1')")
            self.assertEqual(problem(), "")

    def test_ready_means_this_exact_command_passed_its_test(self):
        lane = self.lane()
        setup.save_test(self.project, "x", True, lane["command"])
        tests = setup.read_tests(self.project)
        self.assertTrue(setup.tool_view(self.project, "x", lane, tests)["is_tested"])
        self.assertFalse(setup.tool_view(self.project, "x", self.lane(LIMIT), tests)["is_tested"])

    def test_a_project_without_a_commit_explains_itself(self):
        self.git("update-ref", "-d", "HEAD")
        with self.assertRaisesRegex(RuntimeError, "first commit"):
            self.controller(claude=self.lane()).start()

    # ------------------------------------------------------------------ stopping and crashing
    def test_a_timeout_also_ends_what_the_agent_started(self):
        pid_file = self.temporary / "pid"
        agent = ("import subprocess, sys; child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
                 f"open({str(pid_file)!r}, 'w').write(str(child.pid)); child.wait()")
        code, _ = run_cmd([sys.executable, "-c", agent], self.project, timeout=3)
        self.assertEqual(code, 124)
        self.assertTrue(wait_until(lambda: not is_alive(int(pid_file.read_text()))))

    def test_stop_now_keeps_the_work_and_the_next_run_continues_it(self):
        controller = self.controller(claude=self.lane(WRITE + "; import time; time.sleep(60)"))
        controller.start()
        work = self.temporary / "worktrees" / "T-1-claude" / "feature.txt"
        self.assertTrue(wait_until(lambda: work.exists() and work.read_text()))
        controller.stop_now()
        controller.thread.join(WAIT_SECONDS)
        ticket = self.tickets()["T-1"]
        self.assertEqual((ticket.status, ticket.resume_branch), ("todo", BRANCH))
        self.assertEqual(self.dispatcher(claude=self.lane()).step("claude"), "review")
        self.assertEqual(self.git("show", f"{BRANCH}:feature.txt"), "work\nwork\n")

    def abandon_work(self) -> None:
        """What is left when Handoff is killed while an agent works."""
        path = self.temporary / "worktrees" / "T-1-claude"
        self.git("worktree", "add", "-q", "-B", BRANCH, str(path), "main")
        (path / "feature.txt").write_text("from before the crash\n")
        (self.project / ".git" / "worktrees" / path.name / "index.lock").touch()
        self.queue.claim(self.tickets()["T-1"], "me", "claude")

    def test_work_from_before_a_crash_is_saved_and_continued(self):
        self.abandon_work()
        self.dispatcher(claude=self.lane()).run(once=True)
        self.assertEqual(self.tickets()["T-1"].status, "review")
        self.assertEqual(self.git("show", f"{BRANCH}:feature.txt"), "from before the crash\nwork\n")

    def test_work_another_handoff_is_doing_is_left_alone(self):
        self.abandon_work()
        with only_dispatcher_here(self.project) as is_alone:
            self.assertTrue(is_alone)
            self.dispatcher(claude=self.lane()).run(once=True)
        self.assertEqual(self.tickets()["T-1"].status, "in_progress")

    def test_a_lock_left_by_a_crash_does_not_block_the_queue(self):
        self.queue.lock_path.touch()
        os.utime(self.queue.lock_path, (time.time() - 60,) * 2)
        started = time.monotonic()
        self.assertEqual(len(self.queue.tickets()), 1)
        self.assertLess(time.monotonic() - started, 5)

    # ------------------------------------------------------------------ other projects, honest numbers
    def test_a_main_branch_with_another_name_works(self):
        self.git("branch", "-m", "main", "trunk")
        self.assertEqual(self.dispatcher(claude=self.lane()).step("claude"), "review")

    def test_an_unknown_cost_is_not_shown_as_free_and_a_broken_line_is_skipped(self):
        row = {"lane": "agy", "kind": "impl", "difficulty": "easy", "outcome": "review", "attempts": 1}
        (self.project / ".factory").mkdir(exist_ok=True)
        stopped = row | {"outcome": "stopped"}  # cut short by the person: not a failure
        lines = [json.dumps(row), json.dumps(stopped), '{"lane": "ag']
        (self.project / ".factory" / "runs.jsonl").write_text("\n".join(lines))
        lane = self.controller(agy=self.lane()).history()["lanes"][0]
        self.assertEqual((lane["runs"], lane["judged"], lane["cost"], lane["cost_per_pass"]), (2, 1, None, None))

    def test_a_full_review_pile_is_shown_as_waiting_for_the_person(self):
        controller = self.controller(claude=self.lane())
        controller.dispatcher = self.dispatcher(claude=self.lane())
        controller.dispatcher.is_review_pile_full = True
        controller.thread = threading.current_thread()
        self.assertTrue(controller.lanes_view()[0]["is_waiting_for_review"])
        controller.thread = None

    def test_a_draft_needs_a_summary_and_windows_paths_are_understood(self):
        self.assertIsNone(find_json('```json\n{"note": "no ticket"}\n```'))
        self.assertEqual(clean_paths("app\\a.py\nC:\\x.py\n..\\y.py"), ["app/a.py"])


if __name__ == "__main__":
    unittest.main()
