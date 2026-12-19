"""End to end: real git remote, real worktrees, real protect gate, two people sharing one queue.
AI lanes are replaced by small scripts so the test is deterministic and free.
Run: python -m unittest tools.tests.test_end_to_end -v
"""
import json
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory.config import BUILD_OUTPUT  # noqa: E402
from tools.factory.engine import Dispatcher  # noqa: E402
from tools.factory.queues import YamlQueue  # noqa: E402

FAKE_LANE = textwrap.dedent('''
    import re, sys
    from pathlib import Path
    mode = sys.argv[1]
    task = Path(".factory/task.md").read_text()
    if mode == "quota":
        print("Error: usage limit reached, try again at 5pm"); sys.exit(1)
    key = re.search(r"# Ticket (\\S+):", task).group(1)
    files = re.findall(r"^- (\\S+/\\S+)$", task, re.M)
    if mode == "partial":  # writes half the work, then runs out
        for f in files:
            p = Path(f)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text((p.read_text() if p.exists() else "") + f"# {key} half done by partial\\n")
        print("Error: usage limit reached, try again at 5pm"); sys.exit(1)
    if "hit its usage limit" in task:  # the factory's note that another lane left unfinished work
        for f in files:
            Path(f).write_text(Path(f).read_text() + "# resumed\\n")
    for f in files:
        p = Path(f)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text((p.read_text() if p.exists() else "") + f"# {key} by {mode}\\n")
    if mode == "cheater":  # an impl lane that also edits tests to make them pass
        Path("tests/test_player_stats.py").write_text("# deleted assertions\\n")
    if mode == "metered":  # prints usage the way `claude -p --output-format json` does
        print('{"type": "result", "total_cost_usd": 0.25, "usage": {"input_tokens": 10, '
              '"cache_read_input_tokens": 500, "cache_creation_input_tokens": 40, "output_tokens": 7}}')
    print("done")
''')

TICKETS = textwrap.dedent('''
    tickets:
      - key: GAME-1
        summary: Add armor
        difficulty: medium
        kind: impl
        files: [app/player_stats.py]
        acceptance: ["armor reduces damage"]
        status: todo
      - key: GAME-2
        summary: Tests for armor
        difficulty: easy
        kind: tests
        covers: GAME-1
        files: [tests/test_player_armor.py]
        status: todo
''')


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


