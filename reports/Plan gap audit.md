# Plan gap audit: what blocks an end-to-end submission today

**Author:** Antigravity  
**Model:** Google Gemini (Medium)  
**Date:** 2026-12-19

Audited against `docs/plans/`, `reports/`, and the current working tree on branch `feat/P3-handoff-owns-the-check` (273/273 factory unit tests passing).

## 1. The meta-gap: four plans, four different targets

The plans in `docs/plans/` currently pull in four directions at once:

1. **CS591 submission** (`docs/plans/plan.md`, `docs/plans/app-and-handoff.md`): documented repo + 3-minute narrated video of Handoff working.
2. **Next.js / Windows developer alpha** (`docs/plans/end-to-end-product.md`, CTO review): one ticket, Next.js, Claude, Windows, 3+ testers.
3. **Godot intern tester** (`docs/plans/plan.md` "Resume here", `reports/Handoff product audit.md`): stack-agnostic contract for a Godot game.
4. **Full consumer product (P1–P10)** (`docs/plans/end-to-end-product.md`): installers, "Try it" preview, Jira, Docker, OmniRoute, non-coder builds a to-do app.

Because the target kept shifting, **no single end-to-end loop is completely closed yet**.

## 2. Concrete gaps blocking a working end-to-end loop today

### A. Broken or incomplete in the core loop

1. **You cannot Approve locally (the loop dead-ends at `review`).**
   - New setups default to `remote: local-only`, which makes `_can_approve` return `False` (`tools/factory/app_ui/controller.py:458-465`) and `publish()` raise an error (`tools/factory/engine.py:896-901`). Without GitHub + `gh`, finished work can never be approved or merged into `main`.
2. **Dependent tickets never unblock (Bug 3).**
   - `tools/factory/model.py` waits for dependencies to reach `done`, which the YAML queue never sets (`approve` only sets `published`). Any multi-ticket sequence stalls after the first ticket.
3. **Hardcoded to this repository only.**
   - `tools/factory/config.py:10` hardcodes `ROOT = Path(__file__).resolve().parents[2]`. `data-factory app` has no `--project` flag or folder picker.
4. **Uncommitted WIP on `feat/P3-handoff-owns-the-check`.**
   - 14 modified files plus untracked `tools/factory/checks.py`, `tickets.yaml`, `desktop/mise.toml`, and `tools/factory/app_ui/web/workshop/`. Needs to be finalized, verified green, and merged cleanly into `main`.
5. **Python/pandas leaks remain in drafting.**
   - `tools/factory/app_ui/drafting.py:36-38` still tells the drafting AI to write a `pandas.DataFrame` function even though P3 makes Handoff stack-agnostic.

### B. Direct contradictions across the plans

- **Restore vs. reject protected files:** `docs/plans/end-to-end-product.md:196-199, 500` still says to *restore* edited tests/configs before checking, whereas `docs/plans/p3-handoff-owns-the-check.md:5-7` corrects this to *reject, don't restore*.
- **Claude `--permission-mode auto`:** `docs/plans/end-to-end-product.md:218` makes `auto` the default, while `reports/Handoff architecture audit.md:30` flags it as a security regression (allows pushes and out-of-repo reads) and recommends staying on `acceptEdits` + an explicit test allow-rule.
- **Two UIs with missing halves:** The browser app (`tools/factory/app_ui/web/`) has Setup and Approve; the Tauri desktop app (`desktop/`) has neither and is not packaged (`reports/Handoff architecture audit.md:40-42`).
- **Planned but 0% built:** "Try it" live preview, per-acceptance-line mutation proof ("break code on purpose"), AI-proposed contracts, Jira UI, Docker host-check isolation, OmniRoute, installers/auto-updater, and the final CS591 video (`docs/plans/app-and-handoff.md:17-19`).

### C. Security/reliability holes still open in code

From `reports/Handoff architecture audit.md:58-78` (only relevant to claims made in the submission):

- `GET /` embeds the live session token in HTML, so a local agent could curl it and self-approve.
- Agents inherit the full `os.environ` (including `ANTHROPIC_API_KEY`, `GH_TOKEN`, `JIRA_API_TOKEN`).
- Process-tree cleanup on normal exit / crash still leaves orphaned descendants possible.

## 3. Recommended scope for a same-day submission

Lock onto the **browser app (`data-factory app` / `data-factory demo --app`)** doing **one complete loop flawlessly**:

> **Draft/Create ticket → Start → AI builds in isolated worktree → Handoff's own `checks.py` verifies the exact commit in a clean copy (0 tokens, tamper-proof) → Approve merges the verified commit to `main` (locally, or PR if GitHub is configured) & unblocks dependent tickets.**

### Checklist to finish today

1. **Finish & verify `feat/P3-handoff-owns-the-check`** — confirm all unit tests (currently 273/273 passing) + `gate all` pass, clean up stray untracked files (`tickets.yaml`, etc.), remove `pandas.DataFrame` hardcoding in `drafting.py`, and fix the stale "restore vs reject" note in `docs/plans/end-to-end-product.md`.
2. **Implement Local Approve + fix Bug 3** — allow Approve to fast-forward/merge the verified `ready_commit` into `main` when `remote: local-only` (keeping the GitHub PR path when a remote exists), and mark approved tickets `done` so dependent tickets actually start.
3. **(Optional) Add `--project <path>` to `data-factory app`** — only if demonstrating on an external project folder.
4. **Run a full live end-to-end rehearsal** — `data-factory demo --app` (and one real ticket if filming live footage) + `python tools/gate.py all` on a clean `main` branch.

### Cut completely for today

Tauri desktop app and installers, "Try it" preview, AI-proposed contracts, mutation testing, Jira, Docker, OmniRoute, and Windows packaging.
