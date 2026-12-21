"""Setup without a terminal, against fake command-line tools on PATH. No network, no real logins.
Run: python -m unittest tools.tests.test_setup -v
"""

import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.factory import setup  # noqa: E402
from tools.factory.config import load_config, save_setting  # noqa: E402
from tools.tests.fake_tools import add_tool, path_with_only  # noqa: E402

WAIT_SECONDS = 20
CLAUDE = """import pathlib, sys
home = pathlib.Path(__file__).parent
if sys.argv[1:] == ["auth", "status"]:
    sys.exit(0 if (home / "signed-in").exists() else print('{"loggedIn": false}') or 1)
if sys.argv[1:] == ["auth", "login"]:
    print("Opening browser\\n\\x1b]8;;https://claude.ai/oauth?x=1\\x07https://claude.ai/oauth?x=1"
          "\\x1b]8;;\\x07\\nPaste code here > ", end="", flush=True)
    if sys.stdin.readline().strip() == "good-code":
        (home / "signed-in").touch()
        sys.exit(0)
    sys.exit(1)
if (home / "lazy").exists():
    print("Done! I created the file.")
elif (home / "limited").exists():
    print("usage limit reached")
    sys.exit(1)
else:
    pathlib.Path("hello.py").write_text("def add(a, b):\\n    return a + b\\n")
"""
NPM = f"""import pathlib, sys
sys.path.insert(0, {str(ROOT)!r})
from tools.tests.fake_tools import add_tool
home = pathlib.Path(__file__).parent
(home / "npm-args").write_text(" ".join(sys.argv[1:]))
add_tool(home, "codex", "print('Not logged in'); raise SystemExit(1)")
"""


