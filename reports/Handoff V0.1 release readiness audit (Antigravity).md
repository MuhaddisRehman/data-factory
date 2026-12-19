# Handoff V0.1 release readiness audit (Antigravity)

| Audit detail | Value |
| --- | --- |
| Author | Antigravity (Google DeepMind) |
| Model | Google Gemini (Medium) |
| Reasoning effort setting | Medium |
| Review scope | Handoff desktop and browser apps and Data Factory engine: worktree creation, agent execution, verification, evidence display, approval, application to the target branch, and recovery |
| Date | 2026-12-19 |
| Repository revision | `main` at `d2f0260` |
| Method | Code trace from the actual app entry points, local test runs (274 Python tests, 45 desktop Vitest tests, `tools/gate.py all`, desktop lint), and targeted read-only verification probes. No tracked files edited, no commits, no live provider credentials |

## Verdict: NO-GO for V0.1

The core engine has solid foundations—isolated per-ticket git worktrees, clean-worktree commit verification (`_run_checks_on`), process-group cleanup, `no_push_environment`, and 274 passing Python tests + 45 passing desktop Vitest tests—but V0.1 is blocked by three release-critical gaps:

1. **Verification evidence is discarded on pass**, and neither UI lets a user inspect evidence, reject a ready ticket, or apply a change locally to the target branch (the Desktop UI cannot even approve).
2. **Empty `contract.checks`, all-skipped tests, and failed `git diff` silently pass verification.**
3. **Stale verification is not invalidated when the target branch (`main`) advances**, and verifier settings (`factory.yaml`, `pyproject.toml`, `pytest.ini`, etc.) are unprotected by default on non-demo projects.

---

## End-to-End Trace (Entry Point → Target Branch)

