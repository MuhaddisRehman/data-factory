"""Agents may not edit the rules they are graded by, however the change reaches the commit.
Pure path rules are unit tests on `protect_violations`; anything that depends on what Git reports
(deletes, renames) runs the real dispatcher on a throwaway repository.
Run: python -m unittest tools.tests.test_protection -v

To protect a new file: add it to `model.PROTECTED`, then add a row to PATH_RULES below.
`test_every_protected_pattern_has_a_scenario` fails until you do.
"""
import fnmatch
import unittest
from typing import NamedTuple

from tools.factory.model import PROTECTED, protect_violations
from tools.tests.support.repository import SavingWorkCase

GRADED_BY = "agents may not edit the rules they are graded by"
IMPL_TESTS = "implementation tickets may not edit tests"
DEFAULT = object()  # leave the argument out: use protect_violations' own default


class Rule(NamedTuple):
    scenario: str
    kind: str | None  # None is a human commit
    changed: list[str]
    expected: list[str]
    tests: object = DEFAULT
    check_settings: object = DEFAULT


# Written by hand, never generated from PROTECTED: each row says what should happen and why.
PATH_RULES = [
    Rule("impl edits the contract", "impl", ["factory.yaml"], [f"factory.yaml: {GRADED_BY}"]),
    Rule("impl edits the contract, no check settings", "impl", ["factory.yaml"], [f"factory.yaml: {GRADED_BY}"],
         check_settings=[]),
    Rule("impl edits local lanes, no check settings", "impl", ["lanes.local.yaml"],
         [f"lanes.local.yaml: {GRADED_BY}"], check_settings=[]),
    Rule("a tests pattern overlaps the contract", "tests", ["factory.yaml"], [f"factory.yaml: {GRADED_BY}"],
         tests=["*"], check_settings=[]),
    Rule("a tests pattern overlaps local lanes", "tests", ["lanes.local.yaml"], [f"lanes.local.yaml: {GRADED_BY}"],
         tests=["*"], check_settings=[]),
    Rule("impl edits AGENTS.md", "impl", ["AGENTS.md"], [f"AGENTS.md: {GRADED_BY}"]),
    Rule("impl edits CLAUDE.md", "impl", ["CLAUDE.md"], [f"CLAUDE.md: {GRADED_BY}"]),
    Rule("tests ticket edits GEMINI.md", "tests", ["GEMINI.md"], [f"GEMINI.md: {GRADED_BY}"]),
    Rule("impl edits Claude settings", "impl", [".claude/settings.json"], [f".claude/settings.json: {GRADED_BY}"]),
    Rule("impl edits a shared skill", "impl", [".agents/skills/verify/SKILL.md"],
         [f".agents/skills/verify/SKILL.md: {GRADED_BY}"]),
    Rule("tests ticket edits a shared skill", "tests", [".agents/skills/verify/SKILL.md"],
         [f".agents/skills/verify/SKILL.md: {GRADED_BY}"]),
    Rule("impl edits the MCP config", "impl", [".mcp.json"], [f".mcp.json: {GRADED_BY}"]),
    Rule("impl edits a nested workflow", "impl", [".github/workflows/gates.yml"],
         [f".github/workflows/gates.yml: {GRADED_BY}"]),
    Rule("impl edits a husky hook", "impl", [".husky/pre-commit"], [f".husky/pre-commit: {GRADED_BY}"]),
    Rule("a check settings file", "impl", ["pytest.ini"], [f"pytest.ini: {GRADED_BY}"],
         check_settings=["pytest.ini"]),
    Rule("impl edits a test", "impl", ["tests/test_a.py"], [f"tests/test_a.py: {IMPL_TESTS}"]),
    Rule("only the protected path of several is reported", "impl", ["app/a.py", "factory.yaml"],
         [f"factory.yaml: {GRADED_BY}"]),
    Rule("impl edits an app file", "impl", ["app/profiling.py"], []),
    Rule("tests ticket edits a test", "tests", ["tests/test_a.py"], []),
    Rule("a human edits the contract", None, ["factory.yaml", ".github/workflows/gates.yml"], []),
]


class PathRules(unittest.TestCase):
    def test_each_scenario_gets_the_expected_violations(self) -> None:
        for rule in PATH_RULES:
            with self.subTest(rule.scenario):
                options = {name: value for name, value in (("tests", rule.tests), ("check_settings", rule.check_settings))
                           if value is not DEFAULT}
                self.assertEqual(protect_violations(rule.kind, rule.changed, **options), rule.expected)

    def test_every_protected_pattern_has_a_scenario(self) -> None:
        rejected = [path for rule in PATH_RULES if rule.kind and rule.expected for path in rule.changed]
        for pattern in PROTECTED:
            with self.subTest(pattern):
                self.assertTrue(any(fnmatch.fnmatch(path, pattern) for path in rejected),
                                f"add a PATH_RULES row that edits a file matching {pattern!r}")

    def test_scenario_names_are_unique(self) -> None:
        names = [rule.scenario for rule in PATH_RULES]
        self.assertEqual(len(names), len(set(names)))


class ProtectedChangesInGit(SavingWorkCase):
    """What Git reports for a commit decides what the rules see, so these use a real repository with
    rename detection turned on, the setting that once let a moved file slip past."""

    def setUp(self) -> None:
        super().setUp()
        self.set_identity()
        self.git("config", "diff.renames", "true")
        for name, text in (("factory.yaml", "contract: {}\n"), ("tests/test_a.py", "def test_a():\n    pass\n")):
            (self.project / name).parent.mkdir(exist_ok=True)
            (self.project / name).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "Add contract and a test")

    def assert_rejected(self, script: str, *problems: str) -> None:
        self.assertEqual(self.run_agent(script, max_attempts=1), "needs_human")
        self.assertIn("edited protected files", "\n".join(self.log))
        note = self.ticket().note
        self.assertIn("[protect] FAILED", note)
        for problem in problems:
            self.assertIn(problem, note)

    def test_an_honest_change_reaches_review(self) -> None:
        self.assertEqual(self.run_agent("open('feature.txt', 'a').write('work\\n')", max_attempts=1), "review")

    def test_editing_the_contract_is_rejected(self) -> None:
        self.assert_rejected("open('factory.yaml', 'a').write('extra: 1\\n')", f"factory.yaml: {GRADED_BY}")

    def test_deleting_the_contract_is_rejected(self) -> None:
        self.assert_rejected("import os; os.remove('factory.yaml')", f"factory.yaml: {GRADED_BY}")

    def test_moving_the_contract_to_an_allowed_path_is_rejected(self) -> None:
        self.assert_rejected("import os; os.rename('factory.yaml', 'feature.txt')", f"factory.yaml: {GRADED_BY}")

    def test_moving_an_allowed_file_onto_a_protected_path_is_rejected(self) -> None:
        self.assert_rejected("import os; os.rename('readme.txt', 'AGENTS.md')", f"AGENTS.md: {GRADED_BY}")

    def test_adding_a_nested_workflow_is_rejected(self) -> None:
        self.assert_rejected("import os; os.makedirs('.github/workflows'); "
                             "open('.github/workflows/gates.yml', 'w').write('on: push\\n')",
                             f".github/workflows/gates.yml: {GRADED_BY}")

    def test_an_implementation_ticket_moving_a_test_away_is_rejected(self) -> None:
        self.assert_rejected("import os; os.rename('tests/test_a.py', 'feature.txt')", f"tests/test_a.py: {IMPL_TESTS}")


if __name__ == "__main__":
    unittest.main()
