# Installable app: plan

Written Sun 2026-12-13. Approved the same day with the recommended answer to every decision below.
Tick the Progress list as each phase finishes.

## Goal

Anyone can install Handoff from one file and run it like any other application. On first launch
a setup wizard takes them from nothing to a running factory:

1. Pick a project folder, or several. Each keeps its own tickets.
2. Connect the AI tools they already pay for. The wizard finds each one, checks the sign-in and
   tests it with one click.
3. Write the first ticket and press Start.

Nobody edits YAML, runs `doctor` or learns a CLI's flags.

## What the real test showed (Sun 13:30)

A real run worked: Antigravity drafted the ticket, Codex built DF-1 and Antigravity wrote DF-2's
tests. Both passed every check first try. It ran local-only (`remote: local-only` in
`lanes.local.yaml`). Getting there took steps an end user could not do:

- **Hand-editing YAML** to add a lane. `agy` is not in `factory.yaml`.
- **Knowing the CLI's quirks.** Headless `agy` refuses every shell command until each program
  is allowed by name (`command(python3)`). `command(python3 *)` does not match.
  `--dangerously-skip-permissions` works but allows everything. We use the allow-list.
- **Snags:**
  1. `data-factory plan` crashes when `tickets.yaml` does not exist yet.
  2. After the server restarts, an open page stays broken (the token changes) until a manual
     reload.
  3. The composer offers lanes that are switched off as "Drafted by".
  4. With five lanes, two share a colour (`--series-1..4`).
  5. On/off switches are held in memory only and reset when the app restarts.
  6. No usage parser for `agy`: tokens are in its JSON, but cost and tokens show as "–".

## Rules that do not change

- **Logins stay with each tool.** The app never asks for, sees or stores a password, API key or
  token. It runs the tool's own status check, or a tiny test prompt. If the user is not signed
  in, it shows the tool's sign-in command to run in a terminal, with a "Check again" button.
- **Personal settings live in `lanes.local.yaml`**, which is gitignored.
- **The gates stay deterministic and cost 0 tokens.**
- **Lanes cannot edit the rules they are graded by** (`AGENTS.md`). This plan changes `tools/`
  and `factory.yaml` as the owner, which is allowed. Agent lanes still may not.

## Order against tonight's deadline

The submission is due **tonight** (target 20:00, hard 23:59). Still open in `app-and-handoff.md`:
step 3 (script) and step 4 (video). Phases 1–4 below take several days. They are not for
tonight.

**Recommendation:**

- **Before submission, only if there is time after the script:** Phase 0 (about 1 h). It makes
  the demo smoother and adds Antigravity as a third real AI.
- **In the video:** mention the installer as the next step.
- **After submission:** phases 1–5.

## Phases

### Phase 0: quick fixes (about 1 h, safe before the deadline)

- Add an `antigravity` lane to `factory.yaml`, disabled by default like the others:
  - `--mode accept-edits`
  - the `command(...)` allow-list
  - `limit_patterns`
  - a comment explaining why the allow-list exists
- Add `usage_format: agy-json` in `tools/factory/usage.py`:
  - read `usage.input_tokens`, `output_tokens`, `cache_read_tokens` and `thinking_tokens`
  - estimate the cost from `prices`
  - add a test
- Snag fixes:
  1. A missing `tickets.yaml` is an empty queue (`queues.py:_read`).
  2. On a 403 from a stale token, the page reloads itself once (`app.js` `api()`).
  3. "Drafted by" lists only the lanes that are on.
  4. Lane colours: 6 series, or a hue picked from a hash of the lane name.
  5. On/off persists: `set_lane_enabled` writes `enabled:` into `lanes.local.yaml`.
- Tests: the existing 124 stay green, plus about 6 new ones.

### Phase 1: the project is a choice, not "this repo"

Today `config.ROOT` is the folder that holds `tools/`, so the factory can only work on its own
repo. `gate_command` runs `tools/gate.py` from inside the project.

- **Split app files from project files.**
  - Ship with the app: the engine, the gate runner, prompts, templates and the web UI.
  - Belong to the project: `factory.yaml`, `lanes.local.yaml`, `tickets.yaml`, `.factory/` and
    `AGENTS.md`.
