from __future__ import annotations

import pytest

from tools.factory.model import protect_violations
from tools.tests.test_saving_work import SavingWorkCase

PROTECTED_FILES = ("factory.yaml", "lanes.local.yaml")


@pytest.mark.parametrize("filename", PROTECTED_FILES)
def test_implementation_cannot_edit_factory_files_without_check_settings(filename: str) -> None:
    assert protect_violations("impl", [filename], check_settings=[])


@pytest.mark.parametrize("filename", PROTECTED_FILES)
def test_test_patterns_cannot_override_factory_protection(filename: str) -> None:
    assert protect_violations("tests", [filename], tests=["*"], check_settings=[])


class TestProtectedRenames(SavingWorkCase):
    def test_dispatcher_rejects_moving_the_contract_to_an_allowed_path(self) -> None:
        self.set_identity()
        self.git("config", "diff.renames", "true")
        (self.project / "factory.yaml").write_text("contract: {}\n")
        self.git("add", "factory.yaml")
        self.git("commit", "-m", "Add project contract")

        result = self.run_agent(
            "from pathlib import Path\nPath('factory.yaml').rename('feature.txt')",
            max_attempts=1,
        )

        self.assertEqual(result, "needs_human")
        self.assertIn("edited protected files", "\n".join(self.log))
