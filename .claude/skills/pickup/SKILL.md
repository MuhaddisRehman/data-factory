---
name: pickup
description: Resume work on data-factory (CS591 final project) in a fresh session. Use when the user says "pickup", "resume", "where was I" or starts a new session on this repo.
---

# Pickup: resume data-factory work

The plan and the running progress log live in `docs/plans/plan.md`. It is the single source of
truth; this skill only says how to read it and how to hand off again.

## 1. Load state (read only, no tokens spent on agents)

1. Read `docs/plans/plan.md` fully: **Status**, **Resume here**, the current stage, **Timeline**,
   **Risks** and **Open**.
2. Run:
   ```
   git status --short
   git log --oneline -10
   ```
   Flag any uncommitted work or commits newer than the ones named in Status.
3. Check the repo still works (all through `uv run`; system python lacks PyYAML):
   ```
   uv sync
   uv run python -m unittest discover -s tools/tests -t .
   uv run python tools/gate.py all
   ```
   Do not run `tools/doctor.py` unless needed: it creates `lanes.local.yaml` (delete it after).

## 2. Report to the user

Keep it short:
- Today's date vs the deadline (Sun 2026-12-13 23:59, internal target 20:00) and where the
  Timeline says he should be by now.
- What is done, what is next (the first item under "Resume here"), and test/gate results.
- Open questions still waiting on him (teacher's reply, who writes which stage).

Then ask which step to start. Do not start work before he says so.

## 3. Rules while working

- **Ask before anything that spends subscription quota**: real `claude` / `codex` runs, factory
  runs with lanes enabled, A/B/C experiment rounds.
- **Ask before** creating the public GitHub repo, pushing, or enabling lanes in `factory.yaml`.
- Commits only when asked. Format `<type>(<scope>): <subject>`, lowercase, max 72 chars.
  **Never** add a Co-Authored-By or any AI attribution line.
- Verify claims (CLI output fields, numbers, prices) from a real run or primary source before
  writing them into code or the README; label estimates as estimates.
- He must be able to explain every part in a viva: when Claude writes code, say what it does and
  which design choices he should be ready to defend.
- Before going public: secret scan (`.env`, `lanes.local.yaml`, tokens, Jira URLs, personal email).

## 4. Hand off at the end of a session

When he says he is stopping (or asks to save progress):
1. Update **Status** and **Resume here** in `docs/plans/plan.md`: what got done (with commit
   hashes), the exact next step, new gotchas, anything waiting on him.
2. Tick finished rows in the Timeline; add new risks or open items.
3. Offer to commit it as `docs(plan): record progress ...`.