- **Resolve the project root**, in this order:
  1. `--project PATH`
  2. the current folder, if it holds a `factory.yaml`
  3. the last project used (stored in the user's config folder)
  4. otherwise, the wizard asks.
- **`data-factory init`** (and the same step in the wizard) writes a starter `factory.yaml`
  with the stack detected from the project:
  - `pyproject.toml` → Python with ruff and pytest
  - `package.json` → Node with its `lint` and `test` scripts
  - `project.godot` → the Godot profile in `docs/stacks/`

  It also writes `AGENTS.md` if the project has none, and adds the local files to `.gitignore`.
- **The gate runs from the app.** `gate_command` defaults to the bundled runner with
  `--project <worktree>`, not `tools/gate.py` inside the project. The protected-files check moves
  with it.
- **This repo stays the demo project.** `data-factory demo` keeps working.

### Phase 1b: several projects, tickets kept apart

You can add several projects and switch between them. Each project's tickets stay its own.

- **What each project keeps, in its own folder:**
  - `factory.yaml`: stack, checks, rules
  - `tickets.yaml`: its queue
  - `.factory/runs.jsonl`: its history
  - its worktrees (`../<project>-worktrees`)
  - its `AGENTS.md`

  Ticket keys get a per-project prefix (`DF-1`, `WEB-1`), picked in `init`.
- **What belongs to the user, once for all projects** (`~/.config/handoff/`):
  - `lanes.yaml`: which AIs, models and takes. This replaces per-project `lanes.local.yaml`.
    A project can still override a lane, for example "never use local here".
  - `projects.yaml`: the list of projects (path, name, colour, last opened).
  - Sign-ins stay with each tool, as before.
- **One AI account, one usage limit.** A Claude limit hit in project A also rests Claude in
  project B. Cooldowns and "who is busy" live in one place for the whole app, and each lane works
  one ticket at a time across all projects.
- **Running:**
  - Each project has its own Start/Stop. One scheduler gives free lanes to the running projects
    in turn (round-robin, or a per-project priority).
  - Routing learns per project first, then from all projects for kinds it has not seen yet.
- **UI:**
  - A project switcher in the top bar (name, colour dot, count of tickets that need you).
    "Add project" opens Phase 1's picker and init.
  - The control room, composer and Insights show the selected project.
  - Lane cards show which project a lane is working for, for example
    "codex · working on WEB-3 (website)".
  - Insights has an "All projects" option for spend and pass rate across projects.
  - The API takes a `project` id on every ticket and history call. Lane state is global.
- **Tests:**
  - Two temp projects with the same ticket key never mix.
  - A limit hit in one project rests the lane in both.
  - The switcher keeps each project's board separate.

### Phase 2: checks run in the project's own environment

In a packaged app, `sys.executable` is the app itself, not a Python install. So `{python}` (used
at `engine.py:239`, `:242` and in `gate.py`) must mean the project's interpreter:

- `.venv/bin/python` (or `Scripts\python.exe` on Windows) if it exists
- else `uv run python` if `uv` is on PATH
- else `python3` / `python`.

The stack profile can override it with `interpreter:`. The wizard checks this once: it runs the
first check in the project and shows any failure in plain words ("ruff is not installed in this
project: run `uv add --dev ruff`").

### Phase 3: setup wizard (in the app)

- **Tool catalog** (`tools/factory/catalog.yaml`, shipped with the app). One entry per known
  tool: Claude Code, Codex, Gemini CLI, Antigravity (`agy`), and a local model through
  Codex + Ollama. Each entry holds:
  - display name and how to find it (binary name)
  - install command per OS, and its docs link
  - status command, if one exists (`claude auth status`, `codex login status`)
  - sign-in command (`claude`, then `/login`; `codex login`; `gemini`; `agy`)
  - headless command template with `{prompt}` and `{model}`
  - permission flags and the allow-list
  - `limit_patterns`, `usage_format`, `prices`, the default `takes`
  - list-models command, if any (`agy models`)
- **New endpoints** (`server.py`, `controller.py`, new `setup.py`):
  - `GET /api/setup`: project status, and for each tool in the catalog: installed, version,
    signed in (yes / no / unknown), enabled, model.
  - `POST /api/setup/project {path}`: open a project, or `init` one that has no
    `factory.yaml`.
  - `POST /api/setup/test {tool, model}`: run "create hello.py with add(a, b), then run
    `python -c ...`" in a throwaway git folder. Return pass/fail with the reason, for example
    "signed out", "a shell command was denied" or "usage limit".
  - `POST /api/setup/save {lanes}`: write `lanes.local.yaml`, keeping the user's other keys
    and comments where possible.
  - `POST /api/setup/custom {name, command, limit_patterns, takes}`: add your own tool; tested
    before saving.
- **Screens** (same three web files):
  - Setup replaces the landing page while no lane is enabled. It can be reopened from a gear in
    the top bar.
  - **Step 1, project:** a folder picker (a native dialog in the packaged app, a typed path in
    the browser), then init if the project needs it.
  - **Step 2, AI cards:** Not installed → install command with a copy button. Signed out →
    sign-in command and "Check again". Ready → model picker, takes, **Test it**, on/off.
  - **Step 3, review:** local-only or push and open PRs (explained in one line), then "Write the
    first ticket".
- **`doctor`** reuses `setup.py`, so the terminal and the app always agree.

### Phase 4: one file, installed like any app

- **Bundle** with PyInstaller. The factory needs only Python and PyYAML: leave out pandas,
  Streamlit and groq (the dashboard and bench stay developer tools), so the bundle stays small.
- **Window:** pywebview opens the UI in a native window. If the system has no webview (some
  Linux setups lack WebKitGTK), open the default browser instead. Closing the window stops the
  factory cleanly: lanes stop, and unfinished work is saved on its branch.
- **Per platform:**
  - Linux: an AppImage. Download, mark executable, run. Optional `.desktop` entry on first run.
  - macOS: a `.app` in a `.dmg`. Unsigned at first, so the first open needs right-click → Open.
    Signing and notarizing need an Apple Developer account ($99/yr).
  - Windows: an Inno Setup `.exe` with a Start-menu shortcut. Unsigned, so SmartScreen warns
    until a code-signing certificate is bought.
- **CI:** a GitHub Actions matrix (ubuntu, macos, windows) builds all three on each `v*` tag and
  attaches them to a GitHub Release.
- **Checked at launch, never bundled:**
  - git, required
  - the AI tools: each user installs and signs in to their own
  - `uv`, recommended: the wizard offers its official one-line installer and asks first.
- **Later:** auto-update. For now the app checks GitHub Releases and shows "a new version is
  available".

### Phase 5: verification

- **Unit tests:** project-root resolution, `init` stack detection, catalog loading, interpreter
  choice, `agy-json` parsing, the setup endpoints with fake tools on PATH, and `lanes.local.yaml`
  round-trips.
- **The existing suite stays green**, and so does `data-factory demo`.
- **Clean-machine test:** the AppImage in a fresh Linux VM or container with no Python. Install
  → pick a sample project → connect one tool → draft → run → review. The same on a Windows VM
  and a Mac if one is available.
- **One real end-to-end run on a project outside this repo.**

## Risks

- **AI tools change their flags and sign-in commands between versions.** The catalog keeps them
  as data, and Test it catches breakage.
- **Windows:** paths, `.cmd` shims for npm-installed tools (`codex`, `gemini`), and shell
  quoting of `{prompt}`. Pass arguments as a list and never through a shell.
- **Unsigned apps** warn on macOS and Windows. Say so on the download page.
- **pywebview on Linux** may lack a backend. The browser fallback covers it.
- **Scope:** phases 1–4 are several days of work, which is why they wait until after submission.

## Decisions for the owner

1. **Timing:** Phase 0 before tonight's submission (only after the script), and phases 1–5
   after? Recommended: yes.
2. **Window:** a native window (pywebview, with the browser as fallback), or always the
   browser? Recommended: native window.
3. **Platforms:** all three at once, or Linux first and the others once it works? Recommended:
   Linux first.
4. **Code signing:** skip for now and accept the first-open warnings? Recommended: skip.
5. **Several projects running at once:** share free AIs in turn (round-robin), or let one project
   have priority? Recommended: round-robin, with an optional priority per project.

## Progress

- [x] Phase 0: Antigravity lane in `factory.yaml`, `agy-json` usage, snags 1–5. 137 tests (13 new)
  and the gate pass. Checked live: agy drafts through the app with JSON output; five lanes, five
  colours; a switch survives a restart; the open page reloads itself after a restart.
- [ ] Phase 1: project as a choice, `init`, gate runs from the app
- [ ] Phase 1b: several projects, tickets kept apart, user-level lanes, shared cooldowns, switcher
- [ ] Phase 2: checks in the project's environment
- [ ] Phase 3: setup wizard (catalog, endpoints, screens, `doctor` reuses it)
  - Done in the browser app: install, sign in, test, on/off, local or GitHub, first ticket.
  - Left: project picker (needs Phase 1), model picker, adding a custom tool.
- [ ] Phase 4: PyInstaller + pywebview, AppImage / dmg / exe, CI release
  - Done on `feat/installable-app` (2026-12-20), Windows first because the testers use Windows:
    the Tauri shell (not pywebview) shows the Handoff page and starts the engine bundled with it
    as a PyInstaller folder. CI builds an NSIS installer (current user, no admin), installs it on
    the runner and checks the installed engine (`desktop/engine/smoke_engine.py`).
  - The engine chooses the project: `--project`, else the last one opened, else an "Open a
    project" page (typed path, recent list). Opening another one restarts the engine on it
    (exit code 75). Recent projects live in the user's settings folder (`tools/factory/projects.py`).
  - Done on `feat/tester-blockers`: a Browse button (the engine shows Tk's folder dialog; not on
    macOS), setting up a project with no `factory.yaml` in the app (commands typed by the person,
    proved on a clean copy, settings kept in the settings folder, working files in
    `.git/info/exclude`), the engine running the contract's `setup` commands before the checks,
    and a GitHub release on a `v*` tag.
  - Left: the AI proposing the setup, the demo in the installed app, macOS and Linux bundles,
    signing, and a try on a clean Windows PC.
- [ ] Phase 5: tests, clean-machine run, one real outside project
