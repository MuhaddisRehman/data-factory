# Handoff Complete User Journey & Product/UX Audit (Neon)

**Auditor:** Neon (Independent Product & UX Audit)  
**Date:** 2026-12-21  
**Repository:** `MuhaddisRehman/data-factory`  
**Baseline Audited:** `checkpoint/HO-1-duet-onboarding` (commit `b8b4801`), extracted to an isolated read-only directory so Claude Duet's working tree was untouched.  
**Scope:** Audit-only. No application code, plans, or prior reports were modified, committed, or pushed. No real AI credits, credentials, or personal projects were touched.

---

## 1. Executive Summary

Handoff has a **genuinely strong engineering core** for verifiable, isolated AI execution: worktree isolation, non-shell command execution, protected grading rules (`protect_violations`), clean-copy proof before saving settings, and a working baseline for managed multi-AI ticket handoff.

**However, as a consumer product for a non-technical user — and even as a reliable multi-AI orchestrator for experienced developers — Handoff at `checkpoint/HO-1-duet-onboarding` is not ready for real users.**

Three structural problems dominate the audit:

1. **The core promise (automatic quota handoff) breaks on real-world quota messages and multi-window/external usage.** In live isolated tests, Handoff **failed to detect** Claude Code's actual weekly limit message (`"You've hit your limit · resets 6pm (Asia/Karachi)"`), Claude's `"out of extra usage"` and `429 overloaded_error`, and Codex's `"weekly limit (429)"` / `"Insufficient quota"`. Instead of handing off to Codex, Handoff ran Claude twice on the broken half-edited file, never cooled Claude down, and dumped the ticket into `needs_human`. Even when quota *is* detected, reset times are ignored (hardcoded 60-minute in-memory cooldown lost on restart), context transfer to the successor is a single generic sentence, and a pre-commit hook failure on the partial commit causes `_continue_work()` to squash-erase the first AI's Git attribution.
2. **Everyday project management has severe dead-ends, including blind approvals and an unrecoverable local-approval trap.** Users **cannot view a diff** of what an AI changed before clicking Approve, **cannot edit/delete/cancel tickets**, **cannot reject or request revisions**, and **cannot undo** a bad change. Worse, on local-only projects (no GitHub remote), approving Ticket 1 fast-forwards `main` and **permanently bricks every other finished ticket in Ready for review**: `apply_locally()` refuses them because `main` moved and tells the user to *"Put it back in the queue"*, yet both the UI and backend forbid retrying `review` tickets.
3. **The onboarding and desktop shell have critical rough edges and checkpoint regressions.** Because `checkpoint/HO-1-duet-onboarding` landed backend async AI discovery (M1–M3) without the matching UI (M4), `open.html` currently renders **all 5 AIs — including uninstalled ones — as enabled and selectable** on first load and never polls again. Beyond that, opening an existing non-Git folder offers no Git initialization, moving/renaming a project silently orphans its Handoff settings, clicking **Quit Handoff** inside the Tauri desktop app triggers an auto-restart crash loop instead of quitting, and opening two Handoff windows on the same project runs two concurrent dispatchers without mutual exclusion.

**Release-Readiness Score:** **34 / 100** (Not ready for external users; see Section 9 for scoring rubric).

---

## 2. Complete User Journey Map

| Journey | Non-Technical User Outcome Today | Experienced Developer Outcome Today | Primary Bottlenecks |
| --- | --- | --- | --- |
| **1. Install & Onboarding** | **Blocked.** Unsigned Windows SmartScreen warning; no Git/AI setup UI on `open.html`; all AIs falsely appear selectable due to async discovery race; Linux desktop shortcut broken for non-`data-factory` repos; Quit button restarts Tauri engine. | **Frictional.** CLI works via `uv`, but desktop app has no log file on crash (`"see the log in the terminal"`), no single-instance guard, and external links lack Tauri opener plugin. | `F-01`, `F-04`, `F-08`, `F-12`, `F-13`, `F-17`, `F-19` |
| **2. Start New Project** | **Blocked / Fragile.** Cannot install/sign in AIs first; fails on projects without CLI test runners (Roblox, static HTML, Godot); edited proposal still blocked by removed program; no "Try it" UI; no AI switch if chosen AI hits quota. | **Partially working.** Proposal schema & clean-copy proof work well for Node/Python CLIs; cancelling during `PROVING` fails to kill the temp worktree process. | `F-01`, `F-06`, `F-11`, `F-14`, `F-15`, `F-21` |
| **3. Open Existing Project** | **Blocked for non-Git or testless folders.** Refuses non-Git folders with no "Initialize Git" help; forces inventing a check command for testless projects; moving/renaming a folder silently wipes Handoff settings; dead recent projects cannot be removed. | **Works for Git + tests repos**, provided `check_repository` sees `git` (missing `refresh_path()`). | `F-09`, `F-15`, `F-16`, `F-22`, `F-24` |
| **4. Everyday Management** | **Dead-ends.** Blind approval (no diff viewer); local-approval dead-end after approving 1 of 2 ready tickets; no edit/cancel/delete/reject/undo; ticket prefix hardcoded to `DF-1`; drafting still tells AI to write `pandas.DataFrame` code. | **Usable only with external Git/editor.** Must use `git diff`, `git revert`, and edit `tickets.yaml` manually to review, reject, edit, or cancel work. | `F-02`, `F-03`, `F-07`, `F-10`, `F-18`, `F-23` |
| **5. Multi-AI & Quota Handoff** | **Unreliable.** Real Claude/Codex limit messages missed; no external-session awareness; no reset-time handling; cooldown lost on restart; thin handoff context; attribution erased after hook skip. | **Works only for exact canned strings** in managed runs; breaks on real Claude weekly limit wording and parallel two-window launches. | `F-02`, `F-04`, `F-05`, `F-08`, `F-20` |
| **6. Failure & Recovery** | **Partial.** Crash recovery for `in_progress` tickets and unfinished starts exists, but two windows run duplicate dispatchers, `PROVING` cancel leaks process, `SetupJobs` install/sign-in and drafting have no cancel/timeout guards. | **Good crash recovery for single-window runs**, weak concurrency and process-cleanup edge cases. | `F-08`, `F-14`, `F-17`, `F-25` |
| **7. Trust, Privacy & Control** | **Misleading guarantees.** Approval screen says *"Nothing here has run yet"* after the generating AI already had full edit/tool access; local approve logs *"approved and sent"* and button says *"Approve and send to GitHub"*; no visibility into what files/prompts leave the machine. | **Good git-push guard (`no_push_environment`)**, but prompt/file disclosure and AI permission boundaries are opaque in UI. | `F-10`, `F-18`, `F-26`, `F-27` |
| **8. Design & Accessibility** | **Developer-tool feel.** Heavy jargon (`factory.yaml`, `Thompson sampling`, `gates`, `worktree`, `.factory/runs.jsonl`, `uv run data-factory`); silent multi-minute waits; `test_approval.py` failing at baseline. | **Clean visual polish**, decent dark mode and `:focus-visible`, but Control Room breaks down on narrow screens and lacks keyboard shortcuts beyond `N`. | `F-23`, `F-28` |

### Evaluation of the 5 Example Projects

| Example Project | Can Handoff Build & Maintain It Today? | Hidden Assumptions That Break It |
| --- | --- | --- |
| **1. Roblox obstacle course with checkpoints** | **No.** | Assumes every project has a headless CLI test runner on `PATH`. Roblox Studio is a GUI app (or Vinegar on Linux); `program: ""` shows as uncheckable; Luau/Lune/Rojo aren't installed by default; no "Try it" button to open `.rbxlx` in Studio. |
| **2. Personal portfolio website** | **Poorly.** | Static HTML/CSS/JS has no natural automated test suite. Handoff refuses `checks: []`, forcing the AI to bolt on Node/npm/Playwright/Jest just to satisfy Handoff's gate, creating a Node.js dependency for a plain webpage. No "Try it" preview button. |
| **3. Simple expense tracker** | **Partially (if Node or Python is installed).** | Works best for CLI/web CRUD with unit tests, **but** blocked by `F-01` (broken AI dropdown), `F-02` (parallel local approval dead-end), `F-03` (blind approval), and missing "Try it" runner. |
| **4. Python data-analysis application** | **Best supported (home turf).** | Handoff's own repo is a Python/pandas profiler, so `drafting.py` templates (`pandas.DataFrame`), `checks.py` (pytest JUnit XML inspection), `setup.py` (`hello.py`), and `default_lanes.py` (`agy` allowlist: `python`, `pytest`, `ruff`) all silently favor Python. |
| **5. Small Godot game** | **No (without manual developer setup).** | On Windows, Godot's GUI `.exe` and console `.exe` are separate and rarely on `PATH` as `godot`. Most small Godot games have no CLI test runner. `agy` cannot run `godot` due to its Python-only command allowlist. No "Try it" launcher. |

---

## 3. Findings Ranked by Severity

> **Status Legend:**
> - **New discovery** — Missed by previous audits and not in Claude's onboarding plan (`docs/plans/start-new-project-onboarding-claude.md`).
> - **Existing known issue** — Previously noted in an earlier audit, still present in baseline.
> - **Covered by Claude's plan (unimplemented in baseline)** — Accepted in `start-new-project-onboarding-claude.md` (M4–M8), not yet built in `checkpoint/HO-1-duet-onboarding`.

