"""Several sessions of one lane, and accounts shared by lanes: how many run, who takes which ticket,
and how a usage limit rests every session on an account. No AI, no network.
Run: python -m unittest tools.tests.test_sessions -v
"""

import shutil
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory.app_ui.controller import Controller  # noqa: E402
from tools.factory.app_ui.events import parse_event  # noqa: E402
from tools.factory.engine import (  # noqa: E402
    MAX_SESSIONS,
    Dispatcher,
    account_limits,
    session_count,
)
from tools.factory.model import Ticket  # noqa: E402
from tools.factory.queues import YamlQueue  # noqa: E402

WAIT_SECONDS = 10


def tickets_yaml(count: int) -> str:
    rows = "".join(
        textwrap.dedent(f"""
          - key: T-{number}
            summary: ticket {number}
            difficulty: easy
            kind: impl
            files: [app/file_{number}.py]
            status: todo
        """)
        for number in range(1, count + 1)
    )
    return "tickets:" + rows


def lane(**settings) -> dict:
    return {"enabled": True, "takes": ["easy"], "command": ["true"], **settings}


class Settings(unittest.TestCase):
    def test_sessions_default_to_one_and_stay_in_range(self):
        self.assertEqual(session_count({}), 1)
        self.assertEqual(session_count({"sessions": 3}), 3)
        self.assertEqual(session_count({"sessions": 0}), 1)
        self.assertEqual(session_count({"sessions": 99}), MAX_SESSIONS)
        self.assertEqual(session_count({"sessions": "lots"}), 1)

    def test_an_account_runs_every_session_of_its_lanes_unless_capped(self):
        sessions = {"claude-opus": 2, "claude-sonnet": 3, "codex": 1}
        account_of = {"claude-opus": "claude", "claude-sonnet": "claude", "codex": "codex"}
        self.assertEqual(account_limits({}, sessions, account_of), {"claude": 5, "codex": 1})
        capped = {"accounts": {"claude": {"max_sessions": 2}}}
        self.assertEqual(account_limits(capped, sessions, account_of), {"claude": 2, "codex": 1})


