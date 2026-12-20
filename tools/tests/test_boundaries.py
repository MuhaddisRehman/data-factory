"""Test suites stay apart. App tests (tests/) are copied into projects without the factory's tests,
so they may not import `tools` at all; factory tests share code through tools/tests/support, never
by importing another test module. Static imports only: an `importlib` call is not seen here.
Run: python -m unittest tools.tests.test_boundaries -v
"""
import ast
import unittest
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP_TESTS = ROOT / "tests"
FACTORY_TESTS = ROOT / "tools" / "tests"


def imported_names(source: str, package: str) -> list[tuple[int, str]]:
    """(line, module) for every static import. `from a import b` gives both `a` and `a.b`, since `b`
    may be a module. Relative imports are resolved against `package`."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [(node.lineno, alias.name) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            parts = package.split(".")[: len(package.split(".")) - node.level + 1] if node.level else []
            base = ".".join(parts + ([node.module] if node.module else []))
            found += [(node.lineno, base)] if base else []
            found += [(node.lineno, f"{base}.{alias.name}" if base else alias.name) for alias in node.names]
    return found


def is_factory_module(name: str) -> bool:
    return name == "tools" or name.startswith("tools.")  # not `toolshed`


def is_test_module(name: str) -> bool:
    parts = name.split(".")
    return parts[:2] == ["tools", "tests"] and len(parts) > 2 and parts[2].startswith("test_")


def violations(folder: Path, is_forbidden: Callable[[str], bool]) -> list[str]:
    problems = []
    for path in sorted(folder.rglob("*.py")):
        relative = path.relative_to(ROOT)
        package = ".".join(relative.parent.parts)
        reported = set()
        for line, name in imported_names(path.read_text(encoding="utf-8"), package):
            if is_forbidden(name) and line not in reported:
                reported.add(line)
                problems.append(f"{relative.as_posix()}:{line} imports {name}")
    return problems


class Boundaries(unittest.TestCase):
    def test_app_tests_do_not_import_the_factory(self) -> None:
        problems = violations(APP_TESTS, is_factory_module)
        self.assertEqual(problems, [], "app tests run in projects without tools/: " + "; ".join(problems))

    def test_factory_tests_do_not_import_other_test_modules(self) -> None:
        problems = violations(FACTORY_TESTS, is_test_module)
        self.assertEqual(problems, [], "share helpers via tools/tests/support: " + "; ".join(problems))


class ImportChecker(unittest.TestCase):
    """The checker itself, on inline source."""

    def forbidden(self, source: str, is_forbidden: Callable[[str], bool], package: str = "tests") -> list[int]:
        return sorted({line for line, name in imported_names(source, package) if is_forbidden(name)})

    def test_every_static_form_of_a_factory_import_is_caught(self) -> None:
        for source in ("import tools", "import tools.factory", "import tools.tests.test_saving_work as helpers",
                       "from tools import factory", "from tools.tests import test_saving_work",
                       "if True:\n    from tools.factory.model import protect_violations"):
            with self.subTest(source=source):
                self.assertTrue(self.forbidden(source, is_factory_module))

    def test_other_imports_are_allowed_in_app_tests(self) -> None:
        for source in ("import toolshed", "import toolshed.tools", "from app import smoke", "import pandas as pd",
                       "from tests_helpers import tools"):
            with self.subTest(source=source):
                self.assertEqual(self.forbidden(source, is_factory_module), [])

    def test_importing_another_factory_test_module_is_caught(self) -> None:
        for source, package in (("from tools.tests.test_saving_work import SavingWorkCase", "tools.tests"),
                                ("from tools.tests import test_saving_work", "tools.tests"),
                                ("import tools.tests.test_saving_work", "tools.tests"),
                                ("from .test_saving_work import WRITE", "tools.tests"),
                                ("from . import test_saving_work", "tools.tests"),
                                ("from ..test_saving_work import WRITE", "tools.tests.support")):
            with self.subTest(source=source):
                self.assertTrue(self.forbidden(source, is_test_module, package))

    def test_support_and_tool_fakes_are_allowed_in_factory_tests(self) -> None:
        for source in ("from tools.tests.support.repository import SavingWorkCase",
                       "from tools.tests.fake_tools import add_tool", "from tools.tests import support",
                       "from .support.repository import WRITE", "from tools.factory.model import Ticket"):
            with self.subTest(source=source):
                self.assertEqual(self.forbidden(source, is_test_module, "tools.tests"), [])

    def test_a_violation_names_the_file_and_line(self) -> None:
        self.assertEqual(imported_names("import os\n\nimport tools.factory", "tests")[1], (3, "tools.factory"))


if __name__ == "__main__":
    unittest.main()
