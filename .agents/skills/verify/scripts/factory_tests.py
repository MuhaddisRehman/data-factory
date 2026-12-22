"""Run every factory test module in its own process, a few at a time. Fails if any module fails."""

from __future__ import annotations

import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
MODULES_AT_ONCE = 4
RAN_PATTERN = re.compile(r"^Ran (\d+) tests?", re.MULTILINE)


def run_module(name: str) -> tuple[str, int, int, str]:
    """The module's name, exit code, number of tests run, and output."""
    result = subprocess.run(
        [sys.executable, "-m", "unittest", f"tools.tests.{name}"],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    )
    ran = RAN_PATTERN.search(result.stdout)
    return name, result.returncode, int(ran.group(1)) if ran else 0, result.stdout


def main() -> int:
    names = sorted(path.stem for path in (ROOT / "tools" / "tests").glob("test_*.py"))
    if not names:
        print("No factory test modules found.")
        return 1
    total = 0
    failed = []
    with ThreadPoolExecutor(MODULES_AT_ONCE) as pool:
        for name, code, count, output in pool.map(run_module, names):
            total += count
            is_ok = code == 0 and count > 0
            print(f"{'ok  ' if is_ok else 'FAIL'} {name}: {count} tests", flush=True)
            if not is_ok:
                failed.append(name)
                print(output)
    print(f"{total} tests in {len(names)} modules. Failed: {', '.join(failed) or 'none'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
