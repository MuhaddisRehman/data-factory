# Workshop desktop app: plan

> **Cut for now (2026-12-18).** No scene, art or animation work until the first testers have
> used Handoff. See `end-to-end-product.md`, the main track. The engine work from WS-1 is kept.

Written Mon 2026-12-14. Revised Tue 2026-12-15 after an outside audit and a second review pass (see
"Audit changes"). The stack and scope are approved; work starts at M0. The art style, code signing,
product name and licensing are still open (see "Decisions still open").
Tick the Progress list as each milestone finishes.

## Progress
- [x] Web visual MVP (`tools/factory/app_ui/web/workshop/preview.*`)
- [ ] M0 Foundations: built and checked on Linux (Tue 2026-12-15); waiting for the first CI run on macOS and Windows
- [x] M1a Sessions (multi-session engine): Tue 2026-12-15; see "M1a notes"
- [ ] M1b Scene: built and checked on Linux (Tue 2026-12-15); waiting for your look at the animation; see "M1b notes"
- [ ] M2 Live output
- [ ] M3 Review and merge
- [ ] M4 Chat
- [ ] M5 Staff room
- [ ] M6 Real projects
- [ ] M7 Packaging
- [ ] M8 Hardening
- [ ] M9 Licensing (only if we launch commercially; not yet confirmed)

## Audit changes (2026-12-15)
An outside review raised these points. All of them are accepted and folded into the sections below.

| Area | Change |
|---|---|
| Engine service | SSE read with `fetch` so the token goes in a header; Origin allowlist and preflight; streams closed on shutdown; engine exits when its stdin closes; process trees killed as a whole |
| Shell | read the login shell's PATH, for apps launched from the macOS Dock |
| Sessions | grace window and `index.lock` cleanup when an account cools down; API-key accounts; Windows long paths and worktree removal retried later |
| Review | a defined path for merge conflicts: rebase, then the agent fixes it, then needs-you |
| Chat | the CLIs' own read-only flags, since a worktree alone does not stop writes; the worktree fast-forwards after merges |
| Budgets | CodeMirror and xterm.js load lazily; low-power mode when WebKitGTK has slow or no WebGL |
| Order | packaging and WebKitGTK spikes moved into M0; provider terms checked before M1; a second repository tested from M2; native smoke checklist from M5 |
| Pricing | review and merge stays in Free |

**Second pass (our own review):**
- Removed the canvas-renderer fallback, because PixiJS v8 has no canvas renderer.
- Defined what Windows does in place of SIGTERM.
- Added the CSP `connect-src` rule the engine connection needs.
- Kept the existing browser page working under the Origin check.
- Made reading the login-shell PATH robust to profile scripts that print text.
- Merge-conflict rebases also push the branch when there is a remote.
- The claim check covers only declared files.
- No sign-in or account server is ever needed.
- `pyproject.toml` is edited by the owner, not by agents.
- M1 is split in two.

One correction to the audit: `ThreadingHTTPServer` here already uses daemon threads, so open streams would not stop the process from exiting. They would be cut off without a closing event, so closing them cleanly is still in the plan.

## Context
Handoff began as a local browser dashboard for a class project. The goal now is a **proper,
optimized production application that people install and use**. In it you can *see* your AI
agents work (cute bean agents in a cozy workshop, where the lights come on when the shop opens)
and you **never need to leave it** to finish a project:
- live agent output;
- review and merge;
- chat with any agent;
- connect and sign in to AIs.

Decisions so far:
- **A desktop app** that runs on the user's own machine with the user's own AI subscriptions or
  API keys. There are no servers to run and no account to sign up for. If we ever charge (M9), the
  licence is a key that is checked offline.
- **Linux, macOS and Windows at launch.**
- **Stack (CTO recommendation, accepted):**
  - Tauri 2 for the desktop shell;
  - TypeScript, Vite and Preact for the UI;
  - PixiJS for the workshop scene;
  - the existing Python factory, bundled as a background service.
- **Art style is still open.** Building doesn't wait on it: the agent art sits behind one
  interface, and the approved bean look carries us until you decide.

Already built: the web visual MVP (`tools/factory/app_ui/web/workshop/preview.*`). It is the
approved reference for layout, story beats, moods and lights, including the handoff-thread and
turn-around fixes.

