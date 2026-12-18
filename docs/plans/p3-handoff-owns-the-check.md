# Plan: move the check out of the user's project (first code step of the contract)

Branch: `feat/P3-handoff-owns-the-check`, made from `test/A1-regression-suite` (PR #3). Becomes PR #4.

## A correction to the plan doc first
- I proposed "put tests and check settings back to their base version before `check`". With A1's clean copy of the exact commit, every change the agent made is in the diff, and the diff rule already rejects edits to those files. Restoring them would only *hide* the edit, and the AI would never be told what it did wrong.
- So: **reject, don't restore.** I'll fix that paragraph in `end-to-end-product.md`.

## What changes
1. **New `tools/factory/checks.py`, owned by Handoff.** It runs each check command as an argument list in a folder: exit code, error markers, short output. The code is moved from `gate.py` (`_run`, `_short`, `run_check`).
2. **The engine calls `checks.run_all(contract, clean_copy)` in-process.** It no longer runs `python tools/gate.py` from inside the copy. `gate_command` leaves `factory.yaml`, and the code that judges the work never comes from the folder it judges.
3. **The contract replaces `stack:` in `factory.yaml`**, with `setup` (list, optional), `checks` (named commands, each with an optional `fix`), `try` (optional), `tests` (patterns) and `check_settings` (patterns). The old `source_dir`/`tests_dir` go; `tests_dir` becomes `tests: ["tests/*"]`.
4. **The protect rule uses patterns**, not a folder prefix:
   - impl tickets may not touch `tests` or `check_settings` files;
   - tests tickets may touch only `tests` files.
   - `PROTECTED` shrinks to files that steer any agent in any stack: `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.claude/*`, `.mcp.json`, `.github/*`, `.husky/*` (from the audit).
   - This repo's own `tools/*`, `factory.yaml`, `pyproject.toml` and `uv.lock` move into its own `check_settings`.
5. **`{python}` is removed (bug 14).** Commands run with the `python` found on PATH, which is the project's own Python. Under `uv run`, in tests and CI, that is the venv's, so nothing changes for this repo. In a packaged Handoff it is no longer Handoff's own executable.
6. **The prompt names no language.** `model.py` writes "Before finishing, run the project's check: <the test command>", not "python tools/gate.py test".
7. **`tools/gate.py` stays as this repo's own command** for people and CI. It becomes a thin wrapper over `checks.py` and the protect rule. No user project needs it.

## Out of scope (next steps)
- Contract saved in app data
- "Open a folder" (`--project`)
- The AI proposing the contract
- `setup` per copy with a cached install
- `try`
- Generic drafting template
- Local approve

## Tests (no quota spent)
- The 17 false-ready tests and all 263 others keep passing; fixtures move from `gate_command` to the contract.
- New tests:
  - a planted `tools/gate.py` in the project has no effect on the result;
  - a non-Python fake project (shell-script check) goes from ticket to review;
  - an impl ticket that edits a file matching `*.test.ts` is rejected;
  - `{python}` in a contract is refused with a clear message.
- Files hit: `engine.py`, `config.py`, `model.py`, `gate.py`, `factory.yaml`, `bench.py`, `drafting.py` (one line), plus the fixtures in `test_saving_work.py` (11 uses), `test_end_to_end.py`, `test_working_ais.py`, `test_false_ready.py` and `test_rules.py`.

## Viva points
- Why the judge must not live in the folder it judges.
- Why reject rather than restore.
- Why PATH `python` rather than `sys.executable`.
- Why patterns rather than a tests folder.