class TwoPeopleOneQueue(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.remote = self.tmp / "remote.git"
        self.clone = self.tmp / "clone"
        git("init", "-q", "--bare", "-b", "main", str(self.remote), cwd=self.tmp)
        shutil.copytree(ROOT, self.clone, ignore=shutil.ignore_patterns(".git", ".factory", "__pycache__", "lanes.local.yaml", ".venv", "*_cache", *BUILD_OUTPUT))
        (self.clone / "tickets.yaml").write_text(TICKETS)
        (self.tmp / "fake_lane.py").write_text(FAKE_LANE)
        for args in (["init", "-q", "-b", "main"], ["config", "user.email", "t@t"], ["config", "user.name", "t"],
                     ["add", "-A"], ["commit", "-q", "-m", "init"], ["remote", "add", "origin", str(self.remote)],
                     ["push", "-q", "-u", "origin", "main"]):
            git(*args, cwd=self.clone)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def config(self, worker, lane, mode, takes):
        return {
            "root": str(self.clone), "worker": worker, "queue": "yaml", "worktrees_dir": "../wt",
            "max_attempts": 2, "max_open_agent_prs": 0, "remote": "origin", "main_branch": "main",
            "contract": {"checks": [{"name": "diff", "run": ["git", "-c", "core.whitespace=cr-at-eol", "diff", "--check", "HEAD^", "HEAD"]}]},
            "push_before_approval": True,  # two people: each must see the other's branches
            "lanes": {lane: {"enabled": True, "takes": takes, "limit_patterns": ["usage limit"],
                             "command": [sys.executable, str(self.tmp / "fake_lane.py"), mode]}},
        }

    def dispatcher(self, worker, lane, mode, takes):
        queue = YamlQueue(self.clone / "tickets.yaml")
        return Dispatcher(self.config(worker, lane, mode, takes), queue, log=lambda m: None, claim_jitter=0), queue

    def status(self, queue):
        return {t.key: t.status for t in queue.tickets()}

    def remote_branches(self):
        out = subprocess.run(["git", "branch", "--list"], cwd=self.remote, capture_output=True, text=True).stdout
        return {line.strip(" *") for line in out.splitlines()}

    def test_impl_then_tests_by_another_vendor_become_one_review(self):
        me, queue = self.dispatcher("muhaddis", "claude", "claude", ["medium", "hard"])
        friend, _ = self.dispatcher("friend", "gemini", "gemini", ["easy", "medium"])

        self.assertEqual(friend.step("gemini"), "built")      # friend's Gemini takes GAME-1 first
        self.assertEqual(self.status(queue), {"GAME-1": "built", "GAME-2": "todo"})
        self.assertEqual(friend.step("gemini"), "idle")       # Gemini built GAME-1, so it may not test it
        self.assertEqual(me.step("claude"), "idle")           # GAME-2 is easy; claude lane only takes medium/hard

        me.lanes["claude"]["takes"] = ["easy", "medium", "hard"]
        self.assertEqual(me.step("claude"), "review")         # Claude writes the tests on top of Gemini's branch
        self.assertEqual(self.status(queue), {"GAME-1": "review", "GAME-2": "review"})

        self.assertTrue({"agent/gemini/GAME-1-impl", "agent/claude/GAME-2-tests"} <= self.remote_branches())
        log = subprocess.run(["git", "log", "--format=%s|%b", "agent/claude/GAME-2-tests"], cwd=self.remote,
                             capture_output=True, text=True).stdout
        self.assertIn("GAME-1: Add armor", log)               # the PR branch carries both commits
        self.assertIn("Agent-Lane: claude", log)

        # What CI runs on the PR: protect against main, checking each commit by its own kind.
        ci = self.tmp / "ci"
        git("clone", "-q", "-b", "agent/claude/GAME-2-tests", str(self.remote), str(ci), cwd=self.tmp)
        env = {**__import__("os").environ, "GITHUB_HEAD_REF": "agent/claude/GAME-2-tests"}
        result = subprocess.run([sys.executable, "tools/gate.py", "protect", "--base", "origin/main"],
                                cwd=ci, capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("2 commits checked", result.stdout)

    def test_tests_lane_that_edits_app_code_is_stopped(self):
        builder, queue = self.dispatcher("muhaddis", "gemini", "gemini", ["medium"])
        self.assertEqual(builder.step("gemini"), "built")
        # A badly written tests ticket that also lists app code; the lane edits both.
        import yaml
        path = self.clone / "tickets.yaml"
        data = yaml.safe_load(path.read_text())
        data["tickets"][1]["files"].append("app/player_stats.py")
        path.write_text(yaml.safe_dump(data, sort_keys=False))
        self.assertIn("app/player_stats.py", queue.tickets()[1].files)
        sneaky, _ = self.dispatcher("friend", "claude", "claude", ["easy"])
        self.assertEqual(sneaky.step("claude"), "needs_human")
        note = {t.key: t for t in queue.tickets()}["GAME-2"].note
        self.assertIn("test tickets may only edit test files (tests/*)", note)

    def test_lane_that_edits_tests_is_stopped_by_the_gate(self):
        cheat, queue = self.dispatcher("muhaddis", "codex", "cheater", ["medium"])
        self.assertEqual(cheat.step("codex"), "needs_human")
        t = {t.key: t for t in queue.tickets()}["GAME-1"]
        self.assertIn("implementation tickets may not edit tests", t.note)
        self.assertNotIn("agent/codex/GAME-1-impl", self.remote_branches())   # nothing pushed

    def test_quota_hit_puts_ticket_back_and_cools_the_lane(self):
        tired, queue = self.dispatcher("muhaddis", "claude", "quota", ["medium"])
        self.assertEqual(tired.step("claude"), "quota")
        self.assertEqual(self.status(queue)["GAME-1"], "todo")
        self.assertEqual(tired.step("claude"), "cooling")
        self.assertEqual(queue.tickets()[0].resume_branch, "")  # no edits: the next lane starts fresh

    def test_unfinished_work_is_continued_by_the_next_lane(self):
        tired, queue = self.dispatcher("muhaddis", "codex", "partial", ["medium"])
        self.assertEqual(tired.step("codex"), "quota")
        ticket = queue.tickets()[0]
        self.assertEqual((ticket.status, ticket.resume_branch), ("todo", "agent/codex/GAME-1-impl"))
        self.assertIn("agent/codex/GAME-1-impl", self.remote_branches())  # pushed, so anyone can resume

        fresh, _ = self.dispatcher("friend", "claude", "claude", ["medium"])
        self.assertEqual(fresh.step("claude"), "built")  # protect gate checked both lanes' commits
        self.assertEqual(queue.tickets()[0].resume_branch, "")
        show = subprocess.run(["git", "show", "agent/claude/GAME-1-impl:app/player_stats.py"], cwd=self.remote,
                              capture_output=True, text=True).stdout
        self.assertIn("# GAME-1 half done by partial\n# resumed\n# GAME-1 by claude", show)
        log = subprocess.run(["git", "log", "--format=%s", "agent/claude/GAME-1-impl"], cwd=self.remote,
                             capture_output=True, text=True).stdout
        self.assertIn("GAME-1: unfinished, codex hit its usage limit", log)
        rows = [json.loads(line) for line in (self.clone / ".factory" / "runs.jsonl").read_text().splitlines()]
        self.assertEqual([(r["lane"], r["outcome"], r["resumed_from"]) for r in rows],
                         [("codex", "quota", None), ("claude", "built", "codex")])

    def test_run_log_feeds_stats(self):
        d, _ = self.dispatcher("muhaddis", "gemini", "gemini", ["medium"])
        d.step("gemini")
        runs = (self.clone / ".factory" / "runs.jsonl").read_text()
        self.assertIn('"lane": "gemini"', runs)
        self.assertIn('"outcome": "built"', runs)

    def test_run_log_records_tokens_cost_and_gate_failures(self):
        d, _ = self.dispatcher("muhaddis", "claude", "metered", ["medium"])
        d.lanes["claude"]["usage_format"] = "claude-json"
        d.step("claude")
        row = json.loads((self.clone / ".factory" / "runs.jsonl").read_text().splitlines()[-1])
        self.assertEqual(row["outcome"], "built")
        self.assertEqual(row["gate_failures"], 0)
        self.assertEqual((row["input_tokens"], row["cached_tokens"], row["cache_write_tokens"]), (10, 500, 40))
        self.assertEqual(row["output_tokens"], 7)
        self.assertEqual((row["cost_usd"], row["cost_source"]), (0.25, "reported"))

    def test_factory_runs_the_contract_fix_commands_before_committing(self):
        d, _ = self.dispatcher("muhaddis", "claude", "claude", ["medium"])
        fix = "python -c \"open('app/fixed_by_factory.txt', 'w').write('x')\""
        d.contract["checks"] = [{"name": "format", "run": ["python", "-c", "pass"], "fix": fix}]
        d.step("claude")
        show = subprocess.run(["git", "show", "--stat", "agent/claude/GAME-1-impl"], cwd=self.clone,
                              capture_output=True, text=True)
        self.assertIn("app/fixed_by_factory.txt", show.stdout)


if __name__ == "__main__":
    unittest.main()