---

### CRITICAL

#### `F-01` — Opening page renders all uninstalled AIs as ready and never finishes polling async discovery
- **Severity:** Critical
- **Status:** **New discovery** (regression introduced by partial M1–M3 landing in `checkpoint/HO-1-duet-onboarding` without M4 UI)
- **Affected Persona:** Non-technical new user; Developer on first launch
- **Exact Reproduction Steps:**
  1. Launch Handoff with no open project (`NoProject` serving `open.html`).
  2. Observe the `GET /api/projects/new` response and the **AI that writes it** dropdown in `open.html`.
- **Expected Behavior:** The page indicates AI checks are in progress, polls until `is_checking` is `false`, disables unready AIs, and shows setup actions (Install / Sign in / Test it) for unavailable AIs.
- **Actual Behavior:** `NewProjects.choices()` spawns background checks and immediately returns `is_checking: true` with every AI having `problem: ""`, `is_ready: false`. `new-project.js` checks only `!ai.problem` and never polls again. All 5 AIs (even uninstalled ones) appear enabled and selectable; clicking **Start** fails synchronously on the backend.
- **Supporting Evidence:** Live isolated HTTP test (`EXP 5B`): `GET /api/projects/new -> 200: is_checking=True, ais=[('claude', '', False), ('gemini', '', False), ('codex', '', False), ('antigravity', '', False), ('local', '', False)]`.
- **Relevant Source Files:** `tools/factory/new_project.py:720-753`, `tools/factory/app_ui/web/new-project.js:136-158`.
- **Recommended Solution:** Poll `/api/projects/new` while `choices.is_checking` is `true`, gate readiness on `ai.is_ready` (not `!ai.problem`), and replace the `<select>` with interactive setup cards (per Claude's plan E2/M4).
- **Suggested Acceptance Test:** Load `open.html` with a slow fake AI check (1s delay) and 2 uninstalled AIs; verify uninstalled AIs cannot be selected, checking state updates automatically without refresh, and ready AIs become selectable once checked.

---

#### `F-02` — Local approval permanently bricks all other finished tickets in "Ready for review"
- **Severity:** Critical
- **Status:** **New discovery**
- **Affected Persona:** Non-technical user (local-only project); Solo developer without GitHub remote
- **Exact Reproduction Steps:**
  1. Open a local-only project (`remote: local-only`) with two finished tickets `T-1` and `T-2` in `status: review`, both branched from the same `main` commit.
  2. Click **Approve** on `T-1` (succeeds; fast-forwards `main`).
  3. Click **Approve** on `T-2`.
  4. Follow the error message's instruction (*"Put it back in the queue to redo it on the new version"*).
- **Expected Behavior:** Either Handoff cleanly rebases/re-checks `T-2` onto the updated `main` automatically, or provides a working **Put back in the queue** button for `review` tickets.
- **Actual Behavior:** `apply_locally()` rejects `T-2` with `"main changed after this work began, so it can't be added as it was checked. Put it back in the queue to redo it on the new version."` Yet `app.js:425` only renders the retry button for `needs_human` or stopped `in_progress`, and `controller.py:463` rejects `retry("T-2")` with `"T-2 is review; only stuck tickets can be put back"`. `T-2` is permanently stranded.
- **Supporting Evidence:** Live isolated test (`EXP 3`):
  - `Approve T-1: OK -> Added to main on this computer`
  - `Approve T-2: FAILED -> main changed after this work began...`
  - `Retry T-2: FAILED -> T-2 is review; only stuck tickets can be put back`
- **Relevant Source Files:** `tools/factory/engine.py:933-935`, `tools/factory/app_ui/controller.py:459-470`, `tools/factory/app_ui/web/app.js:425`.
- **Recommended Solution:** Allow `retry()` on `review` tickets (setting `resume_branch=ticket.branch` so `_continue_work()` replays it onto the new `main` and re-runs gates), or add a one-click **"Update to latest & re-check"** action on stale `review` tickets.
- **Suggested Acceptance Test:** Create two parallel `review` tickets on a local-only repo; approve the first; verify the second can be updated/re-queued from the UI, re-checked on the new `main`, and approved without manual Git commands.

---

#### `F-03` — Blind approval: users cannot inspect actual changes (diffs or files) before approving
- **Severity:** Critical
- **Status:** **New discovery** (for the web/desktop UI workflow; prior product audit only noted "Try it" for vibe coders, not the complete absence of diff inspection)
- **Affected Persona:** Experienced developer; Non-technical user
- **Exact Reproduction Steps:**
  1. Complete any ticket so it lands in **Ready for review**.
  2. Attempt to inspect what files were added, modified, or deleted before clicking **Approve**.
- **Expected Behavior:** Clicking a ticket in Review opens a human-readable summary of changed files and a diff view (and for runnable projects, a **Try it** button) before the user commits to merging or pushing.
- **Actual Behavior:** `server.py` has no diff or file-change endpoint. The ticket card shows only key, summary, lane chip, and an **Approve** button. Approving merges code into `main` (or pushes to GitHub) completely blind.
- **Relevant Source Files:** `tools/factory/app_ui/server.py:248-334`, `tools/factory/app_ui/web/app.js:420-452`.
- **Recommended Solution:** Add `GET /api/tickets/diff?key=<KEY>` returning changed file stats, unified diff, and check results; render a Review drawer with plain-language summary ("3 files changed: +42 / -5"), expandable diff, and **Approve** / **Request changes** / **Discard** actions.
- **Suggested Acceptance Test:** Finish a ticket that modifies 2 files; open its Review panel in the UI; verify both filenames and diff hunks are displayed before approval.

---

#### `F-04` — Real-world Claude Code and Codex quota exhaustion messages are NOT detected
- **Severity:** Critical
- **Status:** **New discovery**
- **Affected Persona:** Both non-technical users and developers (breaks Handoff's core value proposition)
- **Exact Reproduction Steps:**
  1. Configure `claude` and `codex` with `DEFAULT_LANES` (`tools/factory/default_lanes.py`).
  2. Run a ticket where `claude` edits a file halfway, creates a new file, and exits with the real Claude Code weekly limit message: `{"type": "result", "is_error": true, "result": "You've hit your limit · resets 6pm (Asia/Karachi)"}`.
- **Expected Behavior:** Handoff detects quota exhaustion, preserves the partial work, puts `claude` into cooldown (respecting the reset time), and immediately hands the ticket to `codex`.
- **Actual Behavior:** `matches_limit()` returns `False` because `claude`'s `limit_patterns` only check `["usage limit", "limit reached", "rate limit"]`. Handoff treats the half-edited file as a failed coding attempt, runs gates (which fail), retries `claude` a second time, never cools `claude` down, and moves the ticket to `needs_human`. `codex` sits idle. The same failure occurs for Claude's `"out of extra usage"`, `"429 overloaded_error"`, and Codex's `"weekly limit (429)"` / `"Insufficient quota"`.
- **Supporting Evidence:** Live isolated tests (`EXP 1` and `EXP 4A`):
  - `Claude real weekly limit: matched=False`
  - `After claude step: result=needs_human, status=needs_human, resume_branch='', cooldown=False`
  - `After codex step: result=idle`
- **Relevant Source Files:** `tools/factory/default_lanes.py:18, 35, 49`, `tools/factory/usage.py:147-176`, `tools/factory/engine.py:675-683`.
- **Recommended Solution:** Expand quota detection into structured provider-aware patterns (including `"hit your limit"`, `"weekly limit"`, `"5-hour limit"`, `"out of extra usage"`, `"insufficient quota"`, `"quota"`, `"429"`, `"too many requests"`, `"overloaded"`), parse reset timestamps when present, and also inspect `api_error_status == 429` and stderr/non-`is_error` limit exits.
- **Suggested Acceptance Test:** Replay recorded quota-exhaustion fixtures from real Claude Code, Codex, and Antigravity CLIs (including `"You've hit your limit · resets 6pm"`); verify every fixture triggers `outcome == "quota"`, preserves tracked + untracked files, cools down the exhausted account, and hands off to the second AI.

---

### HIGH

#### `F-05` — Quota cooldown ignores reset times, is lost on restart, and has no manual resume
- **Severity:** High
- **Status:** **New discovery**
- **Affected Persona:** Both personas
- **Exact Reproduction Steps:**
  1. Trigger a quota limit on `claude` (e.g., weekly limit resetting in 3 days, or 5-hour limit resetting at 6pm).
  2. Observe cooldown duration (`60 min` hardcoded).
  3. Restart Handoff or switch projects and switch back.
- **Expected Behavior:** Handoff parses the provider's reset time (or lets the user adjust/override it), persists cooldowns on disk (in `settings_folder()`), stops hammering a weekly-limited account every hour, and offers a **"Try again now"** button if the user upgrades or quota resets early.
- **Actual Behavior:** `cooldown_until` is hardcoded to `60` minutes (`default_lanes.py:19, 36, 50`) and stored only in RAM using `time.monotonic()` (`engine.py:277, 386`). Restarting Handoff wipes all cooldowns, immediately re-sending work to the exhausted AI. When all AIs are limited, Handoff retries every 60 minutes indefinitely without distinguishing a 5-hour cap from a 7-day weekly cap.
- **Relevant Source Files:** `tools/factory/engine.py:277, 385-386, 676`, `tools/factory/default_lanes.py:19, 36, 50`.
- **Recommended Solution:** Parse reset timestamps when available, persist account cooldowns as wall-clock epoch timestamps in Handoff's settings folder, and add a UI action to clear a cooldown manually.
- **Suggested Acceptance Test:** Trigger a quota limit, restart `Controller`/`Dispatcher`, verify the account remains in cooldown until its persisted timestamp, and verify clicking "Resume AI" clears it.

---

#### `F-06` — No way to run/preview a project ("Try it" missing) and no AI setup on opening page
- **Severity:** High
- **Status:** **Covered by Claude's plan (E2, E10 / M4, M6 — unimplemented in baseline)**
- **Affected Persona:** Non-technical user
- **Exact Reproduction Steps:**
  1. Launch Handoff on a fresh machine with no project and no AI CLI installed.
  2. Try to install/sign in to an AI from `open.html` (no setup UI exists).
  3. After creating a project with a `try` command, open it in `index.html` and look for a way to run/see it.
- **Expected Behavior:** Setup cards (Install / Sign in / Test it) appear on `open.html`; after opening a project, a **Try it** button runs the approved `try` command (after running approved `setup` in the real folder) with bounded output and a Stop button.
- **Actual Behavior:** `open.html` has no AI setup UI (`has_setup_ui: False` in `EXP 5B`), and `index.html` has no **Try it** button even though `contract.try` is saved.
- **Relevant Source Files:** `tools/factory/app_ui/web/open.html`, `tools/factory/app_ui/web/index.html`, `tools/factory/new_project.py:237`.
- **Recommended Solution:** Complete Claude's plan M4 and M6, ensuring `Try it` stops cleanly on project switch/shutdown and surfaces local URLs (e.g., `http://localhost:5173`) as clickable links.
- **Suggested Acceptance Test:** Create a simple web app with fake AI; verify **Try it** runs `setup` then `try`, shows output, and **Stop** terminates the process tree.

---

#### `F-07` — Everyday ticket lifecycle is incomplete: no edit, cancel/delete, reject, or undo
- **Severity:** High
- **Status:** **New discovery**
- **Affected Persona:** Both non-technical users and experienced developers
- **Exact Reproduction Steps:**
  1. Create a ticket with a typo or wrong scope, or receive a `review` ticket that passes tests but isn't what you wanted, or approve a change you regret.
  2. Look for Edit, Delete/Cancel, Reject/Request Revisions, or Undo buttons in the Control Room.
- **Expected Behavior:** Users can edit or cancel queued tickets, reject or send feedback to `review` tickets ("Request revisions"), and undo/revert the last locally approved change safely.
- **Actual Behavior:** None of these endpoints or buttons exist. `server.py` only exposes `add`, `retry`, `approve`, and `draft`. Fixing a mistake requires manually editing `tickets.yaml` and running `git revert` in a terminal.
- **Relevant Source Files:** `tools/factory/app_ui/server.py:321-327`, `tools/factory/app_ui/controller.py:446-515`, `tools/factory/app_ui/web/app.js:420-452`.
- **Recommended Solution:** Add `edit`, `cancel`/`delete` (for `todo` / `needs_human` / `review`), `request-changes` (returns `review` ticket to `todo` with user feedback appended and `resume_branch` preserved), and `undo` (safe `git revert` of the last locally applied ticket commit).
- **Suggested Acceptance Test:** Edit a queued ticket, cancel another, send a `review` ticket back with revision feedback, and undo an approved local ticket — all via UI with zero terminal commands.

---

#### `F-08` — Two Handoff windows on the same project run two concurrent dispatchers
- **Severity:** High
- **Status:** **New discovery**
- **Affected Persona:** Both personas (especially desktop users who double-click the app icon twice)
- **Exact Reproduction Steps:**
  1. Launch two instances of the Handoff desktop app (no `tauri-plugin-single-instance` exists; `serve_headless` binds `port=0`).
  2. Both open the same last-used project.
  3. Press **Start** in both windows.
- **Expected Behavior:** Either Handoff enforces a single app window (focusing the existing window on second launch), or `Dispatcher.run()` refuses to start when `only_dispatcher_here()` returns `is_alone == False`.
- **Actual Behavior:** `only_dispatcher_here()` acquires `.factory/running.lock`, sets `is_alone = False` on the second process, skips `recover_abandoned()`, and **proceeds to run `_run_lanes()` in both processes simultaneously**. Because `reserved`, `account_busy`, and `cooldown_until` are in-memory per process, both dispatchers race on worktree paths (`../<proj>-worktrees/<KEY>-<lane>`), ignore each other's quota limits, and double-spend subscriptions.
- **Relevant Source Files:** `tools/factory/engine.py:182-204, 1022-1026`, `desktop/src-tauri/Cargo.toml:15-18`, `tools/factory/app_ui/server.py:438-463`.
- **Recommended Solution:** Add `tauri-plugin-single-instance` in the desktop shell AND make `Dispatcher.run()` raise a clear error (`"Another Handoff window is already running on this project."`) when `not is_alone`.
- **Suggested Acceptance Test:** Hold `.factory/running.lock` in one process and call `Controller.start()` in a second; verify the second refuses cleanly with a user-facing error instead of running lanes.

---

#### `F-09` — Opening an existing non-Git folder is a hard dead-end (no "Set up Git for me")
- **Severity:** High
- **Status:** **New discovery**
- **Affected Persona:** Non-technical user with an existing project folder (website, Godot game, Python scripts)
- **Exact Reproduction Steps:**
  1. Create a folder with existing HTML or Python files (not initialized with Git).
  2. In Handoff, click **Browse…** and choose that folder, then click **Open**.
- **Expected Behavior:** Handoff explains in plain words that it needs to create a local safety history (Git) in that folder and offers a one-click **"Set up version history & continue"** button (handling missing Git identity inline just like `new_project.py`).
- **Actual Behavior:** `check_repository()` rejects the folder: `"{folder} isn't a Git repository. Handoff keeps each change on its own branch, so the project needs Git and at least one commit."` There is no action to initialize Git, leaving non-technical users stuck.
- **Relevant Source Files:** `tools/factory/projects.py:138-143`, `tools/factory/app_ui/web/projects.js:95-112`.
- **Recommended Solution:** Return a structured `needs_git_init: true` flag from `/api/projects/open` (like `needs_setup`), and offer an explicit user-confirmed action that runs `init_repository()`, prompts for Git identity if missing, and makes the initial commit before proceeding to project setup.
- **Suggested Acceptance Test:** Open a non-Git folder with 2 files via UI; approve the "Create local history" prompt; verify Git is initialized with `.factory/` excluded and setup proceeds.

---

#### `F-10` — Local approval UI still says "Approve and send to GitHub" and logs "approved and sent"
- **Severity:** High
- **Status:** **Existing known issue** (noted in Codex quota handoff report; still broken in `checkpoint/HO-1-duet-onboarding` along with 1 failing unit test)
- **Affected Persona:** Non-technical user; Privacy-conscious developer
- **Exact Reproduction Steps:**
  1. Complete a ticket in a local-only project (`remote: local-only`).
  2. Look at the Approve button on the ticket card and approve it.
- **Expected Behavior:** Button clearly says **"Approve: add to my project"** (with tooltip explaining nothing leaves this computer), and the activity log says `"added to main on this computer"`.
- **Actual Behavior:** `app.js:448-449` unconditionally renders `"Approve and send to GitHub"` with tooltip `"Uploads this change and opens a pull request"`. After approving, `app.js:446` displays `"Sent as Added to main on this computer; open its pull request on GitHub."` and `controller.py:513` logs `"approved and sent"`. Additionally, `tools/tests/test_approval.py:82` (`test_a_project_kept_on_this_computer_offers_no_sending`) currently **fails** on baseline.
- **Relevant Source Files:** `tools/factory/app_ui/web/app.js:444-449`, `tools/factory/app_ui/controller.py:472-514`, `tools/tests/test_approval.py:82`.
- **Recommended Solution:** Expose `approval_mode: "local" | "github"` in `state()` / ticket view, update button/post-approval copy and log message accordingly, and fix `test_approval.py` to test both local approval (no push) and GitHub approval separately.
- **Suggested Acceptance Test:** Approve a ticket on a local-only project; assert UI never mentions "GitHub" or "pull request", `git remote` is untouched, and `main` contains the commit.

---

#### `F-11` — Editing the proposal commands on `open.html` is still blocked by removed `programs`
- **Severity:** High
- **Status:** **New discovery**
- **Affected Persona:** Both personas
- **Exact Reproduction Steps:**
  1. AI proposes `checks: [["lune", "run", "tests"]]` and `programs: [{"name": "Lune", "program": "lune", "needed_for": "checks"}]` (where `lune` is not installed).
  2. User edits the **Check commands** textarea to `python3 -m unittest` (which *is* installed) and clicks **Approve and check**.
- **Expected Behavior:** Handoff checks only the executables actually referenced by the user's edited `setup` and `checks` commands, and proceeds.
- **Actual Behavior:** `_approve()` (`new_project.py:846-850`) calls `missing_for_checks(proposal["programs"])` against the *unedited* AI proposal, permanently blocking approval with `"Install Lune first, then press Check again"` even though `lune` is no longer in any command.
- **Relevant Source Files:** `tools/factory/new_project.py:840-857`.
- **Recommended Solution:** Cross-check `missing_for_checks` only against programs whose executable still appears in the edited `form["checks"]` or `form["setup"]` commands (or check the edited commands' own `command[0]` directly).
- **Suggested Acceptance Test:** Generate a proposal requiring a missing binary `fakebin`; edit `checks` to `python -c pass`; approve; verify approval succeeds without installing `fakebin`.

---

#### `F-12` — Clicking "Quit Handoff" in the desktop app triggers an auto-restart crash loop
- **Severity:** High
- **Status:** **New discovery**
- **Affected Persona:** Desktop app user (Windows and Linux)
- **Exact Reproduction Steps:**
  1. Launch Handoff desktop app (Tauri).
  2. Open **Set up** tab and click **Quit Handoff**.
- **Expected Behavior:** The desktop application window closes cleanly and the engine shuts down.
- **Actual Behavior:** `setup.js:163` calls `POST /api/shutdown`, which exits the engine with code `0` while Tauri's `is_quitting` flag is still `false`. `engine.rs:147-160` treats the exit as a crash, increments `attempt`, displays `EngineStatus::Restarting`, and **restarts the engine** and navigates the window back into Handoff.
- **Relevant Source Files:** `tools/factory/app_ui/web/setup.js:157-166`, `desktop/src-tauri/src/engine.rs:139-160`.
- **Recommended Solution:** Define a dedicated `QUIT_EXIT_CODE` (e.g., `76`) in `server.py` and `engine.rs` that calls `app.exit(0)` in Tauri, or hide "Quit Handoff" inside the desktop shell where the window close button already triggers `RunEvent::Exit`.
- **Suggested Acceptance Test:** In Tauri integration test, return `QUIT_EXIT_CODE` from the engine; assert supervisor exits without restarting and calls `app.exit(0)`.

---

#### `F-13` — External links (`target="_blank"`) lack Tauri opener plugin, risking dead links or hijacked app window
- **Severity:** High
- **Status:** **New discovery**
- **Affected Persona:** Desktop app user (Windows and Linux)
- **Exact Reproduction Steps:**
  1. Launch Handoff desktop app.
  2. Click any external `<a href="https://..." target="_blank">` link (e.g., AI install guide, sign-in page URL, Node.js download, missing program URL, GitHub PR link).
- **Expected Behavior:** The link opens in the user's default system web browser (Chrome, Edge, Firefox) while Handoff stays open.
- **Actual Behavior:** `desktop/src-tauri/Cargo.toml` includes no `tauri-plugin-opener` or `tauri-plugin-shell`, and `lib.rs` registers no external-link handler. Depending on WebView2/WebKitGTK defaults, `target="_blank"` either fails silently or opens an unmanaged webview popup without the user's logged-in browser session (breaking OAuth sign-in for Claude/ChatGPT/Google!).
- **Relevant Source Files:** `desktop/src-tauri/Cargo.toml:15-18`, `desktop/src-tauri/src/lib.rs:17-37`, `tools/factory/app_ui/web/setup.js:45, 78, 85`, `tools/factory/app_ui/web/new-project.js:24-28`.
- **Recommended Solution:** Add `tauri-plugin-opener` (or handle `on_new_window` / `on_navigation` in Tauri) to route all non-`127.0.0.1` `https://` URLs to the user's default system browser.
- **Suggested Acceptance Test:** Verify clicking an `https://` link in the desktop build invokes the OS browser and keeps the Handoff window on `http://127.0.0.1:<port>/`.

---

#### `F-14` — Cancelling "Start something new" during `PROVING` does not kill the running check/setup commands
- **Severity:** High
- **Status:** **New discovery**
- **Affected Persona:** Both personas
- **Exact Reproduction Steps:**
  1. Start a new project whose `setup` or `checks` command runs for several minutes (e.g., `npm ci` or a hanging test).
  2. Click **Cancel** while the state is `proving`.
- **Expected Behavior:** Handoff immediately terminates the running `setup` / `checks` process tree in the temporary proof worktree.
- **Actual Behavior:** `_cancel()` (`new_project.py:894`) calls `stop_commands({Path(start["folder"])})`. However, `prove_checks()` (`project_setup.py:147-160`) runs `setup` and `run_all` in a **temporary directory** (`tempfile.mkdtemp(prefix="handoff-setup-") / folder.name`), NOT `start["folder"]`, AND `project_setup.py:154` calls `checks.run_command` (`subprocess.run`) which is **never registered in `engine._running`**. The background command keeps running unkilled until timeout (up to 30 minutes).
- **Relevant Source Files:** `tools/factory/new_project.py:884-894`, `tools/factory/project_setup.py:147-160`, `tools/factory/checks.py:32-43`.
- **Recommended Solution:** Route `prove_checks` through `engine.run_cmd` (so child process groups are tracked in `_running`), record the active proof worktree path on `start`, and pass both `start["folder"]` and the proof worktree path to `stop_commands()`.
- **Suggested Acceptance Test:** Start a proof with a 60-second sleep command, click Cancel after 0.5s, and assert the child process exits within 3 seconds.

---

### MEDIUM

#### `F-15` — Projects without automated tests are forced into dummy checks or blocked entirely
- **Severity:** Medium
- **Status:** **New discovery** (generalized beyond Godot)
- **Affected Persona:** Non-technical user building a portfolio website, Roblox obby, or small Godot game
- **Exact Reproduction Steps:**
  1. Open an existing static HTML/CSS site or Roblox project with no automated test suite, or ask an AI to build one.
  2. Leave **Check commands** empty.
- **Expected Behavior:** Handoff either offers a lightweight built-in verification mode (e.g., syntax/link check or explicit "Manual review only — I will test changes myself with Try it" mode with honest UI labeling instead of a green "Verified" badge).
- **Actual Behavior:** Both `build_settings()` (`project_setup.py:88-89`) and `parse_proposal()` (`new_project.py:191-193`) hard-reject empty `checks`. Users are forced to invent dummy commands (`echo ok`), which breaks trust by showing false green checkmarks.
- **Relevant Source Files:** `tools/factory/project_setup.py:87-89`, `tools/factory/new_project.py:191-193`.
- **Recommended Solution:** Support an explicit `"manual_only": true` contract mode when no automated tests exist, clearly labeling tickets as `"Needs your check (no automated tests)"` instead of `"Verified"`.
- **Suggested Acceptance Test:** Set up a plain HTML folder in manual-check mode; verify changes can be made, previewed with Try it, and approved without fabricating fake test commands.

---

#### `F-16` — Moving or renaming a project folder silently orphans all Handoff settings; dead recent projects cannot be removed
- **Severity:** Medium
- **Status:** **New discovery**
- **Affected Persona:** Non-technical user
- **Exact Reproduction Steps:**
  1. Create or set up a project in Handoff (`~/Handoff Projects/my-game`).
  2. Rename the folder in Explorer/Files to `my-obby` (or delete it).
  3. Reopen Handoff.
- **Expected Behavior:** Handoff allows removing missing entries from Recent, and offers to relink settings when a moved/renamed folder is opened.
- **Actual Behavior:** `set_up_settings_file()` (`config.py:68-73`) hashes the absolute path (`sha256(str(root.resolve()))`). Renaming the folder breaks the hash lookup, forcing full re-setup. Deleted folders stay in `projects.json` (and if `recent[0]` was deleted, `choose_at_start()` errors on *every* launch until another project is opened), with no "Remove from recent" button in the UI.
- **Relevant Source Files:** `tools/factory/config.py:68-73`, `tools/factory/projects.py:62-92, 173-178`, `tools/factory/app_ui/web/projects.js:28-41`.
- **Recommended Solution:** Add a "Remove" button on missing recent projects, drop/demote missing `recent[0]` after notifying once, and store a lightweight `.git/handoff-id` (local, untracked) to preserve settings across folder renames/moves.
- **Suggested Acceptance Test:** Rename a set-up project folder and open it at the new path; verify its saved checks and enabled AIs are preserved.

---

#### `F-17` — `SetupJobs` install/sign-in has no timeout, and Antigravity install error misleads about Node.js
- **Severity:** Medium
- **Status:** **New discovery**
- **Affected Persona:** Non-technical user on Linux/Windows
- **Exact Reproduction Steps:**
  1. On a minimal Linux desktop without `curl` or `npm`, trigger `SetupJobs.install("antigravity")`.
  2. Or start `sign_in` for any AI and close the browser without completing login.
- **Expected Behavior:** Missing `curl` explains that `curl` is needed or directs to the install guide (never mentions Node.js for a tool without `npm_package`). Hanging install/sign-in jobs time out cleanly after a bounded period (e.g., 5 minutes) with a retry message.
- **Actual Behavior:** `EXP 5A` confirmed `jobs.install("antigravity")` raises `"Install Node.js first, then come back, or use the install guide."` even though `CATALOG["antigravity"].npm_package == ""`. And `SetupJobs._spawn()` (`setup.py:557-588`) has no timeout, leaving stuck jobs in `"working"` forever until manual Cancel or restart.
- **Relevant Source Files:** `tools/factory/setup.py:480-485, 557-588`.
- **Recommended Solution:** Check `tool.npm_package` before mentioning Node.js, and enforce a configurable timeout on `install` (10 min) and `sign_in` (5 min) in `_spawn()`.
- **Suggested Acceptance Test:** Run `SetupJobs.install("antigravity")` with empty `PATH`; assert error does not mention Node.js. Run a hanging fake sign-in and verify timeout transitions job to `failed`.

---

#### `F-18` — Ticket drafting still assumes `pandas.DataFrame` and hardcodes `DF-1` ticket keys
- **Severity:** Medium
- **Status:** Partially covered by Claude's plan (`E12`/`M7` covers `pandas.DataFrame`, **unimplemented in baseline**); hardcoded `DF-1` prefix is a **New discovery**
- **Affected Persona:** Non-technical user and developers on any non-`data-factory` project
- **Exact Reproduction Steps:**
  1. Open a newly created web app or game project.
  2. Open **New ticket** (`index.html:347-385`) and click **Draft with AI**.
- **Expected Behavior:** Neutral placeholders, stack-neutral drafting prompt, and project-derived ticket prefix (or simple `#1`, `#2` for non-technical users).
- **Actual Behavior:** `drafting.py:36-38, 68-74` instructs the AI to write `"a small pure function that takes a pandas.DataFrame"` touching `"app/profiling.py"`. `index.html:347, 376, 384` shows `"Count the distinct values in each column"` and `"app/uniques.py"`. `drafting.py:170-174` names tickets `DF-1`, `DF-2` (for `data-factory`).
- **Relevant Source Files:** `tools/factory/app_ui/drafting.py:36-74, 170-177`, `tools/factory/app_ui/web/index.html:347-385`.
- **Recommended Solution:** Complete M7 (stack-neutral prompts and placeholders) and derive ticket prefix from the project name (e.g., `OBBY-1` or `#1`) instead of `DF`.
- **Suggested Acceptance Test:** Draft a ticket in a non-Python project; verify prompt contains no `pandas`/`DataFrame` references and generated key does not default to `DF-1`.

---

#### `F-19` — Linux desktop shortcut generator writes a broken `uv run --project <user-project> data-factory app` command
- **Severity:** Medium
- **Status:** **New discovery**
- **Affected Persona:** Linux user
- **Exact Reproduction Steps:**
  1. On a Linux machine where `uv` is installed, open any user project (not `data-factory` itself) in Handoff.
  2. Go to **Set up** and click **Add Handoff to the applications menu**.
- **Expected Behavior:** The `.desktop` entry launches the installed Handoff app (or the `data-factory` repo if running from source), NOT `uv run --project <user-project> data-factory app`.
- **Actual Behavior:** `add_shortcut(self.root)` (`setup.py:616-638`) passes `self.root` (the user's project folder!) to `uv run --project <root> data-factory app`. Clicking the launcher fails immediately because the user's project does not depend on `data-factory`.
- **Relevant Source Files:** `tools/factory/setup.py:601-638`, `tools/factory/app_ui/controller.py:231-232`.
- **Recommended Solution:** Hide the shortcut button when running inside the packaged desktop app (`.deb`/AppImage already provides its own launcher), and when running from source use `config.ROOT` (not `self.root`) plus `--project <self.root>`.
- **Suggested Acceptance Test:** Call `add_shortcut(Path("/tmp/my-game"))`; verify the generated `Exec=` line does not pass `/tmp/my-game` to `uv run --project`.

---

#### `F-20` — Multi-AI handoff erases the first AI's Git attribution when a pre-commit hook fails on partial work, and sends thin context
- **Severity:** Medium
- **Status:** **New discovery**
- **Affected Persona:** Both personas
- **Exact Reproduction Steps:**
  1. Enable a pre-commit hook (e.g., syntax/lint check) in a project.
  2. Have `claude` stop mid-edit with a syntax error and hit `"usage limit"`.
  3. `_save_unfinished()` commits with `--no-verify` and `Agent-Hooks: skipped`.
  4. Have `codex` pick up the ticket and finish it.
- **Expected Behavior:** Both AIs' contributions are recorded (e.g., `Co-Authored-By` / `Agent-Continued-From: claude` trailer and visible on the review card), and `codex` receives a structured handoff summary (changed files, diff stat, what failed/stopped).
- **Actual Behavior:** In `EXP 4B`, `_continue_work()` (`engine.py:751-752`) soft-reset `head = HEAD^` because of `HOOKS_SKIPPED`, so `codex`'s final commit squashed `claude`'s commit and carried **only** `Agent-Lane: codex`. Once the ticket reached `review`, `resume_branch` was cleared, so the board card also showed only `codex`. Meanwhile, `codex` received only a 1-sentence generic resume note (`model.py:89-90`).
- **Supporting Evidence:** `EXP 4B` output: `Git commits on agent/codex/T-1-impl: 879478d T-1: Add full greeting | codex` (Claude absent from Git log).
- **Relevant Source Files:** `tools/factory/engine.py:747-754, 894`, `tools/factory/model.py:89-90, 209-210`.
- **Recommended Solution:** Always emit an `Agent-Continued-From: <prev_lane>` Git trailer and keep `contributors: ["claude", "codex"]` on the ticket object for UI display; include `git diff --stat` and a brief summary of modified/created files in the handoff section of `.factory/task.md`.
- **Suggested Acceptance Test:** Run `EXP 4B` with a pre-commit hook; assert final commit trailers contain both `claude` and `codex`, and `.factory/task.md` for `codex` lists `app.py` and `helper.py`.

---

#### `F-21` — No AI switching or fallback when an AI hits quota during "Start something new"
- **Severity:** Medium
- **Status:** **New discovery**
- **Affected Persona:** Non-technical user with 2+ subscriptions
- **Exact Reproduction Steps:**
  1. Start a new project with `claude`.
  2. `claude` hits its quota limit before writing `.factory/start.json`, transitioning the start to `NOT_WRITTEN`.
  3. Try to finish the project with `codex` instead.
- **Expected Behavior:** Handoff offers to switch to another ready AI (or automatically hands off) to finish generating the starter project in the same folder.
- **Actual Behavior:** `_ask_again()` (`new_project.py:833-838`) unconditionally reuses `start["ai"]` with no option to choose another AI. The user must Cancel and start over with a *different* project name (because the original folder now exists and `create_project_folder` refuses existing folders).
- **Relevant Source Files:** `tools/factory/new_project.py:833-838, 905-907`.
- **Recommended Solution:** Allow `_ask_again` (and `_repair`) to accept an optional `ai` override, and prompt the user to switch AIs when `explain_failure` detects a usage limit.
- **Suggested Acceptance Test:** Fail generation with a quota-limited fake AI; call `act(id, "generate", {"ai": "codex"})`; verify `codex` finishes the project in the same folder.

---

#### `F-22` — First-run AI test results are not carried into opened projects, and `check_repository` skips `refresh_path()`
- **Severity:** Medium
- **Status:** **New discovery**
- **Affected Persona:** Non-technical user
- **Exact Reproduction Steps:**
  1. Install Git while Handoff is open, then try to open an existing folder (`projects.py:133`).
  2. Test an AI (e.g., Gemini) on the opening page (`first-run/.factory/setup.json`), then create/open a project and check the Set up tab.
- **Expected Behavior:** Installing Git is detected immediately without restarting Handoff; an AI tested in first-run stays marked "Ready" in opened projects.
- **Actual Behavior:** `check_repository()` (`projects.py:133`) calls `shutil.which("git")` without calling `refresh_path()`. And `setup_view()` (`setup.py:346`) only reads `<project_root>/.factory/setup.json`, ignoring test results saved in `settings_folder()/first-run/.factory/setup.json`.
- **Relevant Source Files:** `tools/factory/projects.py:133`, `tools/factory/setup.py:169-175, 346`, `tools/factory/app_ui/controller.py:193`.
- **Recommended Solution:** Call `refresh_path()` at the start of `check_repository()`, and store global CLI test results in `settings_folder()` (shared across `first-run` and all projects for identical lane commands).
- **Suggested Acceptance Test:** Pass `test_lane` in `first-run`; open a project; verify `setup_view()` reports `is_tested: True` for that AI.

---

### LOW

#### `F-23` — Heavy developer jargon and internal `data-factory` leaks across the UI
- **Severity:** Low (Medium for non-technical UX perception)
- **Status:** Partially known (prior audits noted `open.html` and Godot jargon; `index.html` landing/dialog leaks are **New discoveries**)
- **Affected Persona:** Non-technical user
- **Exact Reproduction Steps:** Open `index.html` Landing view, Insights tab, and Project Details dialog.
- **Actual Behavior:** Uses terms like `"Multi-agent coding factory"`, `"Thompson sampling"`, `"gates"`, `"unfinished branch"`, `".factory/runs.jsonl"`, and leaks `uv run data-factory app --port 0 --project "/path/to/project"` in the Project Details dialog (`index.html:52-53`).
- **Relevant Source Files:** `tools/factory/app_ui/web/index.html:50-55, 102-203, 323`, `tools/factory/app_ui/web/open.html:14-15, 90-95`.
- **Recommended Solution:** Rewrite landing/board/insights copy in plain consumer language, hide CLI instructions behind a developer-only toggle, and replace "factory" / "gates" / "lanes" with "team" / "checks" / "AIs".
- **Suggested Acceptance Test:** Copy audit against a non-technical glossary; zero occurrences of `data-factory`, `Thompson sampling`, or `factory.yaml` on default user-facing screens.

---

#### `F-24` — Desktop engine crash message tells GUI users to `"see the log in the terminal"` with no log file on disk
- **Severity:** Low (High when a crash happens)
- **Status:** **New discovery**
- **Affected Persona:** Desktop app user (Windows / Linux)
- **Actual Behavior:** `desktop/src-tauri/src/engine.rs:155` displays `"it kept stopping; see the log in the terminal"` and writes engine output only via `eprintln!`, which vanishes on Windows GUI and Linux desktop launches.
- **Relevant Source Files:** `desktop/src-tauri/src/engine.rs:154-157, 242-249`.
- **Recommended Solution:** Write rotating engine logs to `<settings_folder>/logs/engine.log` and show a **"Copy diagnostics"** / **"Open log folder"** button on the failure screen.
- **Suggested Acceptance Test:** Force 6 engine crashes in Tauri test; verify `engine.log` contains stderr lines and failure UI shows the log path.

---

#### `F-25` — Ticket drafting cannot be cancelled and has no progress indicator beyond static text
- **Severity:** Low
- **Status:** **New discovery**
- **Affected Persona:** Both personas
- **Actual Behavior:** Once **Draft with AI** is clicked (`controller.py:517-594`), `DRAFT_TIMEOUT_SECONDS = 600` (10 minutes) with no Cancel button or endpoint; closing the drawer leaves the AI running in the background and `drafting_lanes` occupied.
- **Relevant Source Files:** `tools/factory/app_ui/controller.py:517-594`, `tools/factory/app_ui/web/index.html:353-361`.
- **Recommended Solution:** Add `POST /api/tickets/draft/cancel` calling `stop_commands({folder})` and expose a Cancel button in the composer drawer.
- **Suggested Acceptance Test:** Start a slow fake draft, click Cancel, verify process exits and worktree is removed.

---

#### `F-26` — Approval wording falsely promises `"Nothing here has run yet"` after AI generation
- **Severity:** Low (High for trust accuracy)
- **Status:** **Existing known issue / Covered by Claude's plan (E6 — unimplemented in baseline)**
- **Actual Behavior:** `open.html:80` states *"Nothing here has run yet. These commands run only after you approve them"*, even though the generating AI already ran with edit/tool permissions (e.g., `claude --permission-mode acceptEdits`, `codex --sandbox workspace-write`).
- **Relevant Source Files:** `tools/factory/app_ui/web/open.html:80`.
- **Recommended Solution:** Clarify to *"None of the setup, check, or try commands below have run yet"* and clearly disclose what the generating AI was permitted to do.
- **Suggested Acceptance Test:** Assert `open.html` does not claim "Nothing here has run yet".

---

#### `F-27` — No user-visible privacy/data-disclosure summary and no secret-scanning guard before sending code to AIs
- **Severity:** Low (Medium for trust/privacy)
- **Status:** **New discovery**
- **Affected Persona:** Both personas
- **Actual Behavior:** Handoff invokes third-party CLIs (`claude`, `codex`, `agy`, `gemini`) inside a worktree copy of the repository. While Handoff excludes `.factory/` and never commits `lanes.local.yaml`, any untracked or committed `.env`/credential files in a user's existing repo (or new project folder) are readable by the AI CLI, and Handoff never explains to a non-technical user *what files leave their computer* to AI providers or what each AI is allowed to do (`acceptEdits` vs `workspace-write` vs Docker isolation).
- **Relevant Source Files:** `tools/factory/default_lanes.py:12-59`, `tools/factory/engine.py:662-669`.
- **Recommended Solution:** Add a concise, honest "Privacy & permissions" note on Setup/Start explaining that project files are sent to the chosen AI provider under the user's own subscription, and warn if `.env` or key files exist in the repository before running an AI.
- **Suggested Acceptance Test:** Open a repo containing a committed `.env` file; verify Handoff displays a non-blocking privacy warning before the first AI run.

---

#### `F-28` — Folder picker (`Browse…`) fails on macOS and minimal Linux desktops lacking `tkinter`; Windows `join_command` breaks on embedded quotes
- **Severity:** Low
- **Status:** **New discovery**
- **Affected Persona:** macOS and Linux users; Windows users with quoted check arguments
- **Actual Behavior:** `folder_dialog.py:22-23` disables Browse on macOS completely and relies on `tkinter` on Linux (often absent on Debian/Ubuntu unless `python3-tk` is installed). Meanwhile, `new_project.py:211-213` wraps Windows arguments containing spaces in `"..."` without escaping internal `"` characters.
- **Relevant Source Files:** `tools/factory/folder_dialog.py:20-44`, `tools/factory/new_project.py:207-214`.
- **Recommended Solution:** Use `tauri-plugin-dialog` in the desktop app for native OS folder pickers on Windows, macOS, and Linux (falling back to `zenity`/`kdialog`/`tkinter` only in plain browser mode); properly escape quotes in `join_command`.
- **Suggested Acceptance Test:** Round-trip `["python", "-c", 'print("hi world")']` through `join_command` + `parse_commands` on Windows; verify native dialog works without `tkinter`.

---

## 4. Newly Discovered Issues That Previous Audits Missed

Previous audits (`Handoff new-user project creation audit.md`, Codex's two reports, and the V0.1 audits) caught the `open.html` setup Catch-22, missing plan labels, `NoProject` API dispatch, missing Try runner, and `pandas` drafting templates. **They missed all 16 of the following issues discovered in this audit:**

1. **`F-01` (Critical):** Partial M1–M3 landing broke `open.html` — all 5 AIs (even uninstalled) render as enabled and selectable immediately while `is_checking: true`, and `new-project.js` never polls again.
2. **`F-02` (Critical):** Local-only parallel approval dead-end — approving Ticket 1 fast-forwards `main` and permanently bricks all other `review` tickets because `apply_locally` refuses them AND `retry()` forbids `review` tickets.
3. **`F-03` (Critical):** Complete absence of diff/change inspection in the UI — every approval is blind.
4. **`F-04` (Critical):** Real-world Claude Code (`"You've hit your limit · resets 6pm"`, `"out of extra usage"`, `429 overloaded_error`) and Codex (`"weekly limit (429)"`, `"Insufficient quota"`) quota messages are NOT matched by `DEFAULT_LANES` `limit_patterns`.
5. **`F-05` (High):** Quota cooldown ignores reset times, is hardcoded to 60 min in RAM (`time.monotonic()`), is wiped on restart, and has no manual "Resume" control.
6. **`F-07` (High):** No UI or API to edit, cancel/delete, reject/request revisions on a ticket, or undo a merged change.
7. **`F-08` (High):** Two Handoff windows on the same project run two concurrent `Dispatcher` instances simultaneously because `only_dispatcher_here()` only gates `recover_abandoned()`, not `_run_lanes()`, and Tauri has no single-instance lock.
8. **`F-09` (High):** Opening an existing non-Git folder has no "Initialize Git for me" flow, stranding non-technical users with existing projects.
9. **`F-11` (High):** Editing proposal commands on `open.html` is still blocked by missing programs from the *original* unedited proposal.
10. **`F-12` (High):** Clicking **Quit Handoff** inside the Tauri desktop app triggers a crash-restart loop instead of quitting.
11. **`F-13` (High):** External `https://` links (`target="_blank"`) have no `tauri-plugin-opener`, risking broken OAuth/install links in the desktop webview.
12. **`F-14` (High):** Cancelling a new project during `PROVING` fails to kill the running `setup`/`checks` process in the temp worktree.
13. **`F-16` (Medium):** Moving/renaming a project folder silently orphans its external settings (path-hash key), and deleted recent projects cannot be removed from Recent.
14. **`F-17` (Medium):** `SetupJobs.install("antigravity")` without `curl` tells the user to `"Install Node.js first"` (even though Antigravity doesn't use npm), and `SetupJobs._spawn` has no timeout.
15. **`F-19` (Medium):** Linux `add_shortcut()` writes `uv run --project <user-project> data-factory app`, which fails for every project other than `data-factory`.
16. **`F-20` (Medium):** Pre-commit hook failure on a quota-interrupted commit causes `_continue_work()` to squash-erase the first AI's Git attribution, and handoff context to the second AI is only a 1-sentence generic prompt.

---

## 5. Automatic AI Handoff and Quota-Recovery Assessment

### Incident Evaluated
> *Claude Code was implementing a feature and exhausted its weekly subscription quota halfway through editing a file. It stopped with unfinished, uncommitted changes and announced that it would resume automatically several hours later. Another AI subscription had available capacity.*

### Critical Distinction: Managed vs. External Sessions
- **Managed Handoff sessions** are CLI subprocesses spawned by `Dispatcher` inside isolated Git worktrees (`../<project>-worktrees/<KEY>-<lane>`). Handoff controls their lifecycle, kills their process group (`end_process_tree`) on exit, stages their partial edits (`git add -A`), and hands the branch to another lane.
- **External interactive sessions** (e.g., Claude Code, Codex, or Gemini CLI running in a user's terminal or IDE on the main working tree) are **completely invisible to Handoff**. Handoff cannot detect their quota exhaustion, cannot safely capture their uncommitted edits, and **cannot stop an external Claude Code session from auto-resuming at 6pm** and overwriting files in the main checkout. Handoff's only indirect defense is `apply_locally()` refusing to merge if the main checkout has uncommitted tracked changes (`engine.py:938-941`) — which still does not protect against an external session waking up *after* Handoff merges.

### Capability-by-Capability Verdict (Managed Sessions)

| Requirement | Status Today | Evidence & Gap |
| --- | --- | --- |
| **Detect quota exhaustion correctly** | **FAIL** | `EXP 1` & `EXP 4A`: Real Claude weekly limit (`"You've hit your limit · resets 6pm"`) and Codex (`"weekly limit (429)"`, `"Insufficient quota"`) are **missed**. Only exact substrings (`"usage limit"`, `"limit reached"`, `"rate limit"`) match. |
| **Distinguish quota exhaustion from other failures** | **PARTIAL** | `usage.py:limit_text()` smartly filters JSON output so test output containing `"rate limit"` doesn't trigger false positives, and `why_unavailable()` separates signed-out / not-installed. However, missed quota wording falls through to `GATES_FAILED` / `needs_human`. |
| **Preserve partially completed work & newly created files** | **PASS (when quota is detected)** | `EXP 4B`: `_save_unfinished()` runs `git add -A` (excluding `.factory/`), preserving both half-edited tracked files (`app.py`) and newly created untracked files (`helper.py`), even falling back to `--no-verify` if hooks reject syntax errors. |
| **Transfer sufficient context to replacement AI** | **WEAK** | `model.py:89-90`: Successor receives only one generic sentence (*"Another lane (claude) started this ticket and hit its usage limit..."*). No `git diff --stat`, no list of touched/created files, no summary of what Claude already completed. |
| **Select appropriate replacement automatically** | **PASS (with caveats)** | `eligible_lanes()` + learned routing picks another free, non-resting enabled lane (even crossing `takes` difficulty tiers when solo). Caveat: `new_project.py` has no fallback AI selection at all. |
| **Avoid repeating completed work** | **PARTIAL** | Files are preserved in the worktree, so the successor sees them on disk, but without a progress summary it must inspect the repo to figure out what is finished vs. half-written. |
| **Prevent two AIs modifying same work simultaneously** | **PASS (single window) / FAIL (two windows)** | Single window: `Dispatcher.reserved`, `YamlQueue` lock, and per-lane worktrees prevent overlap. Two windows (`F-08`): `only_dispatcher_here()` does **not** block a second dispatcher from running! |
| **Prevent original AI's auto-resumption from conflicting** | **PASS (managed) / IMPOSSIBLE (external)** | Managed: `run_cmd` runs `end_process_tree(process)` (`engine.py:133`), killing the CLI before returning, and the successor works in a separate worktree (`<KEY>-codex`). External: Handoff cannot prevent an external CLI from resuming in the main folder. |
| **Continue with different context window or tool permissions** | **WEAK** | No context-window awareness. Tool permission mismatch is real: if `claude` starts a JS/Godot ticket and hands off to `antigravity` (`agy`), `agy` is restricted to Python commands (`default_lanes.py:47`) and cannot run `npm test` or `godot` (though Handoff still runs gates itself after `agy` exits). |
| **Verify the combined result** | **PASS** | `_run_checks_on()` runs the project's full contract checks on a clean detached worktree of the exact combined commit. |
| **Explain the handoff to the user in ordinary language** | **PASS (transient) / WEAK (persistent)** | Live banner (`app.js:630`) says *"Handoff: codex picked up T-1 where claude left off"* — very clear! However, the banner disappears after 12s and the finished `review` card clears `resume_branch`, hiding the handoff history. |
| **Record which AI contributed what** | **PARTIAL / BUGGY** | `.factory/runs.jsonl` records both runs (`resumed_from: "claude"`). **Bug (`F-20`):** When a pre-commit hook fails on the partial commit, `_continue_work()` squashes over Claude's commit, erasing `Agent-Lane: claude` from Git history. |
| **Handle every available AI reaching its limit** | **WEAK** | Every lane enters 60-min cooldown; UI shows countdowns, but does not clearly say *"All your AIs are at their limits — work is paused and saved"* or offer a manual wake-up button. |
| **Resume work after quotas reset** | **WEAK** | Hardcoded 60-min timer ignores actual reset time (e.g., 5-hour or 7-day weekly reset) and is wiped on restart (`F-05`). |

---

## 6. Platform-Specific Findings

### Windows (Fresh PC without Git, Node.js, or AI CLIs)
- **Unsigned installer:** NSIS installer (`tauri.installer.conf.json`) is unsigned, triggering Windows SmartScreen (*"Windows protected your PC"*).
- **PATH refresh:** `paths.py` reads `HKCU\Environment` and `HKLM\...\Environment` (good!), **but** `projects.py:check_repository()` does not call `refresh_path()` before checking `git`.
- **Native installers:** `setup.py` runs `powershell -NoProfile -ExecutionPolicy Bypass -Command "irm <url> | iex"`. Corporate/antivirus tools frequently flag `irm | iex`, and `codex`'s `https://chatgpt.com/codex/install.ps1` must be verified against live vendor docs.
- **No `git` breaks `test_lane`:** `setup.py:438` ignores `git init -q` failure; if Git isn't installed yet, `codex exec` refuses to run outside a Git repo.
- **Command quoting:** `new_project.py:211-213` (`join_command`) does not escape embedded `"` on Windows.
- **No external link opener & Quit bug:** `F-12`, `F-13`.

### Linux Desktop (`.deb` / `AppImage`)
- **Broken Applications Menu shortcut (`F-19`):** `setup.py:616-638` generates `Exec=uv run --project <user-project> data-factory app`, which fails for every user project.
- **Minimal desktop lacks `curl` and `tkinter`:** Missing `curl` makes `antigravity` install falsely tell the user to install **Node.js** (`F-17`); missing `python3-tk` breaks **Browse…** (`F-28`).
- **Missing log file on crash (`F-24`):** Desktop launch has no terminal, yet `engine.rs:155` tells users to `"see the log in the terminal"`.
- **No external link opener & Quit bug:** `F-12`, `F-13`.

### macOS
- **Browse disabled (`F-28`):** `folder_dialog.py:22-23` unconditionally refuses to open a folder dialog on macOS, forcing users to manually paste full paths.
- **No macOS bundle workflow:** Only Windows NSIS and Linux `.deb`/AppImage are built in release workflows.

### Plain Browser vs. Desktop Shell
- Switching/opening projects exits the Python server with `RESTART_EXIT_CODE = 75` (`server.py:353`), leaving a plain browser tab stuck on `"Opening <name>…"` forever.

---

## 7. Missing Product Capabilities & Blocked/Unavailable Environments

### Missing Capabilities Users Reasonably Expect
1. **In-app diff & change viewer** before approving work (`F-03`).
2. **"Try it" runner** to launch and interact with the built project (`F-06`, planned in M6).
3. **Full ticket management** (edit, cancel/delete, reject/request revisions, undo last approved change) (`F-07`).
4. **One-click Git initialization** for existing non-Git folders (`F-09`).
5. **Manual-verification mode** for projects without automated CLI tests (portfolio sites, Roblox, small Godot games) (`F-15`).
6. **Persistent, reset-aware quota management** with manual "Try again now" override (`F-05`).
7. **Live streaming activity** during multi-minute project generation and coding runs (users currently stare at an indeterminate bar or static text for up to 30 minutes).
8. **Clear privacy & subscription usage communication** (honest API-price vs. flat-rate subscription explanation — Insights shows `"Cost at API prices"`, which confuses flat-rate $20/mo ChatGPT/Claude subscribers unless clearly explained as an *equivalent* metric).

### Unavailable Environments & Blocked Scenarios (Recorded Separately)
The following were **not** executed live in this audit and were evaluated from source inspection only:
- **Fresh Windows 11 PC / VM** (NSIS installer, SmartScreen, PowerShell `irm | iex`, Windows registry PATH refresh, WebView2 `target="_blank"` behavior).
- **Packaged Linux `.deb` / `AppImage` desktop launch** (Tauri binary execution, WebKitGTK external link handling, live Quit button restart loop — confirmed in `engine.rs` and `setup.js` source).
- **macOS desktop environment** (confirmed `folder_dialog.py:22` refusal in source).
- **Live vendor installer URLs & real AI OAuth sign-in flows** (not executed per audit rules: no network installs, no real credentials, no real AI credits).
- **Disk-full (`ENOSPC`) and sudden power-loss tests** (atomic `.tmp` + `os.replace` verified in source for `projects.json`, `starts/*.json`, and `tickets.yaml`; `runs.jsonl` uses tolerant line-by-line JSON parsing; `recover_abandoned()` unlinks stale `index.lock`).

---

## 8. Recommended Implementation Priorities

1. **P0 — Unblock Onboarding & Local Approval (Finish M4–M7 + Fix New P0 Bugs):**
   - Fix `F-01` (async AI polling + setup cards on `open.html`).
   - Fix `F-02` & `F-10` (local approval stale-main recovery + accurate local button/log copy + fix `test_approval.py`).
   - Fix `F-03` (add Review diff/file-change viewer so users never approve blind).
   - Ship M6 (**Try it** runner) and M7 (stack-neutral drafting + non-`DF` ticket prefix).
2. **P0 — Fix Core Quota Handoff & Concurrency Reliability:**
   - Fix `F-04` (real Claude/Codex/Antigravity quota patterns + reset-time parsing).
   - Fix `F-05` (persist cooldowns on disk + manual "Resume AI" button).
   - Fix `F-08` (single-instance Tauri lock + refuse second `Dispatcher` when `not is_alone`).
   - Fix `F-20` (preserve attribution trailer across hook-skipped squashes + richer handoff diff summary).
3. **P1 — Desktop Shell Polish & Everyday Lifecycle:**
   - Fix `F-12` (Quit Handoff exits Tauri cleanly), `F-13` (`tauri-plugin-opener` for external links), `F-24` (file-backed engine log).
   - Fix `F-07` (edit, cancel, request revisions, undo local merge).
   - Fix `F-09` (initialize Git for existing non-Git folders) and `F-11` (don't block edited proposals on removed programs).
   - Fix `F-14` (kill proof worktree process on Cancel).
4. **P2 — Broad Project Support & Trust:**
   - Fix `F-15` (manual-check mode for testless projects), `F-16` (settings resilience on folder rename + remove dead recent), `F-17`, `F-19`, `F-21`, `F-22`, `F-23`, `F-27`, `F-28`.

---

## 9. Release-Readiness Score: **34 / 100**

| Category | Weight | Score | Justification |
| --- | --- | --- | --- |
| **1. First Install & Onboarding** | 20 | **5 / 20** | Backend M1–M3 pieces exist, but `open.html` is broken by `F-01`, lacks AI setup UI, and desktop shell has Quit (`F-12`) and external-link (`F-13`) bugs. |
| **2. Project Creation & Opening** | 15 | **6 / 15** | Strong proposal safety & clean-copy proof, but no Try it (`F-06`), no Git init for existing folders (`F-09`), edited-proposal block (`F-11`), and weak support for non-CLI stacks. |
| **3. Everyday Management & Review** | 15 | **3 / 15** | Blind approval (`F-03`), local approval dead-end (`F-02`), no edit/cancel/reject/undo (`F-07`), `pandas`/`DF-1` leaks (`F-18`). |
| **4. Multi-AI Quota Handoff (Core)** | 20 | **7 / 20** | Worktree isolation and partial-file preservation work well, **but** real Claude/Codex limit messages fail (`F-04`), cooldowns ignore reset times & vanish on restart (`F-05`), attribution is squashed on hook failure (`F-20`), and two windows race (`F-08`). |
| **5. Failure, Recovery & Safety** | 15 | **8 / 15** | Solid `protect_violations`, `no_push_environment`, atomic saves, and crash recovery; penalized by `F-08`, `F-14`, `F-17`, and `test_approval.py` failing at baseline. |
| **6. UX, Jargon & Trust** | 15 | **5 / 15** | Clean visual aesthetic, but heavy developer jargon (`F-23`), misleading approval/GitHub copy (`F-10`, `F-26`), and no crash diagnostics (`F-24`). |
| **TOTAL** | **100** | **34 / 100** | **Not ready for real users.** |

---

## 10. Ten Most Important Fixes Before Releasing to Real Users

1. **Fix real-world quota detection & reset-aware persistent cooldowns (`F-04`, `F-05`)** — Without this, Handoff's signature feature fails on actual Claude Code and Codex limits.
2. **Fix `open.html` async AI discovery + first-run AI setup cards (`F-01`, `F-06`)** — Currently every uninstalled AI looks selectable and new users have no path to install/sign in.
3. **Fix the local-approval stale-main dead-end & accurate local UI copy (`F-02`, `F-10`)** — Approving one ticket must never permanently brick all other finished tickets, and local approvals must never say "send to GitHub".
4. **Add an in-app Review diff & file-change viewer (`F-03`)** — Users must be able to see what changed before approving.
5. **Ship the "Try it" project runner (`F-06`)** — Non-technical users verify their project by running and interacting with it, not by reading pytest output.
6. **Add basic ticket lifecycle controls: edit, cancel, request revisions, and undo (`F-07`)** — Users must be able to recover from mistakes without opening `tickets.yaml` or a terminal.
7. **Block concurrent dispatchers & add Tauri single-instance lock (`F-08`)** — Opening Handoff twice must never corrupt worktrees or double-spend AI accounts.
8. **Fix Tauri desktop Quit (`F-12`), external browser links (`F-13`), and file-backed engine logs (`F-24`)** — Essential desktop hygiene so installs, OAuth sign-ins, quitting, and crash support actually work.
9. **Add one-click Git initialization for existing non-Git folders (`F-09`) and stop blocking edited proposals on removed programs (`F-11`)** — Removes two immediate brick walls in project setup.
10. **Preserve multi-AI attribution across hook-skipped handoffs and enrich handoff context (`F-20`)** — Ensures the successor AI knows what was already done and both AIs are honestly credited.

---

## 11. Regression Checklist for Claude and Codex

- [ ] **Baseline gate:** `python tools/gate.py all` and `python -m unittest discover tools/tests` pass 100% (including fixed `test_approval.py`).
- [ ] **Async AI discovery (`F-01`):** `open.html` polls until `is_checking === false`, disables unready AIs, and shows Install / Sign in / Test it cards without losing form inputs on refresh.
- [ ] **Real quota fixtures (`F-04`):** Simulated runs with `"You've hit your limit · resets 6pm (Asia/Karachi)"`, `"You're out of extra usage"`, `"429 overloaded_error"`, and Codex `"weekly limit (429)"` / `"Insufficient quota"` all trigger `outcome == "quota"`, preserve tracked + untracked files, cool down the exhausted lane, and hand off to the next AI.
- [ ] **Persistent cooldowns (`F-05`):** Cooldown survives engine restart and can be cleared manually by the user.
- [ ] **Attribution & handoff context (`F-20`):** Quota handoff with a failing pre-commit hook preserves both AIs in Git trailers and ticket metadata, and passes a diff summary to the successor.
- [ ] **Local approval & parallel tickets (`F-02`, `F-10`):** On a local-only project, approving Ticket 1 updates `main` with local-only wording (no "GitHub" text), and Ticket 2 in `review` can be updated/re-checked and approved from the UI.
- [ ] **Diff viewer & ticket controls (`F-03`, `F-07`):** User can inspect changed files/diff before approving, edit/cancel a queued ticket, send a `review` ticket back with feedback, and undo an approved local change.
- [ ] **Try it (`F-06`):** Approved `try` command runs `setup` then `try` in the real project folder, streams bounded output, and Stop/switch/quit terminates the process tree.
- [ ] **Concurrency (`F-08`):** Second `Dispatcher` refuses to start when `.factory/running.lock` is held; Tauri enforces single instance.
- [ ] **Desktop shell (`F-12`, `F-13`, `F-19`, `F-24`):** Clicking Quit exits Tauri without restarting; `target="_blank"` opens the OS browser; engine logs write to disk; Linux shortcut does not use `uv run --project <user-project>`.
- [ ] **Cancel during proof (`F-14`) & edited proposal (`F-11`):** Cancelling `PROVING` kills the temp worktree process; editing `checks` to remove a missing program allows approval.
- [ ] **Existing non-Git folder (`F-09`) & renamed folder (`F-16`):** Non-Git folder offers guided Git init; dead recent projects can be removed.

---

## Final Honest Answer

> **"If I gave Handoff to someone who knows nothing about programming but pays for two AI subscriptions, could they go from an idea to a working, maintainable project without asking a developer for help?"**

**No — not today.**

Right now, that user would hit their first dead-end within 60 seconds on the opening screen (uninstalled AIs appearing selectable with no way to install or sign in to them before a project exists). Even if a developer pre-installed Git and both AI CLIs for them, they would still be unable to run or preview the finished project (**no Try it button**), unable to see what an AI actually changed before approving (**no diff viewer**), unable to edit, reject, or undo a bad change without a terminal, and — if their first AI hit a real Claude Code weekly limit mid-feature — Handoff would **miss the quota message completely** and dump the task into *"Needs you"* instead of handing it off to their second subscription.

The underlying safety architecture (isolated worktrees, clean-copy verification, protected rules, no unapproved pushes) is genuinely strong and worth building on. Fixing the ten items in Section 10 will close the gap between an impressive internal developer prototype and a product you can actually hand to a non-technical friend.
