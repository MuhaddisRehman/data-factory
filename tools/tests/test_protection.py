"""Agents may not edit the rules they are graded by, however the change reaches the commit.
Run: python -m unittest tools.tests.test_protection -v
"""
import unittest

from tools.factory.model import protect_violations
from tools.tests.support.repository import SavingWorkCase

PROTECTED_FILES = ("factory.yaml", "lanes.local.yaml")
GRADED_BY = "agents may not edit the rules they are graded by"


class ProtectedFileRules(unittest.TestCase):
    def test_implementation_cannot_edit_factory_files_without_check_settings(self) -> None:
        for filename in PROTECTED_FILES:
            with self.subTest(filename=filename):
                violations = protect_violations("impl", [filename], check_settings=[])
                self.assertEqual(violations, [f"{filename}: {GRADED_BY}"])

    def test_test_patterns_cannot_override_factory_protection(self) -> None:
        for filename in PROTECTED_FILES:
            with self.subTest(filename=filename):
                violations = protect_violations("tests", [filename], tests=["*"], check_settings=[])
                self.assertEqual(violations, [f"{filename}: {GRADED_BY}"])


class ProtectedRenames(SavingWorkCase):
    def test_dispatcher_rejects_moving_the_contract_to_an_allowed_path(self) -> None:
        self.set_identity()
        self.git("config", "diff.renames", "true")
        (self.project / "factory.yaml").write_text("contract: {}\n")
        self.git("add", "factory.yaml")
        self.git("commit", "-m", "Add project contract")

        result = self.run_agent("from pathlib import Path\nPath('factory.yaml').rename('feature.txt')",
                                max_attempts=1)

        self.assertEqual(result, "needs_human")
        self.assertIn("edited protected files", "\n".join(self.log))


if __name__ == "__main__":
    unittest.main()
