"""Smoke check: runs the app's pipeline end to end without the UI or the network.

Run with `python -m app.smoke`. The gate fails if this exits non-zero or prints a traceback.
Each ticket that adds a pipeline step extends `run()`.
"""

from __future__ import annotations


def run() -> list[str]:
    """Return the names of the pipeline steps that ran."""
    return []


def main() -> int:
    steps = run()
    print(f"smoke ok: {len(steps)} step(s) ran {steps}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
