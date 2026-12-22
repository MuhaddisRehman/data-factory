---
name: verify
description: Check that a change to Handoff (the data-factory repo) really works by choosing the right test suites and running the real app without touching the user's settings or spending AI quota. Use before calling work done, or when the user asks to test, verify or run the app. Not for factory tickets.
---

# Verify a change

On a factory ticket (`.factory/task.md` exists), run only `python tools/gate.py test`, as `AGENTS.md`
says. This skill is for work outside the factory. Run everything from the repository root.

## 1. Run the checks for what changed

| Changed | Run |
| --- | --- |
| Anything | `uv run data-factory gate all` |
| Python in `tools/` or `analytics/`, or `factory.yaml` | `uv run python .agents/skills/verify/scripts/factory_tests.py` |
| `desktop/src`, `desktop/tests` | in `desktop/`: `pnpm lint`, `pnpm test`, `pnpm build` |
| `desktop/src-tauri` | in `desktop/src-tauri/`: `cargo fmt --check`, `cargo clippy --all-targets -- -D warnings`, `cargo test` |

`gate all` does **not** include the factory tests. A green gate alone says little about `tools/`.

The script runs every factory test module, four at a time. If a module fails, run it alone before
deciding it is a real failure: `uv run python -m unittest tools.tests.<module>`. CI runs the same
tests in one process: `uv run python -m unittest discover -s tools/tests -t .`

`docs/TESTING.md` says where a new test belongs.

## 2. Try it in the real app

Do this for any change a user can see. The demo uses simulated agents and spends no AI quota.
Create two new, empty temporary folders, and set `HANDOFF_HOME` to one of them so Handoff does not
read or write the user's own settings:

```
HANDOFF_HOME=<temporary folder> uv run data-factory demo --app --no-browser --dir <empty folder>
```

In PowerShell, set `$env:HANDOFF_HOME` first. Open the address it prints and go through the changed
steps as a user would, including one failure case. Look for errors in the page and the terminal.
Stop the app you started when you finish.

The app outside the demo can call real AIs. Ask before clicking anything that starts one.
The browser app is not the desktop app: installers, the folder picker and restarts need a real
desktop build.

## 3. Report

- **Passed:** each command and its result, with test counts.
- **Tried:** the steps you took in the app and what you saw.
- **Failed:** the output, and whether it also fails without your change.
- **Not verified:** everything you did not run, such as Windows, the desktop build or a real AI.

Never say "all tests pass" when you ran only some of them.
