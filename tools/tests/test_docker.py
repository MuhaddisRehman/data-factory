"""Docker isolation: what the lane command becomes. Run: python -m unittest tools.tests.test_docker -v"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory.engine import container_name, docker_command  # noqa: E402


class DockerCommand(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def wrap(self, lane, cmd=("agy", "-p", "do it")):
        return docker_command(list(cmd), self.tmp, lane, "df-test")

    def test_mounts_only_the_worktree_and_login_volume(self):
        args = self.wrap({})
        mounts = [args[i + 1] for i, a in enumerate(args) if a == "-v"]
        self.assertEqual(mounts, [f"{self.tmp}:/work", "factory-home-agy:/home/node"])
        self.assertEqual(args[-4:], ["factory-lane", "agy", "-p", "do it"])

    def test_worktree_git_pointer_is_read_only(self):
        (self.tmp / ".git").write_text("gitdir: E:/repo/.git/worktrees/x\n")
        self.assertIn(f"{self.tmp / '.git'}:/work/.git:ro", self.wrap({}))

    def test_locked_down_by_default(self):
        args = self.wrap({})
        for flag in ("--rm", "--cap-drop", "no-new-privileges", "--pids-limit", "--memory", "--cpus"):
            self.assertIn(flag, args)
        self.assertNotIn("--privileged", args)

    def test_lane_overrides(self):
        lane = {"docker": {"image": "mine", "home_volume": "shared", "memory": "8g", "extra_args": ["--network", "none"]}}
        args = self.wrap(lane, ("codex", "exec", "x"))
        self.assertIn("shared:/home/node", args)
        self.assertIn("8g", args)
        self.assertEqual(args[args.index("mine") - 2:args.index("mine")], ["--network", "none"])

    def test_login_volume_named_after_the_cli_not_its_path(self):
        self.assertIn("factory-home-codex:/home/node", self.wrap({}, ("C:/tools/codex.exe", "exec")))

    def test_container_names_are_docker_safe(self):
        self.assertEqual(container_name("antigravity-claude", "KAN-5"), "df-antigravity-claude-KAN-5")
        self.assertEqual(container_name("my lane", "A/1"), "df-my-lane-A-1")


if __name__ == "__main__":
    unittest.main()
