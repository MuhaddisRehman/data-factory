"""Unit tests for gate rules, scheduling rules and queue parsing. Run: python -m unittest -v"""
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import gate  # noqa: E402
from tools.factory.model import (  # noqa: E402
    Ticket,
    blockers,
    build_prompt,
    gate_failure_summary,
    lost_claim_race,
    pick_ticket,
    resume_lane,
)
from tools.factory.queues import (  # noqa: E402
    YamlQueue,
    parse_description,
    parse_factory_comments,
    ticket_from_issue,
)

LANE = {"takes": ["easy", "medium"]}


class ProtectRules(unittest.TestCase):
    def test_human_work_may_change_anything(self):
        self.assertEqual(gate.protect_violations(None, ["tools/gate.py", "tests/x.py"]), [])

    def test_impl_may_not_touch_tests(self):
        problems = gate.protect_violations("impl", ["app/a.py", "tests/test_a.py"])
        self.assertEqual(len(problems), 1)
        self.assertIn("tests/test_a.py", problems[0])

    def test_tests_may_only_touch_tests(self):
        problems = gate.protect_violations("tests", ["tests/test_a.py", "app/a.py"])
        self.assertEqual(len(problems), 1)
        self.assertIn("app/a.py", problems[0])

    def test_files_that_steer_agents_are_protected_in_any_project(self):
        for path in (".github/workflows/gates.yml", "AGENTS.md", "CLAUDE.md", ".claude/settings.json",
                     ".mcp.json", ".husky/pre-commit"):
            self.assertTrue(gate.protect_violations("impl", [path]), path)

    def test_this_repositorys_own_factory_is_in_its_check_settings(self):
        from tools.factory.config import load_config, project_contract

        contract = project_contract(load_config(ROOT))
        for path in ("tools/gate.py", "factory.yaml", "pyproject.toml", "uv.lock"):
            self.assertTrue(gate.protect_violations("impl", [path], contract["tests"],
                                                    contract["check_settings"]), path)

    def test_check_settings_are_protected_outside_the_test_files(self):
        settings = ["conftest.py", "*/conftest.py", "pytest.ini", "ruff.toml"]
        for path in ("conftest.py", "app/conftest.py", "pytest.ini", "ruff.toml"):
            self.assertTrue(gate.protect_violations("impl", [path], ["tests/*"], settings), path)

    def test_a_tests_ticket_may_add_a_conftest_among_the_test_files(self):
        settings = ["conftest.py", "*/conftest.py"]
        self.assertEqual(gate.protect_violations("tests", ["tests/conftest.py"], ["tests/*"], settings), [])
        self.assertTrue(gate.protect_violations("impl", ["tests/conftest.py"], ["tests/*"], settings))

    def test_files_that_steer_agents_stay_protected_even_when_they_match_the_tests(self):
        self.assertTrue(gate.protect_violations("tests", [".github/workflows/x.yml"], [".github/*"], []))

    def test_commit_kind_trailer_beats_branch_name(self):
        tests_branch = "agent/claude/GAME-2-tests"
        self.assertEqual(gate.commit_kind("GAME-1: x\n\nAgent-Kind: impl\n", tests_branch), "impl")
        self.assertEqual(gate.commit_kind("agent committed by itself", tests_branch), "tests")
        self.assertIsNone(gate.commit_kind("human fix", "feature/menu"))

    def test_short_output_keeps_failures(self):
        from tools.factory.checks import shorten

        text = "\n".join([f"line {i}" for i in range(100)] + ["FAIL test_a.py::test_x: expected 1, got 2"])
        self.assertIn("FAIL test_a.py", shorten(text))
        self.assertLess(len(shorten(text).splitlines()), 40)