class SetupCase(unittest.TestCase):
    def setUp(self):
        self.parent = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.parent, ignore_errors=True)
        # test results are shared through Handoff's settings folder: each test gets its own
        settings = mock.patch.dict(os.environ, {"HANDOFF_HOME": str(self.parent / "settings")})
        settings.start()
        self.addCleanup(settings.stop)
        self.root = self.parent / "project"
        self.root.mkdir()
        self.tools = self.parent / "bin"
        self.tools.mkdir()
        (self.root / "factory.yaml").write_text(
            yaml.safe_dump(
                {
                    "remote": "origin",
                    "lanes": {
                        "claude": {
                            "enabled": False,
                            "command": ["claude", "-p", "{prompt}"],
                            "limit_patterns": ["usage limit"],
                        },
                        "codex": {"enabled": False, "command": ["codex", "exec", "{prompt}"]},
                    },
                }
            )
        )
        self.add_tool("claude", CLAUDE)
        patcher = mock.patch.dict(os.environ, {"PATH": path_with_only(self.tools)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.config = load_config(self.root)
        self.jobs = setup.SetupJobs(self.config)
        self.addCleanup(self.jobs.close)

    def add_tool(self, name, source):
        add_tool(self.tools, name, source)

    def wait_for(self, is_ready):
        deadline = time.monotonic() + WAIT_SECONDS
        while not is_ready() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(is_ready(), self.jobs.view())

    def finished(self, name):
        self.wait_for(lambda: self.jobs.view()[name]["state"] != "working")
        return self.jobs.view()[name]

    def tool(self, name):
        return next(t for t in setup.setup_view(self.config)["tools"] if t["name"] == name)


class Status(SetupCase):
    def test_tells_signed_out_signed_in_and_missing_apart(self):
        self.assertEqual(self.tool("claude")["signed_in"], "no")
        (self.tools / "signed-in").touch()
        self.assertEqual(self.tool("claude")["signed_in"], "yes")
        self.assertFalse(self.tool("codex")["is_installed"])

    def test_says_when_node_is_needed_to_install(self):
        self.assertTrue(self.tool("codex")["needs_node"])
        self.assertFalse(self.tool("codex")["can_install"])


class SignIn(SetupCase):
    def test_shows_the_page_and_passes_the_code_on(self):
        self.jobs.sign_in("claude")
        self.wait_for(lambda: self.jobs.view()["claude"]["url"])
        self.assertEqual(self.jobs.view()["claude"]["url"], "https://claude.ai/oauth?x=1")
        self.jobs.submit_code("claude", " good-code ")
        self.assertEqual(self.finished("claude")["state"], "done")
        self.assertEqual(self.tool("claude")["signed_in"], "yes")

    def test_a_wrong_code_fails_readably(self):
        self.jobs.sign_in("claude")
        self.wait_for(lambda: self.jobs.view()["claude"]["url"])
        self.jobs.submit_code("claude", "bad")
        self.assertEqual(self.finished("claude")["state"], "failed")

    def test_cancel_ends_it_and_a_second_step_must_wait(self):
        self.jobs.sign_in("claude")
        with self.assertRaises(RuntimeError):
            self.jobs.test("claude")
        self.jobs.cancel("claude")
        self.assertEqual(self.finished("claude")["message"], "Cancelled.")

    def test_a_code_cannot_carry_extra_lines(self):
        self.jobs.sign_in("claude")
        with self.assertRaises(ValueError):
            self.jobs.submit_code("claude", "one\ntwo")


class Install(SetupCase):
    def test_runs_only_the_catalog_package(self):
        self.add_tool("npm", NPM)
        self.jobs.install("codex")
        self.assertEqual(self.finished("codex")["state"], "done")
        self.assertEqual((self.tools / "npm-args").read_text(), "install -g @openai/codex")
        self.assertTrue(self.tool("codex")["is_installed"])

    def test_refuses_anything_not_in_the_catalog(self):
        with self.assertRaises(ValueError):
            self.jobs.install("evil; rm -rf /")


class TestRun(SetupCase):
    def test_passes_only_when_the_file_is_right(self):
        self.jobs.test("claude")
        self.assertEqual(self.finished("claude")["state"], "done")
        self.assertTrue(self.tool("claude")["test"]["is_passed"])

    def test_claiming_success_without_the_file_fails(self):
        (self.tools / "lazy").touch()
        self.jobs.test("claude")
        self.assertEqual(self.finished("claude")["state"], "failed")
        self.assertFalse(self.tool("claude")["test"]["is_passed"])

    def test_names_a_usage_limit(self):
        (self.tools / "limited").touch()
        self.jobs.test("claude")
        self.assertIn("usage limit", self.finished("claude")["message"])
        self.assertIsNone(self.tool("claude")["test"])  # it was not tested, so it did not fail either

    def test_an_empty_or_broken_file_is_not_a_pass(self):
        self.assertFalse(setup.is_adding_function(""))
        self.assertFalse(setup.is_adding_function("def add(a, b:"))
        self.assertFalse(setup.is_adding_function("def add(a, b):\n    pass\n"))


class Settings(SetupCase):
    def test_creates_the_file_once_and_never_overwrites_it(self):
        self.assertTrue(setup.ensure_local_settings(self.root))
        path = self.root / "lanes.local.yaml"
        self.assertFalse(yaml.safe_load(path.read_text())["lanes"]["claude"]["enabled"])
        path.write_text("worker: me\n")
        self.assertFalse(setup.ensure_local_settings(self.root))
        self.assertEqual(path.read_text(), "worker: me\n")

    def test_a_setting_is_added_then_replaced_and_comments_stay(self):
        setup.ensure_local_settings(self.root)
        save_setting(self.root, "remote", "local-only")
        save_setting(self.root, "remote", "origin")
        text = (self.root / "lanes.local.yaml").read_text()
        self.assertEqual(text.count("remote:"), 1)
        self.assertIn("# Turn on the lanes", text)
        self.assertEqual(load_config(self.root)["remote"], "origin")
        self.assertIn("codex", load_config(self.root)["lanes"])

    def test_pushing_needs_github(self):
        with self.assertRaises(RuntimeError):
            setup.save_publishing(self.config, is_pushing=True)
        setup.save_publishing(self.config, is_pushing=False)
        self.assertEqual(load_config(self.root)["remote"], "local-only")


@unittest.skipIf(os.name == "nt", "the applications menu entry is Linux only")
class Shortcut(SetupCase):
    def test_quotes_a_folder_with_spaces(self):
        self.add_tool("uv", "#!/bin/sh\n")
        with (
            mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(self.parent / "data")}),
            mock.patch.object(setup.sys, "platform", "linux"),
        ):
            setup.add_shortcut(Path("/home/a b/project"))
            text = setup.shortcut_path().read_text()
        self.assertIn('--project "/home/a b/project" data-factory app', text)


if __name__ == "__main__":
    unittest.main()