## Architecture
```
┌──────────── Workshop.app (Tauri 2) ────────────┐
│ WebView: TypeScript + Preact + PixiJS          │
│   scene/   PixiJS workshop (agents, lights…)   │
│   panels/  Live · Chat · Review · Staff room · │
│            Tickets · Notebook (plain DOM)      │
│ Rust: starts and supervises the engine, pty    │
│       terminal, folder dialog, updater, tray   │
└───────────────┬────────────────────────────────┘
                │ 127.0.0.1, session token, JSON + Server-Sent Events
┌───────────────▼────────────────────────────────┐
│ factory-engine (Python, PyInstaller sidecar)   │
│ Dispatcher · gates · git · AI CLIs · queue     │
└────────────────────────────────────────────────┘
```

### Repository layout
- `desktop/`: the new app.
  - `src-tauri/`: Rust shell and `tauri.conf.json`.
  - `src/api/`: typed client, SSE stream, DTO types.
  - `src/state/`: Preact signals store.
  - `src/scene/`: PixiJS room, agent rig, choreography, lights, particles.
  - `src/panels/`: one folder per panel.
  - `src/art/`: SVG parts, imported as textures.
  - `tests/`: Vitest and Playwright.
- **`tools/factory/`** stays the engine. It gains a headless service mode and the new endpoints. The existing browser Handoff page stays as a developer and fallback view.
- **Conventions:**
  - TypeScript follows your `~/.claude/CLAUDE.md`: kebab-case files, Airbnb + typescript-eslint + prettier + perfectionist, 4-space indent and 100-column lines;
  - Python follows `AGENTS.md` and ruff.

### Engine as a service (Python)
- **`data-factory serve [--project PATH | --demo] [--port 0] [--allow-origin URL]`** (always headless):
  - prints one line, `WORKSHOP-ENGINE {"port": …, "token": …}`, on stdout for the shell, then serves; everything else goes to stderr;
  - binds only 127.0.0.1;
  - keeps the token and Host checks from `app_ui/server.py`;
  - **accepts the web view's origin:**
    - the web view runs at `tauri://localhost` (macOS and Linux) or `http://tauri.localhost` (Windows), so calls to `127.0.0.1` are cross-origin;
    - the server allows exactly those origins, answers the `OPTIONS` preflight, and rejects every other `Origin`;
    - requests with no `Origin`, such as same-origin GETs from the existing browser page, still need the token, so that page keeps working.
- **`GET /api/events`** is a Server-Sent Events stream. It needs only the standard library, so there are no new dependencies. It replaces the 1-second polling and carries:
  - `state` patches (lanes, board, phase);
  - `event` (parsed log lines);
  - `live` (agent output lines);
  - `chat` (reply chunks).

  Commands stay plain POSTs.
- **How the client reads it:**
  - `EventSource` cannot send the `X-DF-Token` header, and a token in the query string would show up in logs;
  - so the client uses `fetch()` with a `ReadableStream`, sends the header, and parses SSE in about 60 lines of TypeScript;
  - it reconnects with `Last-Event-ID`.
- **Shutdown:** `POST /api/shutdown` stops claiming, lets the current attempts finish or saves the unfinished work on its branch, sends a closing event to every open stream, and exits.
  - Each stream handler waits on its queue with a 1 s timeout, so no handler thread outlives the server.
- **No orphans:**
  - the engine exits when its stdin closes, which happens when the shell dies, even from SIGKILL;
  - every AI CLI starts in its own process group (POSIX `start_new_session`; a Job Object on Windows with kill-on-close);
  - timeouts and Stop kill the whole tree (`os.killpg`, or closing the job), not just the top process.

    Today `run_cmd` uses `subprocess.run(timeout=)`, which kills only the direct child, so grandchildren such as node workers survive.
- The engine logs to the OS log folder, rotating at 5 × 5 MB. It never logs prompts, keystrokes or tokens.