class Scheduling(unittest.TestCase):
    def tickets(self):
        return [
            Ticket(key="G-1", summary="impl", difficulty="medium", files=["a.py"]),
            Ticket(key="G-2", summary="tests", difficulty="easy", kind="tests", covers="G-1", files=["test_a.py"]),
            Ticket(key="G-3", summary="hard", difficulty="hard", files=["b.py"]),
            Ticket(key="G-4", summary="after", difficulty="easy", depends_on=["G-1"], files=["c.py"]),
        ]

    def test_picks_first_ready_ticket_the_lane_can_take(self):
        self.assertEqual(pick_ticket(self.tickets(), "gemini", LANE).key, "G-1")

    def test_hard_ticket_waits_for_a_capable_lane(self):
        ts = self.tickets()[2:3]
        self.assertIsNone(pick_ticket(ts, "gemini", LANE))
        self.assertEqual(pick_ticket(ts, "claude", {"takes": ["hard"]}).key, "G-3")

    def test_forced_lane(self):
        t = Ticket(key="G-9", summary="x", lane="claude")
        self.assertIsNone(pick_ticket([t], "gemini", {"takes": ["medium"]}))
        self.assertEqual(pick_ticket([t], "claude", {"takes": []}).key, "G-9")

    def test_tests_wait_for_build_and_need_another_vendor(self):
        ts = {t.key: t for t in self.tickets()}
        self.assertIn("waiting for G-1 to be built", blockers(ts["G-2"], ts, "gemini"))
        ts["G-1"].status, ts["G-1"].built_lane = "built", "claude"
        self.assertTrue(blockers(ts["G-2"], ts, "claude"))  # same vendor refused
        self.assertEqual(blockers(ts["G-2"], ts, "gemini"), [])

    def test_dependency_must_be_merged(self):
        ts = {t.key: t for t in self.tickets()}
        self.assertIn("waiting for G-1 to merge", blockers(ts["G-4"], ts, "gemini"))
        ts["G-1"].status = "done"
        self.assertEqual(blockers(ts["G-4"], ts, "gemini"), [])

    def test_shared_files_block_parallel_work(self):
        a = Ticket(key="G-1", summary="", files=["x.py"], status="in_progress", claimed_by="friend")
        b = Ticket(key="G-5", summary="", files=["x.py", "y.py"])
        self.assertIsNone(pick_ticket([a, b], "gemini", LANE))

    def test_earlier_claim_wins_the_race(self):
        a = Ticket(key="G-1", summary="", files=["x.py"], status="in_progress", claimed_at="2026-10-30T10:00:00.1Z")
        b = Ticket(key="G-5", summary="", files=["x.py"], status="in_progress", claimed_at="2026-10-30T10:00:00.2Z")
        self.assertEqual(lost_claim_race(b, [a, b]).key, "G-1")
        self.assertIsNone(lost_claim_race(a, [a, b]))

    def test_prompt_carries_rules_and_failure(self):
        t = Ticket(key="G-1", summary="armor", files=["a.py"], acceptance=["armor reduces damage"])
        prompt = build_prompt(t, last_failure="[test] FAILED")
        for needle in ("AGENTS.md", "Do not edit test files (matching tests/*)", "armor reduces damage", "[test] FAILED"):
            self.assertIn(needle, prompt)

    def test_prompt_tells_a_resuming_lane_to_continue_not_restart(self):
        prompt = build_prompt(Ticket(key="G-1", summary="armor"), resumed_from="codex")
        self.assertIn("Another lane (codex) started this ticket and hit its usage limit", prompt)
        self.assertIn("continue it, do not start over", prompt)
        self.assertNotIn("Another lane", build_prompt(Ticket(key="G-1", summary="armor")))

    def test_resume_lane_is_read_from_the_branch_name(self):
        self.assertEqual(resume_lane("agent/codex/G-1-impl"), "codex")
        self.assertEqual(resume_lane(""), "")
        self.assertEqual(resume_lane("feature/x"), "")


class YamlQueueTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "tickets.yaml"
        self.path.write_text("tickets:\n  - key: G-1\n    summary: one\n    status: todo\n", encoding="utf-8")

    def tearDown(self):
        self.dir.cleanup()

    def test_only_one_of_many_simultaneous_claims_wins(self):
        queue = YamlQueue(self.path)
        ticket = queue.tickets()[0]
        wins = []

        def claim(worker):
            if queue.claim(Ticket(key=ticket.key, summary=""), worker, "lane"):
                wins.append(worker)

        threads = [threading.Thread(target=claim, args=(f"w{i}",)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(wins), 1)
        self.assertEqual(queue.tickets()[0].claimed_by, wins[0])

    def test_a_queue_file_that_does_not_exist_yet_is_empty(self):
        self.assertEqual(YamlQueue(Path(self.dir.name) / "missing.yaml").tickets(), [])

    def test_release_clears_claim_and_keeps_extra_fields(self):
        queue = YamlQueue(self.path)
        t = queue.claim(queue.tickets()[0], "me", "claude")
        queue.release(t, "built", branch="agent/claude/G-1-impl", built_lane="claude")
        fresh = queue.tickets()[0]
        self.assertEqual((fresh.status, fresh.claimed_by, fresh.built_lane), ("built", "", "claude"))

    def test_resume_branch_is_stored_on_release_and_cleared_by_an_empty_value(self):
        queue = YamlQueue(self.path)
        t = queue.claim(queue.tickets()[0], "me", "codex")
        queue.release(t, "todo", resume_branch="agent/codex/G-1-impl")
        self.assertEqual(queue.tickets()[0].resume_branch, "agent/codex/G-1-impl")
        t = queue.claim(queue.tickets()[0], "me", "claude")
        queue.release(t, "built", resume_branch="")
        self.assertEqual(queue.tickets()[0].resume_branch, "")


class JiraParsing(unittest.TestCase):
    def test_description_sections(self):
        text = "Make armor work.\nFiles: app/a.py, app/b.py\nAcceptance:\n- one\n- two\nNotes:\n- ignored"
        self.assertEqual(parse_description(text),
                         {"files": ["app/a.py", "app/b.py"], "acceptance": ["one", "two"]})

    def test_first_claim_wins_until_released(self):
        comments = [
            "[factory] worker=alice lane=claude at=2026-10-30T10:00:00.1Z",
            "[factory] worker=bob lane=gemini at=2026-10-30T10:00:00.2Z",
            "[factory] branch=agent/claude/G-1-impl",
        ]
        state = parse_factory_comments(comments)
        self.assertEqual((state["worker"], state["branch"]), ("alice", "agent/claude/G-1-impl"))
        state = parse_factory_comments(comments + ["[factory] released", "[factory] worker=bob lane=gemini at=x"])
        self.assertEqual(state["worker"], "bob")

    def test_issue_to_ticket(self):
        adf = {"type": "doc", "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "Files: app/a.py"}]},
            {"type": "paragraph", "content": [{"type": "text", "text": "Acceptance:"}]},
            {"type": "bulletList", "content": [{"type": "listItem", "content": [
                {"type": "paragraph", "content": [{"type": "text", "text": "armor works"}]}]}]},
        ]}
        issue = {"key": "G-7", "fields": {
            "summary": "Armor", "labels": ["factory", "difficulty:hard", "kind:impl", "lane:claude"],
            "status": {"name": "In Progress", "statusCategory": {"key": "indeterminate"}},
            "description": adf,
            "comment": {"comments": [{"body": {"type": "doc", "content": [{"type": "paragraph", "content": [
                {"type": "text", "text": "[factory] worker=alice lane=claude at=t1"}]}]}}]},
        }}
        t = ticket_from_issue(issue, {"todo": "To Do", "in_progress": "In Progress", "review": "In Review"})
        self.assertEqual((t.status, t.difficulty, t.lane, t.claimed_by), ("in_progress", "hard", "claude", "alice"))
        self.assertEqual((t.files, t.acceptance), (["app/a.py"], ["armor works"]))

    def test_statuses_outside_the_flow_are_never_picked(self):
        statuses = {"todo": "To Do", "in_progress": "In Progress", "review": "In Review"}
        idea = {"key": "K-1", "fields": {"summary": "x", "labels": ["factory"],
                "status": {"name": "Idea", "statusCategory": {"key": "new"}}}}
        self.assertEqual(ticket_from_issue(idea, statuses).status, "other")
        todo = {"key": "K-2", "fields": {"summary": "x", "labels": ["factory"],
                "status": {"name": "To Do", "statusCategory": {"key": "indeterminate"}}}}
        self.assertEqual(ticket_from_issue(todo, statuses).status, "todo")

    def test_resume_branch_comment_and_its_clear_marker(self):
        statuses = {"todo": "To Do", "in_progress": "In Progress", "review": "In Review"}

        def issue(*comments):
            bodies = [{"body": {"type": "doc", "content": [{"type": "paragraph", "content": [
                {"type": "text", "text": text}]}]}} for text in comments]
            return {"key": "K-3", "fields": {"summary": "x", "labels": ["factory"],
                    "status": {"name": "To Do", "statusCategory": {"key": "new"}},
                    "comment": {"comments": bodies}}}

        saved = "[factory] resume_branch=agent/codex/K-3-impl"
        self.assertEqual(ticket_from_issue(issue(saved), statuses).resume_branch, "agent/codex/K-3-impl")
        cleared = issue(saved, "[factory] resume_branch=-")
        self.assertEqual(ticket_from_issue(cleared, statuses).resume_branch, "")