class Sessions(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "tickets.yaml").write_text(tickets_yaml(3))
        self.queue = YamlQueue(self.root / "tickets.yaml")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def dispatcher(self, lanes: dict, **config) -> Dispatcher:
        settings = {"root": str(self.root), "worker": "me", "queue": "yaml", "lanes": lanes}
        settings.update(config)
        return Dispatcher(
            settings,
            self.queue,
            log=lambda message: None,
            runner=lambda *args, **kwargs: (1, ""),  # no git remote, no CLI
            claim_jitter=0,
        )

    def test_a_lane_reserves_one_ticket_per_session(self):
        dispatcher = self.dispatcher({"claude": lane(sessions=2)})
        first, second, third = (Ticket(key=f"T-{n}", summary="s") for n in (1, 2, 3))
        self.assertTrue(dispatcher._reserve(first, "claude", 1))
        self.assertFalse(dispatcher._reserve(first, "claude", 2))  # already taken here
        self.assertTrue(dispatcher._reserve(second, "claude", 2))
        self.assertFalse(dispatcher._reserve(third, "claude", 1))  # both sessions busy
        self.assertEqual(dispatcher.busy_lanes, {"claude"})
        dispatcher._unreserve(first, "claude", 1)
        self.assertEqual(dispatcher.busy_lanes, set())

    def test_an_account_cap_is_shared_by_its_lanes(self):
        lanes = {"opus": lane(account="claude"), "sonnet": lane(account="claude")}
        dispatcher = self.dispatcher(lanes, accounts={"claude": {"max_sessions": 1}})
        self.assertTrue(dispatcher._reserve(Ticket(key="T-1", summary="s"), "opus", 1))
        self.assertFalse(dispatcher._reserve(Ticket(key="T-2", summary="s"), "sonnet", 1))

    def test_a_usage_limit_rests_every_lane_on_the_account(self):
        lanes = {"opus": lane(account="claude"), "sonnet": lane(account="claude"), "codex": lane()}
        dispatcher = self.dispatcher(lanes)
        dispatcher._rest_account("opus", minutes=60)
        self.assertEqual(dispatcher.step("sonnet"), "cooling")
        self.assertTrue(dispatcher.is_resting("opus"))
        self.assertFalse(dispatcher.is_resting("codex"))

    def test_the_log_names_a_session_only_when_a_lane_has_several(self):
        dispatcher = self.dispatcher({"claude": lane(sessions=2), "codex": lane()})
        self.assertEqual(dispatcher.label("claude", 2), "claude#2")
        self.assertEqual(dispatcher.label("codex", 1), "codex")

    def test_two_sessions_work_on_different_tickets_at_the_same_time(self):
        dispatcher = self.dispatcher({"claude": lane(sessions=2)})
        both_working = threading.Barrier(2, timeout=WAIT_SECONDS)
        worked_on: list[str] = []

        def process(ticket, lane_name, lane_settings, tickets, slot=1):
            worked_on.append(ticket.key)
            both_working.wait()  # only passes if the other session is working too
            self.queue.release(ticket, "review")
            return "review"

        dispatcher.process = process
        results: dict[int, str] = {}

        def run_session(slot: int) -> None:
            results[slot] = dispatcher.step("claude", slot)

        threads = [threading.Thread(target=run_session, args=(slot,)) for slot in (1, 2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(WAIT_SECONDS)
        self.assertEqual(results, {1: "review", 2: "review"})
        self.assertEqual(sorted(worked_on), ["T-1", "T-2"])
        self.assertEqual(dispatcher.busy, {"claude": 0})

    def test_a_session_stops_when_another_one_rests_its_account(self):
        lanes = {"opus": lane(account="claude"), "sonnet": lane(account="claude")}
        dispatcher = self.dispatcher(lanes)
        dispatcher.runner = lambda *args, **kwargs: (0, "")  # git and the CLI "succeed"
        ticket = self.queue.claim(self.queue.tickets()[0], "me", "sonnet")
        dispatcher._rest_account("opus", minutes=60)
        result = dispatcher.process(ticket, "sonnet", lanes["sonnet"], self.queue.tickets())
        self.assertEqual(result, "quota")
        self.assertEqual(self.queue.tickets()[0].status, "todo")  # back in the queue

    def test_a_session_says_when_it_codes_and_runs_the_gates(self):
        lines: list[str] = []
        dispatcher = self.dispatcher(
            {"claude": lane(sessions=2)}, worktrees_dir="worktrees",
            contract={"checks": [{"name": "diff", "run": ["git", "-c", "core.whitespace=cr-at-eol", "diff", "--check", "HEAD^", "HEAD"]}]},
        )
        dispatcher._log = lines.append
        (self.root / "worktrees" / "T-1-claude").mkdir(parents=True)  # git is faked here

        def runner(command, *args, **kwargs):
            return (1, "") if "--quiet" in command else (0, "")  # the lane changed a file

        dispatcher.runner = runner
        ticket = self.queue.claim(self.queue.tickets()[0], "me", "claude")
        dispatcher.process(ticket, "claude", dispatcher.config["lanes"]["claude"], [], slot=2)
        kinds = [parse_event(line)["kind"] for line in lines]
        self.assertEqual(kinds[:3], ["coding", "gates", "passed"])
        self.assertEqual(parse_event(lines[0])["who"], "claude#2")
        self.assertEqual(dispatcher.session_phase["claude#2"]["phase"], "gates")

    def test_run_once_starts_every_session(self):
        dispatcher = self.dispatcher({"claude": lane(sessions=3)})
        seen: set[str] = set()
        lock = threading.Lock()

        def process(ticket, lane_name, lane_settings, tickets, slot=1):
            with lock:
                seen.add(threading.current_thread().name)
            time.sleep(0.2)  # long enough for the other sessions to claim their own
            self.queue.release(ticket, "review")
            return "review"

        dispatcher.process = process
        dispatcher.run(once=True)
        self.assertEqual(seen, {"claude#1", "claude#2", "claude#3"})
        self.assertEqual({t.status for t in self.queue.tickets()}, {"review"})


class LanesView(unittest.TestCase):
    def test_lists_each_session_with_its_ticket(self):
        claimed = Ticket(
            key="T-1", summary="one", status="in_progress", claimed_lane="claude", claimed_by="me"
        )
        rows = Controller._sessions_view("claude", 2, [claimed], {}, {"T-1": claimed})
        self.assertEqual(
            rows,
            [
                {
                    "slot": 1,
                    "label": "claude#1",
                    "ticket": "T-1: one",
                    "phase": "starting",
                    "attempt": 0,
                    "working_seconds": 0,
                },
                {
                    "slot": 2,
                    "label": "claude#2",
                    "ticket": "",
                    "phase": "",
                    "attempt": 0,
                    "working_seconds": 0,
                },
            ],
        )

    def test_a_working_session_shows_its_phase_attempt_and_time(self):
        tickets = {"T-1": Ticket(key="T-1", summary="one")}
        phases = {"claude": {"phase": "gates", "attempt": 2, "since": 100.0}}
        row = Controller._sessions_view(
            "claude", 1, [], {"claude": "T-1"}, tickets, phases, now=130.4
        )[0]
        self.assertEqual((row["phase"], row["attempt"], row["working_seconds"]), ("gates", 2, 30))

    def test_a_running_session_keeps_its_own_ticket(self):
        tickets = {key: Ticket(key=key, summary=key.lower()) for key in ("T-1", "T-2")}
        work = {"claude#2": "T-1"}
        rows = Controller._sessions_view("claude", 2, list(tickets.values()), work, tickets)
        self.assertEqual([row["ticket"] for row in rows], ["T-2: t-2", "T-1: t-1"])

    def test_one_session_is_named_after_its_lane(self):
        self.assertEqual(Controller._sessions_view("codex", 1, [], {}, {})[0]["label"], "codex")


if __name__ == "__main__":
    unittest.main()