### Desktop shell (Rust, kept small)
- **PATH:** apps launched from Finder or the Dock (and some Linux launchers) do not read `.zshrc` or `.bashrc`, so they cannot find `claude`, `codex`, `gh`, `uv` or Homebrew tools.
  - At startup the shell reads the login shell's PATH and passes it to the engine and the pty:
    - it runs `$SHELL -ilc` and prints PATH between two marker strings, so text printed by profile scripts is ignored;
    - it has a 3 s timeout, and falls back to the inherited PATH plus the usual Homebrew and `~/.local/bin` folders;
    - it is skipped on Windows, where GUI apps get the user's PATH anyway.
- **Engine lifecycle:**
  - start the sidecar, read the handshake, hand port and token to the web view through Tauri IPC (never in the page's HTML);
  - restart the engine with backoff if it crashes and show a banner;
  - on quit, if agents are working, ask "Quit now (work is saved) or wait".
- **Sign-in terminal:** uses the `portable-pty` crate, which works on all three OSes (ConPTY on Windows). It may only run the sign-in commands listed in `catalog.yaml`, as argument lists with no shell. It never stores keystrokes.
- **Native extras:** a folder picker, notifications (for example "DEMO-7 needs you" or "3 tickets ready for review"), a tray icon with the shop open/closed state, and the Tauri updater.
- **Security:**
  - a strict CSP whose `connect-src` allows only `http://127.0.0.1:*` (the engine's port is chosen at start);
  - Tauri capabilities limited to these commands;
  - no remote URLs loaded, and links opened in the system browser.

## Features (unchanged from the approved plan, now built on the new stack)
1. **Workshop scene on live data:**
   - the board, desks with status screens, outbox cubbies, done shelf, nap corner, storybook, and lights that follow the shop;
   - per-lane animation queues with minimum beat lengths, which snap to the true state when they fall more than about 5 s behind;
   - the handoff thread with its tag;
   - **every control:** open/close the shop, clock in/out, new sticky note (draft with AI), put back on board, notebook.
   - **engine side:** `events.py` `parse_event`, numbered log lines, per-lane `phase`, `attempt` and `working_seconds`, and two new engine log lines ("coding" and "running gates").
2. **Live output:**
   - `run_cmd(..., on_line=)` streams through Popen with a watchdog timeout, and still returns `(code, output)`;
   - `Dispatcher.live` buffers each lane's lines;
   - `transcript.py` parses claude stream-json, codex JSONL, and plain text, so it shows messages, commands, files and gate results;
   - claude switches to `--output-format stream-json --verbose`, with a `claude-stream-json` usage parser;
   - the sim agent streams too;
   - the agent's latest message shows in a thought bubble in the scene.
3. **Review and merge:**
   - `review(key)` returns the diff, numstat, gate output (from `.factory/gates/<KEY>.txt`) and acceptance;
   - `approve`:
     - with a remote and `gh`: `gh pr merge --squash`;
     - local-only: `git merge --no-ff`, but only on a clean `main`;
   - **merge conflicts:** sessions working in parallel touch shared files nobody declared, such as lockfiles, `__init__.py` and migrations, so a branch can stop merging cleanly once another branch lands.
     1. Rebase automatically onto main and run the gates again. When there is a remote, push the branch with `--force-with-lease`.
     2. If the rebase conflicts, send the ticket back to its agent with the conflicting files and hunks in the prompt (the card says "fixing a merge conflict").
     3. After one failed attempt, mark it "needs you: resolve by hand", with the conflict shown in the diff view.
   - `send_back(notes)` returns the ticket to the queue with its branch, adds the new `Ticket.review_notes`, and `build_prompt` includes them;
   - needs-you cards: "Try again with [lane]".
   - The diff viewer uses CodeMirror 6 in read-only merge view, which handles large diffs, syntax colours and folding.
4. **Chat:**
   - `chat.py` sessions run in their own worktree of main. A worktree alone does not stop writes, so each CLI also runs in its read-only mode:
     - claude: `--permission-mode plan` and a short `--allowedTools` list of read tools;
     - codex: `--sandbox read-only`;
     - lanes without a read-only mode are not offered for chat;
   - after each merge to main, the chat worktree fast-forwards between turns, never in the middle of a reply;
   - native resume (claude `--resume`, codex `exec resume`), otherwise the last 10 turns are sent back in the prompt;
   - replies stream in;
   - "Turn into tickets" reuses `drafting.find_json`, `draft_to_form` and `new_tickets`.
5. **Staff room:**
   - `catalog.yaml` lists each tool's binary, install command, status and sign-in commands, and default lane;
   - `setup.status()` and `setup.test(tool)` check install and sign-in and run a tiny test prompt;
   - the Rust pty terminal handles sign-in;
   - a newly clocked-in agent walks in through the door.
6. **Real projects, not just this repo** (installable-app Phases 1 and 2, required for real users):
   - the project folder is chosen with the native picker;
   - `data-factory init` detects the stack (pyproject, package.json, project.godot) and writes `factory.yaml`, `AGENTS.md` and the `.gitignore` entries;
   - the gate runner ships with the app;
   - `{python}` means the project's own interpreter (`.venv`, `uv run`, or `python3`).
   - Several projects at once (Phase 1b) comes after launch.

## Several sessions of one agent (account, agent, session)
**Today:** one lane runs one session.
- `Dispatcher.run` starts a single worker thread for each lane, and that lane is in `busy_lanes` until its ticket finishes.
- Cooldowns are tracked per lane name, not per account.
- So the extra parallel sessions a plan allows go unused, and a chat with a busy agent would open a session that nothing counts.

| Concept | What it is | What lives there |
|---|---|---|
| **Account** | one subscription or login (for example your Claude plan) | usage limit, cooldown, `max_sessions` |
| **Agent** (lane) | a configured worker: CLI, model, which tickets it takes | routing stats, look |
| **Session** | one running instance of an agent | its ticket or chat, worktree, live output |

**Engine:**
- **`sessions: N` per lane**, default 1, so nothing changes for existing setups.
  - Each lane gets N workers (`claude#1`, `claude#2` and so on), each with its own ticket and worktree.
  - Worktree and branch names already contain the ticket key, so they never collide.
- **`account:` per lane**, defaulting to the lane name. Lanes that share one login point at the same account.
  - When any session hits the usage limit, every session on that account rests.
  - Work still in progress is saved for a handoff, as it is today.
  - **Stopping the other sessions gently:**
    - each gets a 20 s grace window to finish a git command already running:
      - POSIX: SIGTERM to the process group;
      - Windows: CTRL_BREAK to the console group, because Windows has no SIGTERM;
    - then the process tree is killed;
    - a stale `.git/index.lock` older than the kill is removed, but only when no git process is still running in that worktree;
    - only then is the unfinished work saved.
- **Account types:** an account is either a CLI subscription login or an API key that the CLI itself reads from its own config (the app never sees the key).
  - If a provider's terms limit automated or parallel use of a subscription, set that account's `max_sessions` to 1, or switch it to API billing, with no other changes.
- **Windows worktrees:**
  - create them with `core.longpaths=true` under a short root (`%LOCALAPPDATA%\wks\<hash>`);
  - when removal fails because an IDE or antivirus holds a file, retry with backoff, then queue it for cleanup at the next start.
- **`max_sessions` per account** counts tickets and chats together. When it is full, a chat waits and says "claude is busy on 3 things".
- **`busy_lanes` becomes a count of free sessions.** A lane can be routed to while it has one free.
  - Learned routing stays per lane, because its sessions are interchangeable.
- **Overlap:** the existing claim check stops two sessions from claiming tickets that declare the same files.
  - Files that neither ticket declares can still collide; those are caught by the merge-conflict path in Review and merge.
- **History:** each run record gets a `session` field.

**Scene:**
- Each lane has a desk pod with N seats. Each session is its own bean in the lane's colour, with a number badge.
  - Extra beans walk in when a second ticket is picked up and leave when they are idle.
- A chat session sits in a meeting corner, so it is visible that it uses a session.
- When an account hits its limit, all of its beans nap together, with one timer for the account.
- The Live panel has one tab per session.
- The Staff room has a "Sessions" stepper with this hint: "more sessions finish sooner but use up your plan's limit faster".

This is built at the start of M1, before the scene, so the layout is designed for pods from the start.

## Performance and quality budgets (checked in CI where possible)
- **Frame rate:** 60 fps with 8 agents and 200 tickets on integrated graphics.
  - **On Linux** the web view is WebKitGTK, where WebGL can fall back to software rendering on Wayland or NVIDIA.
    - Check this in M0.
    - If WebGL is slow, the scene switches to a low-power mode: half resolution, 30 fps, and no light blending.
    - If WebGL is missing (PixiJS v8 has no canvas renderer), the app shows the plain DOM workshop view: the board, lanes and feed with no animation. Every panel still works.
  - Sprites are batched and the lights rendered to a texture.
  - The scene stops drawing when the window is hidden or minimised, and drops to 30 fps when nothing is moving.
- **Startup:** the window appears in under 1.5 s, and the live state in under 4 s. The engine starts while the window is drawn.
- **Idle cost:** under 2 % CPU when idle. Total memory under 350 MB, engine included.
- **Download sizes:** under 450 KB gzipped for the code that loads at start: Pixi (about 200 KB) plus the app.
  - CodeMirror 6 with its merge view and grammars (100 KB or more) and xterm.js for the sign-in terminal (about 90 KB) load only when their panel first opens.
  - Size and startup are checked in CI.
- **Installer size:** About 40 MB per platform installer (the Tauri shell about 12 MB, the Python engine about 25 MB with pandas, Streamlit and groq left out).
- **Responsiveness:** each UI action answers in under 100 ms, and anything slower shows a spinner. Transcripts, diffs and lists are virtualised past 500 rows.
- **Accessibility:**
  - every panel is real DOM with keyboard navigation;
  - the canvas has an accessible mirror, a hidden live-region list of agents with their state ("codex, running gates on DEMO-5, attempt 2 of 2");
  - reduced motion is respected;
  - text contrast meets WCAG AA.
- **Light and dark** ("night shift") themes follow the OS.

## Milestones (each ends with a demo to you; nothing is merged without passing the gates)
- **M0 Foundations:**
  - `desktop/` scaffold (Tauri 2, Vite, Preact, TS, PixiJS) with lint, format and Vitest set up;
  - the engine's headless `serve` mode with the handshake, plus SSE;
  - CI on GitHub Actions: Python tests, TS lint and tests, `tauri build` on all three OSes.
  - **Packaging spike** (moved forward from M7, so blockers show up early):
    - build the engine with PyInstaller both `--onefile` (as `externalBin`) and `--onedir` (as Tauri resources) on all three OSes;
    - measure cold start for each;
    - scan both with Windows Defender;
    - launch the built app from Finder or the Dock to test the PATH fix;
    - expected outcome: `--onedir`, because `--onefile` unpacks to temp on every launch, which costs 1–3 s and trips antivirus more often.
  - **PixiJS on WebKitGTK:** a stress scene on X11 and on Wayland, to choose when the low-power mode turns on.
- **Provider terms, before M1:** read Anthropic's, OpenAI's and Google's terms for driving their CLIs from another app and for running sessions in parallel.
  - The result sets the default `max_sessions` and whether "more sessions" can be sold (see M9).
- **M1a Sessions:** the multi-session engine (account, agent and session; see above), with its tests, shown in the current browser page first.
- **M1b Scene:** port the preview into PixiJS on live SSE data, with desk pods, the controls, the low-power and DOM fallbacks, and the accessible mirror.
- **M2 Live output.**
  - Run a second outside repository (a small Node project) through the factory, so path, remote and `{python}` assumptions do not set around this repository.
- **M3 Review and merge**, including the merge-conflict path, tested on the second repository.
- **M4 Chat.**
- **M5 Staff room**, with the Rust pty terminal and the catalog.
  - From here on, each milestone runs a manual **native smoke checklist** on all three OSes: IPC handshake, pty sign-in, folder picker, tray, notifications, quit while working, and app launched from the Dock or Start menu. Playwright in Chromium cannot reach these.
- **M6 Real projects:** folder picker, `init`, the bundled gate runner, the project's own interpreter.
- **M7 Packaging:**
  - the PyInstaller engine in the layout chosen by the M0 spike, for each OS;
  - AppImage and .deb, .dmg, and .msi;
  - a release on each `v*` tag;
  - the updater, with its signing key kept in CI secrets.
- **M8 Hardening:**
  - check the performance budgets with traces;
  - crash and restart tests, plus quit while an agent is working;
  - clean-VM installs on Ubuntu, Windows 11 and macOS;
  - one real outside project run end to end without leaving the app;
  - an accessibility pass.

## M9 Licensing (proposed, only if we launch commercially)
- **Tiers:**
  - **Free:** the whole loop for one project: the workshop, live output, chat, review and merge, and one session for each agent. This keeps the promise that you never have to leave the app.
  - **Pro:** about $12 a month or $99 a year. Several projects, several sessions per agent (only where the provider's terms allow it), advanced routing, and themes.
  - **Team:** about $25 a seat, later.
- **Payments:**
  - Paddle or Lemon Squeezy acts as the merchant of record and handles tax and VAT.
  - The licence is a signed key that the app checks offline (Ed25519 in the Rust shell), with no account server.
- **Before charging, check:**
  1. the university's rules on owning work made for a course;
  2. each AI provider's terms on automating their CLIs (already checked before M1; check again before charging);
  3. code signing;
  4. a free beta, to confirm people will pay.

## Tests
- **Python:** the existing suite stays green, plus the tests from the approved plan:
  - events, the streaming `run_cmd`, and the transcript parsers on recorded fixtures;
  - review approve, refuse and send-back in a temp repo;
  - chat sessions, setup status with fake CLIs, and the catalog allowlist;
  - auth, Host and Origin checks on every route, including the preflight;
  - the SSE stream closes when the server shuts down, and the engine exits when stdin closes;
  - a timeout kills the whole process tree, tested with a fake CLI that starts a grandchild;
  - account-wide cooldown: the grace window, removing a stale `index.lock`, and saving the unfinished work;
  - approve with a conflict: rebase, send back, then needs-you;
  - chat runs with the read-only flags, checked on the argument list built for each CLI;
  - the handshake, SSE reconnect with `Last-Event-ID`, `init` stack detection, and interpreter choice.
- **TypeScript (Vitest):** the store reducers, the SSE client's reconnect, the choreography queue (beat order, minimum durations, snapping), the transcript renderers, and the diff paging.
- **End to end (Playwright):**
  - runs the built web UI against `data-factory serve` on a demo copy in CI, with simulated lanes;
  - walks through open shop, a ticket that needs a retry, a usage-limit handoff, review and approve, chat into tickets, and the staff room showing the sim tools as ready;
  - takes screenshots for visual regression.
- **Rust:** unit tests for the engine supervisor (restart with backoff), the terminal allowlist, and reading the login-shell PATH.
- **Native smoke checklist** from M5 on (see Milestones). Playwright covers the web build only.

## Decisions still open (none block M0–M5; the provider terms check before M1 is a check, not a decision)
1. **Art style:** vector beans (current), pixel art, or isometric.
2. **Code signing:** ship unsigned betas first, which means first-open warnings on macOS and Windows. Signing costs about $99 a year (Apple) plus a Windows certificate. Recommended: unsigned beta, then sign before a public launch.
3. **Name of the product:** "Workshop" or "Handoff".
4. **New build tools** (dev only; users install nothing): Node and pnpm, Rust (both already on your machine), and `pyinstaller` in the dev dependency group of `pyproject.toml`. You add that line yourself, because agent lanes may not edit `pyproject.toml`. The engine adds no runtime packages.
5. **Licensing:** whether to launch commercially (M9). The split between Free and Pro is now set: Free keeps the whole single-project loop.

## M0 notes (Tue 2026-12-15)
- **Built:**
  - engine `serve` mode with the stream, the origin checks, shutdown and stdin watch (`tools/factory/app_ui/stream.py`, `server.py`);
  - `desktop/` with Tauri 2, Preact, PixiJS v8, Airbnb ESLint, Vitest;
  - the Rust supervisor and login-shell PATH;
  - `.github/workflows/desktop.yml`.
- **Checked on Linux (Wayland):**
  - `pnpm tauri dev` opens, connects live and draws the room with WebGL;
  - quitting the app stops the engine;
  - tests: 149 Python, 15 Vitest and 8 Rust tests pass.
- **Packaging spike, Linux:** handshake in 0.07 s with `--onedir` (38 MB) and 0.16 s with `--onefile` (13 MB). macOS, Windows and the Defender scan run in CI.
- **Found:**
  - Current Tauri needs Rust 1.92 or newer. Locally, run it with `mise exec rust@latest -- …`.
  - The demo, bench and end-to-end copies of the repository took `desktop/node_modules` and `target/` with them, several GB each. All three now skip `BUILD_OUTPUT`.
  - A bundled engine cannot run `--demo`, because the demo copies this repository. M6/M7 need a demo template shipped with the app.
- **First JavaScript bundle:** about 128 KB gzipped (app 111 KB plus the WebGL renderer 16 KB), within the 450 KB budget.

## M1a notes (Tue 2026-12-15)
- **Settings:**
  - `sessions: N` per lane (1 to 8, default 1);
  - `account:` per lane (default: the lane's name);
  - `accounts: {name: {max_sessions: K}}`.
- **Running sessions:**
  - One thread per session; the log names a session `lane#2` only when its lane has more than one.
  - A session reserves a ticket in-process before claiming it, so two sessions of one lane never take the same ticket, even on Jira, whose claim is not atomic.
- **Usage limits:**
  - A limit rests the whole account.
  - Other sessions on that account stop at their next attempt: they save their unfinished work and put the ticket back.
- **Routing:** counts free sessions, not free lanes.
- **History:** runs record `session`.
- **What the app sees:**
  - the lanes view gives `account` and one row per session;
  - the desktop draws a desk pod per lane, one numbered bean per session, and lists the sessions.
- **Try it:** `data-factory serve --demo --sessions 2`.
- **Not yet:**
  - Stopping a running CLI the moment its account rests needs the process-group runner (M2). Until then, the other sessions stop at their next attempt instead of within 20 s.
  - Removing a stale `index.lock`: M2.
  - Chat sessions counting against `max_sessions`: M4.
  - The Sessions stepper in the Staff room: M5.

## M1b notes (Tue 2026-12-15)
- **Engine:**
  - `app_ui/events.py` `parse_event` reads every log line into `{kind, who, lane, slot, ticket, attempt, …}`. Unknown lines become `note`.
  - The SSE `event` carries `{line, parsed}`.
  - Two new log lines: `KEY attempt N: coding` and `KEY attempt N: running gates`.
  - Each session row in the state has `phase`, `attempt` and `working_seconds`, and the state has `max_attempts`.
- **Scene** (`desktop/src/scene/`):
  - `layout.ts`: seats and walkway, pure.
  - `bean.ts`: the approved rig, read from SVG with its moods and poses.
  - `desk.ts`: the status screen.
  - `room.ts`: board, window, done shelf, door sign, cubbies with the bell, nap corner, lights.
  - `effects.ts`: bubbles, particles, handoff thread.
  - `agent.ts`: plays beats as walks, waits and actions.
  - `choreography.ts`: event → beat, minimum beat lengths, settling into the state, snapping when more than 5 s behind.
- **Controls:**
  - open/close;
  - clock in/out per agent (only while the shop is closed, as the engine requires);
  - new sticky note, with "Draft it" by an agent;
  - put back on the board (needs-you list);
  - notebook (`/api/history`).
- **Accessible mirror:** the side list describes every session ("codex 2, running gates on DEMO-5, attempt 2 of 2") in a polite live region.
- **Demo pace:** `data-factory serve --demo --pace 6` makes each simulated attempt take 6 s, so the story can be watched.
- **Not yet:**
  - **Per-gate chips on the screen:** the engine logs only pass/fail.
  - **Thought bubbles from live output:** M2.
  - **A clocked-in agent walking in through the door:** it appears at the doorway now; M5 makes it a story beat.
  - **Clicking notes in the scene:** controls are DOM-only for now.

## Verification
- Each milestone has a demo on Linux:
  - `pnpm tauri dev` against `data-factory demo`;
  - the Chrome tools on the web build for scripted checks and GIFs.
- From M7 on, a CI build per OS, installed on clean VMs and run through the Playwright script by hand.
- Run `python tools/gate.py all`, `pnpm lint`, `pnpm test` and `pnpm e2e` before each commit. Work happens on a branch such as `feat/<ticket>-desktop-workshop`, and is committed only when you ask.