class Contract(unittest.TestCase):
    """The factory is not tied to one language: test files and checks come from the contract."""

    def test_test_patterns_drive_protect_rules(self):
        problems = gate.protect_violations("impl", ["game/tests/test_a.gd", "tests/x.py"], ["game/tests/*"])
        self.assertEqual(len(problems), 1)
        self.assertIn("game/tests/test_a.gd", problems[0])
        problems = gate.protect_violations("tests", ["game/tests/test_a.gd", "game/a.gd"], ["game/tests/*"])
        self.assertEqual([p.split(":")[0] for p in problems], ["game/a.gd"])

    def test_an_impl_ticket_may_not_edit_a_test_file_found_by_its_name(self):
        tests = ["*.test.ts", "*.spec.ts"]
        problems = gate.protect_violations("impl", ["src/cart.ts", "src/cart.test.ts"], tests)
        self.assertEqual([p.split(":")[0] for p in problems], ["src/cart.test.ts"])
        self.assertEqual(gate.protect_violations("tests", ["src/cart.test.ts"], tests), [])

    def test_test_patterns_drive_prompt(self):
        t = Ticket(key="G-2", summary="tests", kind="tests", files=["game/tests/test_a.gd"])
        self.assertIn("Edit only test files (matching game/tests/*).", build_prompt(t, tests=["game/tests/*"]))
        impl = Ticket(key="G-1", summary="impl", files=["game/a.gd"])
        self.assertIn("Do not edit test files (matching game/tests/*).", build_prompt(impl, tests=["game/tests/*"]))

    def test_gate_failure_summary_names_checks_and_first_reason(self):
        output = ("[lint] FAILED  (fix with: ruff)\nF821 Undefined name `x`\n"
                  "[test] FAILED\n[smoke] ok  fine\nGATES FAILED")
        self.assertEqual(gate_failure_summary(output), "lint, test (F821 Undefined name `x`)")
        self.assertEqual(gate_failure_summary("[lint] ok\nGATES PASSED"), "")

    def test_prompt_names_the_projects_test_command_and_no_language(self):
        prompt = build_prompt(Ticket(key="G-1", summary="s"), check_command="godot --headless -s run_tests.gd")
        self.assertIn("run the project's tests: godot --headless -s run_tests.gd", prompt)
        self.assertNotIn("python", prompt)
        self.assertNotIn("gate.py", prompt)
        self.assertIn("make sure the project's tests pass", build_prompt(Ticket(key="G-1", summary="s")))

    def test_the_test_command_is_the_check_named_test(self):
        from tools.factory.checks import test_command

        contract = {"checks": [{"name": "lint", "run": ["eslint", "."]},
                               {"name": "test", "run": ["npm", "test", "--", "--run"]}]}
        self.assertEqual(test_command(contract), "npm test -- --run")
        self.assertEqual(test_command({"checks": []}), "")

    def test_contract_defaults(self):
        from tools.factory.config import project_contract

        contract = project_contract({})
        self.assertEqual((contract["tests"], contract["check_settings"], contract["checks"]), (["tests/*"], [], []))
        self.assertEqual(project_contract({"contract": {"tests": "spec/*"}})["tests"], ["spec/*"])

    def test_the_retired_python_placeholder_is_refused_with_a_clear_message(self):
        from tools.factory.config import ContractError, project_contract

        for check in ({"name": "test", "run": ["{python}", "-m", "pytest"]},
                      {"name": "format", "run": ["ruff"], "fix": "{python} -m ruff format"}):
            with self.assertRaisesRegex(ContractError, "Write `python`"):
                project_contract({"contract": {"checks": [check]}})

    def test_an_old_stack_block_is_refused_with_a_clear_message(self):
        from tools.factory.config import ContractError, project_contract

        with self.assertRaisesRegex(ContractError, "Rename it to `contract:`"):
            project_contract({"stack": {"tests_dir": "tests/"}})

    def test_a_check_without_a_command_is_refused(self):
        from tools.factory.config import ContractError, project_contract

        with self.assertRaisesRegex(ContractError, "`name` and a `run`"):
            project_contract({"contract": {"checks": [{"name": "test"}]}})

    def test_personal_file_cannot_change_the_contract(self):
        from tools.factory.config import load_config

        root = Path(tempfile.mkdtemp())
        (root / "factory.yaml").write_text("contract:\n  tests: [tests/*]\nworker: shared\n")
        (root / "lanes.local.yaml").write_text("contract:\n  tests: [anything/*]\nworker: me\n")
        config = load_config(root)
        self.assertEqual((config["contract"]["tests"], config["worker"]), (["tests/*"], "me"))

    def test_check_passes_and_fails_on_exit_code_and_markers(self):
        from tools.factory.checks import run_check

        folder = Path(tempfile.mkdtemp())
        ok = {"name": "ok", "run": [sys.executable, "-c", "print('fine')"]}
        failing = {"name": "bad", "run": [sys.executable, "-c", "raise SystemExit(3)"]}
        marked = {"name": "marked", "run": [sys.executable, "-c", "print('SCRIPT ERROR: x')"]}
        self.assertEqual(run_check(ok, folder, ("SCRIPT ERROR",)), (True, "[ok] ok  fine"))
        self.assertFalse(run_check(failing, folder)[0])
        self.assertFalse(run_check(marked, folder, ("SCRIPT ERROR",))[0])

    def test_empty_verification_is_not_success(self):
        from tools.factory.checks import run_all
        from tools.factory.config import project_contract

        with tempfile.TemporaryDirectory() as folder:
            for contract in ({}, {"checks": []}, {"checks": None}):
                self.assertFalse(run_all(project_contract({"contract": contract}), Path(folder))[0])
            contract = {"checks": [{"name": "lint", "run": [sys.executable, "-V"]}]}
            self.assertFalse(run_all(contract, Path(folder), names=["test"])[0])

    def test_unavailable_or_timed_out_check_blocks_success(self):
        from tools.factory.checks import run_all

        with tempfile.TemporaryDirectory() as folder:
            passing = {"name": "version", "run": [sys.executable, "-V"]}
            for command in ([], [str(Path(folder) / "missing")], [sys.executable, "-c", "import time; time.sleep(5)"]):
                check = {"name": "test", "run": command, "timeout": 1}
                self.assertFalse(run_all({"checks": [passing, check]}, Path(folder))[0])

    def test_pytest_requires_execution_but_allows_partial_skips(self):
        from tools.factory.checks import run_check

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            check = {"name": "test", "run": [sys.executable, "-P", "-m", "pytest", "-q"]}
            self.assertFalse(run_check(check, folder)[0])
            (folder / "test_sample.py").write_text(
                "import pytest\ndef test_optional(): pytest.skip()\ndef test_sum(): assert 1 + 1 == 2\n"
            )
            self.assertTrue(run_check(check, folder)[0])
            self.assertFalse(run_check(check, folder, runner=lambda *_: (0, ""))[0])

    @staticmethod
    def _junit(*children: str) -> str:
        cases = "".join(f'<testcase classname="t" name="c{i}">{child}</testcase>' for i, child in enumerate(children))
        return f'<testsuites><testsuite name="s">{cases}</testsuite></testsuites>'

    @staticmethod
    def _fake_pytest(xml: str | None, code: int = 0):
        calls = []

        def runner(command, folder, timeout):
            calls.append(command)
            options = command[:command.index("--")] if "--" in command else command
            reports = [arg.partition("=")[2] for arg in options if arg.startswith("--junitxml=")]
            if reports and xml is not None:
                Path(reports[-1]).write_text(xml)
            return code, "output"

        return runner, calls

    def test_direct_pytest_detection_handles_interpreter_options(self):
        from tools.factory.checks import run_check
        detected = [
            ["pytest", "-q"], ["python3", "-m", "pytest"], ["python3", "-O", "-E", "-s", "-m", "pytest"],
            ["python3", "-W", "error", "-X", "dev", "-m", "pytest"], ["python3", "-OEs", "-mpytest"],
            ["python3.12", "-BWerror", "-Xdev", "-mpytest", "-q"], ["python", "-I", "-Bm", "pytest"],
            ["/usr/bin/python3.exe", "--check-hash-based-pycs", "never", "-m", "pytest"],
        ]
        plain = [
            ["python3", "script.py", "-m", "pytest"], ["python3", "-c", "pass", "-m", "pytest"],
            ["python3", "-W", "-m", "pytest"], ["python3", "-X", "-mpytest"], ["python3", "-", "-m", "pytest"],
            ["python3", "--", "-m", "pytest"], ["python3", "-m", "pytest_cov"], ["tox", "-m", "pytest"],
        ]
        with tempfile.TemporaryDirectory() as folder:
            for command in detected + plain:
                runner, calls = self._fake_pytest(self._junit(""))
                ok, message = run_check({"name": "t", "run": command}, Path(folder), (), runner)
                self.assertTrue(ok, (command, message))
                added = [arg for arg in calls[0] if arg.startswith("--junitxml=")]
                self.assertEqual(bool(added), command in detected, command)
                if command in plain:
                    self.assertEqual(calls[0], command)

    def test_pytest_separator_keeps_later_arguments_positional(self):
        from tools.factory.checks import run_check
        with tempfile.TemporaryDirectory() as folder:
            runner, calls = self._fake_pytest(self._junit(""))
            command = ["pytest", "-q", "--", "--junitxml=literal.xml", "--junit-xml", "x.xml"]
            ok, message = run_check({"name": "t", "run": command}, Path(folder), (), runner)
            self.assertTrue(ok, message)
            sent = calls[0]
            self.assertEqual(sent[:2], ["pytest", "-q"])
            self.assertTrue(sent[2].startswith("--junitxml=") and not sent[2].endswith("literal.xml"))
            self.assertEqual(sent[3:], command[2:])
            self.assertFalse((Path(folder) / "literal.xml").exists())

    def test_explicit_report_destinations_receive_fresh_report_even_on_failure(self):
        from tools.factory.checks import run_check
        failing = self._junit("<failure message='no'/>")
        forms = {
            "out/a.xml": ["--junitxml", "out/a.xml"], "b.xml": ["--junit-xml=b.xml"],
            "-dash.xml": ["--junitxml=-dash.xml"], "last.xml": ["--junitxml=first.xml", "--junit-xml", "last.xml"],
        }
        for name, options in forms.items():
            with tempfile.TemporaryDirectory() as folder:
                runner, calls = self._fake_pytest(failing, code=1)
                ok, _ = run_check({"name": "t", "run": ["pytest", *options]}, Path(folder), (), runner)
                self.assertFalse(ok, name)
                self.assertEqual((Path(folder) / name).read_text(), failing, name)
                self.assertEqual(len([arg for arg in calls[0] if "junit" in arg]), 1, calls[0])
                self.assertFalse((Path(folder) / "first.xml").exists())

    def test_missing_report_keeps_existing_destination_untouched(self):
        from tools.factory.checks import run_check
        for code in (0, 1):
            with tempfile.TemporaryDirectory() as folder:
                existing = Path(folder) / "report.xml"
                existing.write_text(self._junit(""))
                runner, _ = self._fake_pytest(None, code=code)
                ok, _ = run_check({"name": "t", "run": ["pytest", "--junitxml=report.xml"]}, Path(folder), (), runner)
                self.assertFalse(ok, code)
                self.assertEqual(existing.read_text(), self._junit(""))

    def test_identical_fresh_reports_are_accepted(self):
        from tools.factory.checks import run_check
        xml = self._junit("", "<skipped/>")
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "same.xml").write_text(xml)
            for command in (["pytest"], ["pytest"], ["pytest", "--junitxml=same.xml"], ["pytest", "--junitxml=same.xml"]):
                runner, _ = self._fake_pytest(xml)
                ok, message = run_check({"name": "t", "run": command}, Path(folder), (), runner)
                self.assertTrue(ok, (command, message))

    def test_unusable_pytest_results_fail(self):
        from tools.factory.checks import run_check
        reports = {
            "missing": None, "empty file": "", "malformed": "<testsuites><testsuite>", "wrong root": "<html/>",
            "no tests": self._junit(), "all skipped": self._junit("<skipped/>", "<skipped type='pytest.xfail'/>"),
            "failure": self._junit("", "<failure/>"), "error": self._junit("", "<error/>"),
        }
        with tempfile.TemporaryDirectory() as folder:
            for label, xml in reports.items():
                runner, _ = self._fake_pytest(xml)
                ok, _ = run_check({"name": "t", "run": ["python3", "-m", "pytest"]}, Path(folder), (), runner)
                self.assertFalse(ok, label)

    def test_missing_report_path_fails_without_running(self):
        from tools.factory.checks import run_check
        with tempfile.TemporaryDirectory() as folder:
            for options in (["--junitxml"], ["--junit-xml", "-q"], ["--junitxml="], ["--junit-xml="]):
                runner, calls = self._fake_pytest(self._junit(""))
                ok, message = run_check({"name": "t", "run": ["pytest", *options]}, Path(folder), (), runner)
                self.assertFalse(ok, options)
                self.assertIn("Missing pytest report path", message)
                self.assertEqual(calls, [])

    def test_real_repeated_pytest_runs(self):
        import importlib.util
        from tools.factory.checks import run_check
        if importlib.util.find_spec("pytest") is None:
            self.skipTest("pytest not installed")
        base = [sys.executable, "-B", "-E", "-s", "-W", "default", "-mpytest", "-q", "-p", "no:cacheprovider"]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "test_ok.py").write_text("def test_ok():\n    assert True\n")
            for _ in range(2):
                ok, message = run_check({"name": "ok", "run": [*base, "test_ok.py", "--junitxml=reports/ok.xml"]}, root)
                self.assertTrue(ok, message)
                self.assertIn("test_ok", (root / "reports" / "ok.xml").read_text())
            (root / "test_skip.py").write_text("import pytest\n\n@pytest.mark.skip\ndef test_skip():\n    pass\n")
            for _ in range(2):
                ok, message = run_check({"name": "skip", "run": [*base, "--", "test_skip.py"]}, root)
                self.assertFalse(ok, message)
                self.assertIn("No tests ran", message)
            (root / "test_bad.py").write_text("def test_bad():\n    assert False\n")
            ok, _ = run_check({"name": "bad", "run": [*base, "test_bad.py", "--junit-xml", "bad.xml"]}, root)
            self.assertFalse(ok)
            self.assertIn("<failure", (root / "bad.xml").read_text())

    def test_explicit_pytest_reports_are_preserved_and_must_be_fresh(self):
        from tools.factory.checks import run_check

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "test_sample.py").write_text("def test_sum(): assert 1 + 1 == 2\n")
            for args in (["--junitxml=first.xml"], ["--junit-xml", "second.xml"]):
                report = folder / args[-1].split("=")[-1]
                check = {"name": "test", "run": [sys.executable, "-m", "pytest", "-q", *args]}
                self.assertTrue(run_check(check, folder)[0])
                self.assertIn("test_sum", report.read_text())
                self.assertFalse(run_check(check, folder, runner=lambda *_: (0, ""))[0])

    def test_every_check_runs_so_the_agent_hears_every_failure(self):
        from tools.factory.checks import run_all

        contract = {"checks": [{"name": "first", "run": [sys.executable, "-c", "raise SystemExit(1)"]},
                               {"name": "second", "run": [sys.executable, "-c", "raise SystemExit(1)"]}]}
        is_passed, report = run_all(contract, Path(tempfile.mkdtemp()))
        self.assertFalse(is_passed)
        self.assertEqual(gate_failure_summary(report).split(" (")[0], "first, second")


if __name__ == "__main__":
    unittest.main()