- **Entry points:**
  - **Desktop app:** [main.rs](../desktop/src-tauri/src/main.rs) → [lib.rs:17-37](../desktop/src-tauri/src/lib.rs#L17-L37) → [engine.rs:191-220](../desktop/src-tauri/src/engine.rs#L191-L220) spawns `uv run data-factory serve --demo` (debug) or `factory-engine serve` (release, no `--project` flag → defaults to repo `ROOT` in [config.py:10,45](../tools/factory/config.py#L10)), then [app.tsx](../desktop/src/app.tsx) connects over SSE `/api/events`.
  - **Web app:** `data-factory app` ([__main__.py:120-126](../tools/factory/__main__.py#L120-L126)) → [server.py:337-359](../tools/factory/app_ui/server.py#L337-L359) serving [index.html](../tools/factory/app_ui/web/index.html) + [app.js](../tools/factory/app_ui/web/app.js).
- **Ticket lifecycle:**
  1. **Worktree creation:** `Dispatcher._process` ([engine.py:591-615](../tools/factory/engine.py#L591-L615)) fetches `remote`, resolves `base_ref` (`origin/main`, `main`, or `covered.branch`), and runs `git worktree add -B agent/<lane>/<key>-<kind> <path> <resume_ref or base_ref>`.
  2. **Agent execution:** Writes `.factory/task.md` ([engine.py:655-659](../tools/factory/engine.py#L655-L659)), runs `lane["command"]` with `no_push_environment` (or Docker if configured), and stages everything except `.factory/` via `_stage_work` ([engine.py:418-429](../tools/factory/engine.py#L418-L429)).
  3. **Verification:** `_check_work` ([engine.py:762-795](../tools/factory/engine.py#L762-L795)) runs `fix_cmds` in the agent worktree, commits onto `branch`, checks `protect_violations` on `git diff --name-only <base_ref>...HEAD`, then checks out `commit = HEAD` into a detached `<path>-check` worktree and runs `checks.run_all(self.contract, check, self.runner)` ([engine.py:797-814](../tools/factory/engine.py#L797-L814)).
  4. **Evidence display:** On pass, `out` (check output) is discarded ([engine.py:788-792](../tools/factory/engine.py#L788-L792)). `_hand_off` persists only `status: review`, `branch`, `ready_commit`, and a static text `note` ([engine.py:876-887](../tools/factory/engine.py#L876-L887)).
  5. **Approval & application:** Web UI calls `POST /api/tickets/approve` → `Controller.approve` ([controller.py:467-486](../tools/factory/app_ui/controller.py#L467-L486)) → `Dispatcher.publish` ([engine.py:896-922](../tools/factory/engine.py#L896-L922)), which **only** runs `git push` + `gh pr create`. **Nothing in Handoff merges or applies commits to the target branch (`main`).**
- **Generic vs. demo-specific behavior:**
  - *Generic:* Worktree isolation, clean-commit detached checkout, `no_push_environment`, `ready_commit` pin on `publish()`, `PROTECTED` (7 agent-instruction paths in [model.py:12-20](../tools/factory/model.py#L12-L20)), `DEFAULT_CONTRACT` ([config.py:19-27](../tools/factory/config.py#L19-L27)).
  - *Demo-specific (CSV profiling fixture):* The actual checks (`lint`, `format`, `test`, `smoke`), `error_markers`, and the 16 `check_settings` patterns (`tools/*`, `factory.yaml`, `pyproject.toml`, `conftest.py`, `pytest.ini`, `ruff.toml`, etc.) live only in this repo's [factory.yaml:10-31](../factory.yaml#L10-L31). Drafting templates in [drafting.py:30-39,68-74](../tools/factory/app_ui/drafting.py#L30-L39) also hardcode `pandas.DataFrame` and `app/profiling.py` guidance.

---

## Priority Questions Answered

### 1. Exact Revision

- **What gets tested / shown / approved / applied:**
  - **Tested:** Exact committed tree `commit = HEAD` checked out into a clean detached worktree `<path>-check` ([engine.py:787-814](../tools/factory/engine.py#L787-L814)). Working-tree leftovers (untracked, `.gitignore`d, `skip-worktree`, background rewrites) are excluded.
  - **Shown:** Neither UI displays the `ready_commit` SHA, `base_ref` SHA, diff, or check output.
  - **Approved:** `Dispatcher.publish` verifies `git rev-parse refs/heads/<branch> == ticket.ready_commit` and pushes `<commit>:refs/heads/<branch>` ([engine.py:902-906](../tools/factory/engine.py#L902-L906)).
  - **Applied:** Not implemented locally; only pushed to remote + PR opened.
- **Can stale evidence appear valid?** **Yes:**
  - **Target branch (`main`) moves:** No `base_commit` SHA is recorded at verification or checked at approval. If `main` advances after verification, `can_approve` stays `true` and `publish()` pushes and opens a PR with stale verification.
  - **Ticket branch moves:** `Controller._can_approve` ([controller.py:458-465](../tools/factory/app_ui/controller.py#L458-L465)) never compares `ready_commit` to `refs/heads/<branch>`, so the UI keeps showing `Ready for review` + `Approve` until click-time failure.
  - **Retry / handoff:** `YamlQueue.release` ([queues.py:116-119](../tools/factory/queues.py#L116-L119)) does not clear `ready_commit` or `published`; `_hand_off` ([engine.py:876](../tools/factory/engine.py#L876)) has a `checked or tip` fallback if `checked_commits` is ever absent.
- **Where re-verification is required:** Before approval/application whenever `refs/heads/<branch> != ready_commit` OR `rev-parse <main> != verified_base_commit` (including after any retry/handoff or another ticket merging to `main`).

### 2. Independent Checks

- **Missing / empty / skipped / launch-failure / timeout:**
  - *Missing or empty `contract.checks`:* **Fails open** (`all([]) == True` → `GATES PASSED`).
  - *Skipped tests:* **Fails open** — `pytest` exits `0` when all tests are skipped (e.g., via `tests/conftest.py`, which [model.py:40](../tools/factory/model.py#L40) explicitly exempts from `check_settings`).
  - *Fail to launch:* Fails closed (`FileNotFoundError` → exit `127`, [engine.py:111-112](../tools/factory/engine.py#L111-L112), [checks.py:34-35](../tools/factory/checks.py#L34-L35)).
  - *Timeout:* Fails closed (exit `124`, process group killed in [engine.py:118-126](../tools/factory/engine.py#L118-L126)).
- **Governance of verifier settings & protected files:** Partially isolated (checks run from Handoff's process via `checks.py`, not the repo's script), **but** `factory.yaml` is loaded from the target repo's working tree ([config.py:45-54](../tools/factory/config.py#L45-L54)), `factory.yaml` itself is **not** in `model.PROTECTED`, `DEFAULT_CONTRACT["check_settings"]` is `[]`, and `fix_cmds` run on the agent's worktree *before* `protect_violations` ([engine.py:766-786](../tools/factory/engine.py#L766-L786)).
- **UI distinction (agent claims vs. automated evidence vs. unchecked criteria vs. human review):** **None.** Neither UI displays check results, acceptance criteria, diff, or agent output for `review` tickets.

### 3. Approval and Recovery

- **What changes the target project & what enforces approval:**
  - Local target branch (`main`) is **never** modified by Handoff.
  - Remote repo is modified by `Dispatcher.publish` (`git push` + `gh pr create`), enforced by `Controller.approve` **unless** `push_before_approval: true` is set, which bypasses approval completely ([engine.py:310,879-884](../tools/factory/engine.py#L310)).
- **Rejection / cancellation / merge conflict / restart:**
  - *Rejection:* **Not implemented** (no endpoint, no UI button; `retry()` rejects `status == "review"` at [controller.py:449-452](../tools/factory/app_ui/controller.py#L449-L452)).
  - *Cancellation:* `stop` (graceful) and `stop-now` (kills process groups, saves unfinished work to branch, re-queues ticket) exist in backend + Web UI; Desktop UI only wires `stop`, not `stop-now`.
  - *Merge conflict:* **Unhandled** (no local merge or `merge-tree` check before approval/push).
  - *Restart between verification and approval:* `tickets.yaml` keeps `status: review` and `ready_commit`, so remote approval still works after restart, **but** in-memory `log_lines` vanish (zero check evidence remains).
- **Disconnected / unimplemented UI paths:**
  - **Desktop UI (`desktop/src/`):** No approval button (`/api/tickets/approve` never called), no rejection, no evidence/diff viewer, no `/api/stop-now`, no Setup view (`/api/setup*`), no project selector (debug hardcoded to `--demo`, release defaults to `ROOT`).
  - **Web UI (`tools/factory/app_ui/web/`):** No local apply/merge (local-only mode hides `Approve` completely), no rejection, no evidence/diff/acceptance panel.

---

## Top 5 Findings (Ranked by Release Impact)

### 1. [Blocker — Confirmed] Verification evidence is discarded and the review/approval/apply loop is incomplete in both UIs

- **User-visible consequence:** Users cannot see *what* checks ran, *what* changed, or *which* commit they are approving. Desktop users cannot approve or reject at all; Web UI users in default local-only mode have no way to approve or apply a ticket to `main`; neither UI can reject a `review` ticket.
- **Evidence:**
  - Check output discarded on pass: [engine.py:788-792](../tools/factory/engine.py#L788-L792) (`if code == 0: ... return "", ""`).
  - Desktop UI renders only `key` + `summary` for `review` tickets and never calls `/api/tickets/approve`: [needs-you.tsx:42-55](../desktop/src/panels/needs-you.tsx#L42-L55), [types.ts:29-38](../desktop/src/api/types.ts#L29-L38).
  - No reject endpoint in [server.py:232-257](../tools/factory/app_ui/server.py#L232-L257); `retry()` refuses `review` at [controller.py:449-452](../tools/factory/app_ui/controller.py#L449-L452).
  - Default first-run sets `remote: local-only` ([controller.py:165-167](../tools/factory/app_ui/controller.py#L165-L167), [setup.py:43,513](../tools/factory/setup.py#L43)), making `_can_approve()` return `False` ([controller.py:458-465](../tools/factory/app_ui/controller.py#L458-L465)).
- **What we ran & observed:** Grepped `desktop/src/` for `/api/` and `approve`; confirmed zero references to `/api/tickets/approve`, `ready_commit`, `can_approve`, or `reject`.
- **Smallest corrective change:** Persist a structured `verification` record (`commit`, `base_commit`, `checks: [{name, ok, summary}]`, `changed_files`) per ticket (e.g., `.factory/evidence/<key>.json` exposed on `/api/state`), add `POST /api/tickets/reject` (re-queues with human note, clears `ready_commit`), add a local fast-forward/merge apply option when no remote is set, and wire Evidence + Approve + Reject into both UIs.
- **Regression test:** Integration test where a ticket reaches `review`, controller restarts, `/api/state` still returns `ready_commit`, `base_commit`, `changed_files`, and per-check results; calling `reject(key, reason)` moves it to `todo` with `ready_commit == ""` and the reason in `note`; calling `approve(key)` in local-only mode merges `ready_commit` into `main` (or refuses on conflict).

### 2. [Blocker — Confirmed] Empty checks, all-skipped tests, and failed `git diff` silently pass verification

- **User-visible consequence:** On any real project without a populated `contract.checks` block, every agent change is marked `Ready for review` with zero checks run. Even with `pytest` configured, a `tests` ticket can skip all tests via `tests/conftest.py` and still pass. If `git diff` fails in `_check_work`, protected-file enforcement silently passes.
- **Evidence:**
  - Empty checks allowed: [config.py:22,155-157](../tools/factory/config.py#L22), [checks.py:63-70](../tools/factory/checks.py#L63-L70).
  - `tests/*` exempted from `check_settings`: [model.py:32-33,40](../tools/factory/model.py#L32-L33).
  - Ignored `git diff` return code: [engine.py:781](../tools/factory/engine.py#L781).
- **What we ran & observed:**
  - Ran `run_all(project_contract({}), Path('.'))` → returned `(True, '')`.
  - Ran `protect_violations('tests', ['tests/conftest.py'], ['tests/*'], ['conftest.py', '*/conftest.py'])` → returned `[]`.
  - Ran `pytest -q tests` in a temp dir with a skip-all `tests/conftest.py` + failing `assert False` test → returned `exit code: 0`, `1 skipped in 0.00s`.
- **Smallest corrective change:** Reject empty `contract["checks"]` in `project_contract()` (raise `ContractError`); fail closed in `run_all()` when `selected` is empty and in `_check_work()` when `git diff` exits nonzero; protect `*/conftest.py` unconditionally or require at least 1 executed/passed test (fail if output reports `0 passed` / only `skipped`).
- **Regression test:** Assert `project_contract({})` raises `ContractError`; assert `run_all({"checks": []}, path)` returns `(False, ...)`; assert a `tests` ticket adding a skip-all `tests/conftest.py` does not reach `review`; assert mocked nonzero `git diff` in `_check_work` fails closed.

### 3. [High — Confirmed] Stale verification after `main` advances or `branch` moves is not invalidated before approval

- **User-visible consequence:** After `main` moves (another ticket merges or a human commits), a ticket verified against an older `main` still shows as ready and can be approved/pushed without re-verification or conflict detection. If the ticket branch moves locally, the UI still shows `can_approve: true` until click-time error.
- **Evidence:**
  - `base_commit` never stored: [model.py:49-70](../tools/factory/model.py#L49-L70), [engine.py:787-792,872-887](../tools/factory/engine.py#L787-L792).
  - `_can_approve` skips git rev checks: [controller.py:458-465](../tools/factory/app_ui/controller.py#L458-L465).
  - `publish` only checks ticket tip, not `main` or mergeability: [engine.py:896-909](../tools/factory/engine.py#L896-L909).
  - `release()` does not clear `ready_commit`: [queues.py:116-119](../tools/factory/queues.py#L116-L119).
- **What we ran & observed:** Code trace verified against [test_approval.py](../tools/tests/test_approval.py) (which tests ticket-branch movement on `approve()`, but has zero tests for `main` advancing or `board()` staleness).
- **Smallest corrective change:** Record `base_commit = rev-parse <base_ref>` alongside `ready_commit`; in both `_can_approve()` and `publish()` (and local apply), verify `rev-parse refs/heads/<branch> == ready_commit` AND `rev-parse <main> == base_commit` (otherwise mark stale and require re-verification); clear `ready_commit` and `base_commit` inside `release()` whenever leaving `review`.
- **Regression test:** Advance `main` with a new commit after `T-1` reaches `review`; assert `board()[0]["can_approve"]` is `False` (marked stale) and `controller.approve("T-1")` raises `RuntimeError("main changed; re-verify")`.

### 4. [High — Confirmed] Verifier settings (`factory.yaml`, test/lint configs) are unprotected by default on real projects

- **User-visible consequence:** On any target project that does not manually duplicate this repo's 16 `check_settings` entries, an `impl` agent can edit `factory.yaml`, `pyproject.toml`, `pytest.ini`, `ruff.toml`, `conftest.py`, `package.json`, or `vitest.config.ts` to weaken or disable checks and still pass `protect_violations`.
- **Evidence:**
  - `PROTECTED` omits `factory.yaml` and build/test configs: [model.py:12-20](../tools/factory/model.py#L12-L20).
  - `DEFAULT_CONTRACT["check_settings"]` is `[]`: [config.py:25](../tools/factory/config.py#L25).
  - `fix_cmds` run in the agent's worktree before `protect_violations`: [engine.py:766-786](../tools/factory/engine.py#L766-L786).
- **What we ran & observed:** Ran `protect_violations('impl', [f], c['tests'], c['check_settings'])` with `project_contract({})` → returned `[]` (no violation) for all 7 files (`factory.yaml`, `pyproject.toml`, `pytest.ini`, `ruff.toml`, `conftest.py`, `package.json`, `vitest.config.ts`).
- **Smallest corrective change:** Add `factory.yaml` to `model.PROTECTED` unconditionally, populate safe ecosystem defaults in `DEFAULT_CONTRACT["check_settings"]` (or require non-empty `check_settings` in `project_contract()`), and run `protect_violations` *before* `fix_cmds`.
- **Regression test:** With a minimal `factory.yaml` (no `check_settings` key), assert `protect_violations("impl", ["factory.yaml"], ...)` returns a violation; assert an agent modifying `ruff.toml` is rejected before `fix_cmds` executes.

### 5. [Medium — Confirmed] Desktop app cannot target a real project and has disconnected controls; Tauri Rust tests fail on local toolchain

- **User-visible consequence:** Launching the Desktop app in dev always opens a throwaway `--demo` copy, and a release build always opens Handoff's own repo root with no project picker, no Setup panel, and no `Stop now`. Users cannot run a real-project demo from the Desktop entry point without setting `WORKSHOP_ENGINE`.
- **Evidence:**
  - Hardcoded `--demo` (debug) / no `--project` (release): [engine.rs:191-220](../desktop/src-tauri/src/engine.rs#L191-L220), [__main__.py:164](../tools/factory/__main__.py#L164).
  - Missing `/api/stop-now`, `/api/setup`, `/api/tickets/approve` in [desktop/src/panels/shop-bar.tsx](../desktop/src/panels/shop-bar.tsx) and [desktop/src/panels/needs-you.tsx](../desktop/src/panels/needs-you.tsx).
- **What we ran & observed:**
  - `pnpm --dir desktop test` → 8 files, 45 tests passed; `pnpm --dir desktop lint` → passed.
  - `cargo test --manifest-path desktop/src-tauri/Cargo.toml -q` → failed (`rustc 1.85.1` installed, `tauri@2.13.1` / `workshop@0.1.0` require `rustc 1.92`).
- **Smallest corrective change:** Either ship V0.1 explicitly on the Web UI (`data-factory app --project <path>`) with a `--project` CLI flag, or add a `--project` picker + Approve/Reject/Evidence drawer to `desktop/` before calling Desktop V0.1-ready.
- **Regression test:** Integration test starting `data-factory serve --project <external_repo>` and asserting `/api/state` reports `project == <external_repo.name>` and creates worktrees/commits strictly inside `<external_repo>`.

---

## First Three Fixes (In Order)

1. **Fail closed on verification & protect verifier config generically** (Findings #2 & #4): Require non-empty `contract.checks` in `project_contract()`, fail closed on empty check selection / nonzero `git diff` / all-skipped test runs, add `factory.yaml` to `model.PROTECTED`, and run `protect_violations` before `fix_cmds`.
2. **Persist exact-revision evidence and enforce freshness against `main`** (Findings #1 & #3): Save `ready_commit`, `base_commit`, `changed_files`, and per-check pass/fail summaries on verification; invalidate `can_approve` and refuse `approve()` if either `refs/heads/<branch> != ready_commit` or `rev-parse <main> != base_commit`.
3. **Complete the human review, rejection, and local/remote apply loop** (Findings #1 & #5): Add `POST /api/tickets/reject` and a local merge/apply-to-`main` path (with conflict refusal) for local-only projects, expose the evidence/diff/acceptance panel + Approve/Reject buttons in the shipping UI, and support `--project <path>` so a real external repository can be opened without editing Handoff's own repo.

---

## Pass/Fail Criteria for One Real-Project Demo

Run against a **non-demo external Git repository** (not `data-factory` itself) with at least one real ticket:

| # | Criterion | Pass | Fail |
| --- | --- | --- | --- |
| 1 | **Project targeting** | App opens the external repo cleanly via `--project` / picker; zero files touched in Handoff's own repo. | Opens `--demo` or `data-factory` root. |
| 2 | **Independent checks** | Clean-commit worktree runs all `contract.checks`; a deliberate test failure, lint error, skipped-all test, or `factory.yaml` edit is blocked from `review`. | Any broken/cheated change reaches `review`, or empty checks pass. |
| 3 | **Evidence display** | UI shows exact `ready_commit`, `base_commit`, changed files, per-check results, and ticket acceptance criteria—and still shows them after an app restart. | Evidence disappears on restart or shows only `"Ready."`. |
| 4 | **Staleness & conflict guard** | Advancing `main` after verification marks the ticket stale and blocks approval until re-verified. | Stale commit is approved/pushed/merged without re-verification. |
| 5 | **Approval, rejection & apply** | Rejecting a `review` ticket re-queues it with feedback and clears `ready_commit`; approving a fresh ticket applies/merges (local) or pushes+PRs (GitHub) the exact verified `ready_commit` only after human action. | No reject path, no local apply, or code leaves machine / mutates `main` before approval. |
