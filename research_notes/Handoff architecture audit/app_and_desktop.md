# Handoff: application, desktop shell and packaging layer audit (checkout of 2026-12-18)

Scope: tools/factory/app_ui/** (server, controller, drafting, stream, events, web/), tools/factory/setup.py,
tools/factory/__main__.py, desktop/** (Tauri 2 shell + Preact/PixiJS), .github/workflows/desktop.yml, the
related tests, docs/plans/end-to-end-product.md. Branch `test/A1-regression-suite` (working tree has
uncommitted edits to engine/config/model/gate and untracked `tools/factory/app_ui/web/workshop/`).
Sources are repository paths with line numbers. "Confirmed" means read in code or reproduced; "Suspected"
means inferred and not reproduced. Nothing was edited; no real AI CLI was run.

Verification runs (2026-12-18): `pnpm test` in desktop/ gave 45 tests in 8 files, all passing; `pnpm lint`
(eslint + prettier --check) was clean; `python -m unittest tools.tests.test_engine_service tools.tests.test_app
tools.tests.test_setup` ran 43 tests, all passing (12.4 s). A scratch probe (/tmp/claude-1000/s/898411794354/scratchpad/probe.py)
started `make_server` with the desktop origins and confirmed that `GET /` returns the live API token.

Severity scale: Critical (blocks the alpha or a real exploit), High, Medium, Low.

---

## 1. Local HTTP server security (token, Host/Origin, CSRF, DNS rebinding, CSP, SSE, attackers)

### Takeaway
The browser-facing defences are sound: a per-run random token in a custom header, an exact Host
allowlist, an Origin allowlist, a CSP that bans inline script, and an allowlist of commands. They stop
other websites, CSRF and DNS rebinding. The gap is that the token is not secret from **local** clients.
`GET /` hands it to any process or other OS user that can reach 127.0.0.1, and this includes desktop
mode, where the page is never used. Once a client has the token, the API can start paid AI runs,
`npm install -g` packages, write files and push to GitHub.

### Cited Findings
**Strengths (confirmed)**
- The server binds 127.0.0.1 only. The token is `secrets.token_urlsafe(24)` per process and is compared in constant time — [server.py:75, 87-88, 265](tools/factory/app_ui/server.py)
- The Host header must be `127.0.0.1` or `localhost` (port ignored) on every GET, POST and OPTIONS. This blocks DNS rebinding — [server.py:35, 84-85, 194, 221, 144](tools/factory/app_ui/server.py)
- Every `/api/*` call needs the `X-DF-Token` header. A custom header cannot be sent cross-site without a CORS preflight, and the preflight is answered only for the exact Tauri origins. This is the CSRF defence — [server.py:142-154, 201, 221](tools/factory/app_ui/server.py)
- The Origin must be absent, the server's own `http://127.0.0.1:PORT` / `http://localhost:PORT`, or an allowed origin. `null` and other origins are refused even when the token is present (tested) — [server.py:99-102](tools/factory/app_ui/server.py); [test_engine_service.py:155-176](tools/tests/test_engine_service.py)
- The SSE stream `/api/events` sits behind the same token and Origin check. The desktop reads it with `fetch` rather than `EventSource`, so the token never goes into a URL or a log — [server.py:201-206](tools/factory/app_ui/server.py); [event-stream.ts:22-26, 82-85](desktop/src/api/event-stream.ts)
- Static file serving resolves the path and requires it to stay under `web/`. The token is substituted only into `index.html` — [server.py:127-140](tools/factory/app_ui/server.py)
- Engine CSP: `default-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self'` (no inline script) — [server.py:48-50](tools/factory/app_ui/server.py). Tauri CSP: `script-src 'self'`, `connect-src ... http://127.0.0.1:*` — [tauri.conf.json `app.security.csp`](desktop/src-tauri/tauri.conf.json)
- No endpoint takes a command or a filesystem path. Setup actions take a lane **name**, and only `CATALOG` commands run (`npm install -g <fixed package>`, `<cli> auth login`) — [setup.py:4-6, 89-126, 398-435](tools/factory/setup.py); [server.py:232-257](tools/factory/app_ui/server.py)
- The pasted sign-in code is checked for control characters before it goes to the CLI's stdin — [setup.py:437-447](tools/factory/setup.py)
- Draft paths are checked to be repo-relative (no absolute paths, no `..`) — [drafting.py:143-152](tools/factory/app_ui/drafting.py)
- The front end escapes HTML through `esc()` (47 uses) — [app.js:95-98](tools/factory/app_ui/web/app.js)
- The Tauri capability is `core:default` only, with no fs, shell or http plugins — [capabilities/default.json](desktop/src-tauri/capabilities/default.json)

**Gaps**
- **High (confirmed): any local process or other OS user can read the token from `GET /`.** `_static` puts the live token into `index.html` for any request with an allowed Host header, and requests from other local users always carry one. The scratch probe reproduced this against a desktop-mode server (`make_server(..., DESKTOP_ORIGINS)`): the scraped token equalled `server.token` — [server.py:127-134, 193-199](tools/factory/app_ui/server.py). In desktop mode the HTML page is not needed at all, because the shell gets the token from the stdout handshake — [server.py:311-315](tools/factory/app_ui/server.py); [engine.rs:3-6](desktop/src-tauri/src/engine.rs). Impact: on a shared or multi-user machine, or with any local malware, a client can call `/api/setup/install` (runs `npm install -g`), `/api/setup/test` and `/api/start` (spend the user's AI quota), `/api/tickets/approve` (push and open a PR), `/api/setup/shortcut` (writes `~/.local/share/applications/handoff.desktop`) and `/api/shutdown`. **Fix:** in `serve_headless`, do not serve static files at all, or serve them without the token. In browser mode, bind the token to a cookie set with `HttpOnly; SameSite=Strict` on the first load from a one-time launch URL (`/?t=<one-time>`), or accept the risk and document it as same-user-only.
- **Medium (confirmed): the browser-mode port is fixed and a "Handoff already running" check can open the wrong project.** `APP_PORT = 8591` — [__main__.py:33, 186](tools/factory/__main__.py). On `OSError`, `serve()` only checks the `Server: Handoff` header and opens that URL, whatever project the running server has open — [server.py:337-348](tools/factory/app_ui/server.py). With several projects ("open any folder"), the second project silently opens the first one. Any local process can also squat on 8591 and send `Server: Handoff…`, so a user would type into an impostor page. **Fix:** use a random port and a per-user lock file holding `{port, project, pid}`, or one server that switches projects.
- **Low (confirmed): no limit on request size.** `_body` reads `Content-Length` bytes with no cap — [server.py:120-125](tools/factory/app_ui/server.py). Only an authenticated client can hit this. **Fix:** cap the body at about 1 MB.
- **Low (confirmed): every exception is returned to the client as `str(exc)` with status 400**, including internal errors that may carry paths and git output — [server.py:215-218, 262-263](tools/factory/app_ui/server.py). **Fix:** return 400 for `ValueError`/`RuntimeError` (user-facing errors) and 500 with a generic message for anything else, and log the details.
- **Low (confirmed): a few `innerHTML` templates insert values without `esc()`.** Examples: `lane.problem_detail` and `lane.name` in a title string at [app.js:366-367](tools/factory/app_ui/web/app.js), `difficulty` at app.js:359, and `row.kind/row.difficulty` from runs.jsonl at app.js:704-718. The untracked `web/workshop/preview.js` uses `innerHTML` widely (lines 57, 79, 117, 336, 346). The CSP bans inline script, which limits these to HTML injection, not script execution. **Fix:** route every inserted value through `esc()`, or use DOM APIs or the Preact UI.
- **Low (confirmed): the Tauri CSP allows `connect-src http://127.0.0.1:*`**, so the window may connect to any local port. This is needed because the engine port is random. It is not a problem now, but it matters once a "Try it" preview is embedded — [tauri.conf.json](desktop/src-tauri/tauri.conf.json). The plan already requires that the token never reaches the preview — [end-to-end-product.md:359-360](docs/plans/end-to-end-product.md).
- **Info (confirmed): Origin may be absent on POST.** The token still has to be present, so this is safe. It means the server relies only on the token against non-browser clients — [server.py:99-102](tools/factory/app_ui/server.py).

### Inferences
- Against a remote web attacker the design is stronger than most local dev servers: Host check, preflight-gated custom header, no wildcard CORS, no token in URLs. The remaining risk is local, and it is easy to close in desktop mode by not serving `index.html`.
- The tests cover the token, Host and Origin checks (test_app.py:156-172; test_engine_service.py:155-176). No test asserts that desktop mode keeps the token out of `/`.

### Gaps
- Not checked: how WebView2 on Windows treats `http://tauri.localhost` against `http://127.0.0.1:*` fetches (Private Network Access). Testing it needs a Windows machine.
- Not reproduced: an actual cross-user attack on Windows. On Windows, other user sessions can reach 127.0.0.1, but this is inferred, not tested.

---

## 2. Controller/engine split: threading, shared state, error surfacing, how "Ready" is derived

### Takeaway
The controller is a thin, HTTP-free facade over the real `Dispatcher` and is well unit-tested. Its
concurrency relies on the GIL plus one `_lock` that covers only start, stop and approve. State is
rebuilt from disk (the tickets YAML) and from the dispatcher's dicts on every read: every 250 ms by the
SSE watcher and every 1 s by each browser tab. That works for one user, but it is the main place where
races and Windows file-lock contention would show. "Ready" is now evidence-based: the lane passed a
real one-task test with its current command and has no current problem.

### Cited Findings
- **Threads (confirmed):** `ThreadingHTTPServer` with daemon request threads [server.py:53-56](tools/factory/app_ui/server.py); one `factory` thread running `Dispatcher.run()` [controller.py:122-131](tools/factory/app_ui/controller.py); the SSE watcher thread polling `controller.state()` every 0.25 s [stream.py:23, 115-120](tools/factory/app_ui/stream.py); a `check-tools` background thread [controller.py:183-200](tools/factory/app_ui/controller.py); one thread per draft [controller.py:504-506](tools/factory/app_ui/controller.py); one thread per setup job, plus follower threads [setup.py:459-469, 490-505](tools/factory/setup.py).
- **Locking (confirmed):** `Controller._lock` guards `start()` and the `sending` set in `approve()` only — [controller.py:101, 473-476](tools/factory/app_ui/controller.py). The following are mutated across threads without a lock: `log_lines`/`log_count` (`log_count += 1` is not atomic) [controller.py:87-89](tools/factory/app_ui/controller.py), `tools`/`_is_checking_tools` [controller.py:183-200](tools/factory/app_ui/controller.py), `drafts`/`drafting_lanes` [controller.py:500-568](tools/factory/app_ui/controller.py), and `Job` fields [setup.py:286-305](tools/factory/setup.py). The dispatcher's dicts are copied with `dict(...)` while lanes write to them [controller.py:248-250](tools/factory/app_ui/controller.py).
- **SSE hub (confirmed, strength):** per-subscriber bounded queues (1000). A slow reader overflows and reconnects with `Last-Event-ID` replay of the last 400 events. `close()` sends `bye` — [stream.py:23-26, 47-63, 123-161](tools/factory/app_ui/stream.py). The hub drops a log poll when a line arrives mid-read, to avoid tearing [stream.py:98-113](tools/factory/app_ui/stream.py).
- **Read cost (confirmed):** every `state()` call runs `lanes_view()` and `board()`. Each reads the ticket queue from disk (`queue.tickets()`), calls `missing_program()` (`shutil.which`) per lane, and may trigger a background tool check — [controller.py:242-292, 326-358, 417-429](tools/factory/app_ui/controller.py). The web UI also polls `/api/state` every second instead of using SSE — [app.js:2, 966, 1121](tools/factory/app_ui/web/app.js). The YAML queue uses an `O_EXCL` lock file with a 10 s stale timeout and a Windows `PermissionError` branch — [queues.py:30-63](tools/factory/queues.py).
- **Approve uses a second `Dispatcher`** while the main one may be running — [controller.py:479](tools/factory/app_ui/controller.py). Both write the queue through the lock.
- **Error surfacing (confirmed):** a dispatcher crash becomes the log line `factory stopped: <exc>` [controller.py:126-131](tools/factory/app_ui/controller.py). API errors return `{"error": str(exc)}` [server.py:262-263](tools/factory/app_ui/server.py). A watcher exception is published as an `error` SSE event [stream.py:115-120](tools/factory/app_ui/stream.py). Draft and setup failures are put into plain sentences by `explain_failure` [setup.py:338-348](tools/factory/setup.py). There is no persistent app log file: the engine's stderr goes to the shell's `eprintln!` [engine.rs:163-181](desktop/src-tauri/src/engine.rs), and the shell's failure text says "see the log in the terminal" [engine.rs:95](desktop/src-tauri/src/engine.rs).
- **"Ready" derivation (confirmed, strength):** `tool_view` sets `problem` from `missing_program` (quick), then from `claude auth status` / `codex login status` / `agy models`, then from the Ollama model check. `is_tested` is true only if the last test in `.factory/setup.json` passed **with the same command** and nothing is currently wrong — [setup.py:176-178, 214-249](tools/factory/setup.py). `lane_problem` puts the live dispatcher's `unavailable` first — [controller.py:212-223](tools/factory/app_ui/controller.py). An AI with a problem cannot be switched on [controller.py:154-157](tools/factory/app_ui/controller.py) and is not offered for drafting [controller.py:497-498](tools/factory/app_ui/controller.py). `start()` re-checks known problems before it starts [controller.py:109-111, 206-210](tools/factory/app_ui/controller.py). The setup test is a real paid task ("create hello.py with add(a, b)"), and its output is checked with `ast.parse` and never executed — [setup.py:45-48, 323-335, 355-372](tools/factory/setup.py).
- **Shutdown (confirmed, strength):** `request_shutdown` calls `controller.close()`, which runs `stop_now()` (halt and save work), cancels setup jobs, joins for up to 15 s and runs `stop_commands()`. The hub then closes and the server shuts down. The engine also exits when stdin closes (the parent died) — [server.py:61-69, 291-301](tools/factory/app_ui/server.py); [controller.py:233-239](tools/factory/app_ui/controller.py).

**Gaps**
- **Medium (suspected): data races and torn reads.** Examples: `log_count` drift, and `RuntimeError: dictionary changed size during iteration` when `self.tools.update` in the check thread runs while `lanes_view` reads. The GIL makes most of these rare. **Fix:** one `RLock` on the controller for every shared mutation, or an immutable snapshot that the dispatcher publishes and readers consume.
- **Medium (suspected): polling the queue from disk at about 5 reads per second** (SSE at 4 Hz plus 1 Hz per tab) competes for the YAML lock file with the dispatcher. On Windows, antivirus and file-lock behaviour make `O_EXCL` lock files slow and flaky; the `PermissionError` branch at queues.py:47 shows this has already been hit. **Fix:** keep an in-memory ticket cache, invalidated by the controller's own writes and the file's mtime; make the web UI use SSE.
- **Medium (confirmed): no app log file or crash report.** In a packaged Windows build, stderr is likely invisible to testers, which defeats "Send feedback". **Fix:** a rotating log in the per-user app data folder, and a "Copy diagnostics" button.
- **Low (confirmed): `drafts` grows without bound and draft IDs are timestamps** — [controller.py:499-512](tools/factory/app_ui/controller.py). **Fix:** expire drafts and use `secrets.token_hex`.
- **Low (confirmed): `Job.output += chunk` is unbounded and quadratic** — [setup.py:494](tools/factory/setup.py). **Fix:** keep a bounded tail with a deque.

### Inferences
- The split (Controller has no HTTP, server has no logic) is the right shape and makes the controller testable. Before multi-project support, the controller should become an explicit state machine with one lock and a snapshot, instead of rebuilding views from disk on every read.

### Gaps
- Races were not stress-tested. The 43 Python tests are all single-scenario.

---

## 3. Drafting: is AI output treated as data? Prompt injection?

### Takeaway
On the output side, yes: the draft is parsed with `json`, and every field is type-coerced, clamped,
enum-checked and path-checked before a person sees it in the form. Nothing in it is run. On the input
side, the drafting AI is a full agentic CLI running unsandboxed in a worktree with Python execution
allowed. Repository content (AGENTS.md, code, README) can therefore steer it to run commands as the
user. The parse/validate step does not address that risk. The templates are also hard-wired to this
pandas repository, which does not fit the Next.js alpha.

### Cited Findings
- **Output as data (confirmed, strength):** `find_json` uses fenced-block `json.loads`, then `raw_decode`, and needs a dict with `summary` [drafting.py:112-130](tools/factory/app_ui/drafting.py). `draft_to_form` truncates the summary to 120 characters, enum-checks difficulty, caps lists at 20 items, applies `clean_paths`, and the template's kind always wins [drafting.py:155-167](tools/factory/app_ui/drafting.py). `new_tickets` validates again on create [drafting.py:180-218](tools/factory/app_ui/drafting.py). The module states the rule [drafting.py:8-9](tools/factory/app_ui/drafting.py). The draft is shown in an editable form before creation [controller.py:549-554](tools/factory/app_ui/controller.py).
- **Execution environment (confirmed):** the draft runs the lane's normal command in a detached throwaway worktree, `../worktrees/draft-<id>`, under `no_push_environment` [controller.py:514-568](tools/factory/app_ui/controller.py). The Claude lane command is `--permission-mode acceptEdits` [factory.yaml:81](factory.yaml), and a lane variant allows `command(python)`, `command(uv)` and similar [factory.yaml:112](factory.yaml). The instruction "Do not change any file except .factory/ticket.json" is prompt text only [drafting.py:26-28](tools/factory/app_ui/drafting.py). The draft runs in Docker only if the lane sets `isolation: docker` [controller.py:541-542](tools/factory/app_ui/controller.py).
- **Injection surface (confirmed):** the user's idea is quoted with `> ` [drafting.py:79-81](tools/factory/app_ui/drafting.py). The AI is told to "Read AGENTS.md and the code" [drafting.py:84-85](tools/factory/app_ui/drafting.py), so any instruction planted in a cloned repository reaches an agent that may run Python. The plan names this risk: "agents run as the user and can read the user's files" — [end-to-end-product.md:354-355](docs/plans/end-to-end-product.md).
- **Stack mismatch (confirmed):** the Feature template says "small pure function that takes a pandas.DataFrame", and the prompt example uses `profiling.py` / `count_missing` — [drafting.py:30-56, 68-74](tools/factory/app_ui/drafting.py). The plan lists the same problem — [end-to-end-product.md:349-350](docs/plans/end-to-end-product.md).
- **Validation edge cases (confirmed):** `is_safe_path` does not block protected paths such as `.github/`, `tools/`, `.factory/` or `.env`. It also does not block `~`, NUL or newlines in a path — [drafting.py:143-146](tools/factory/app_ui/drafting.py). Protected-file enforcement is left to the gate. `summary` keeps internal newlines (only `.strip()`) [drafting.py:161, 183](tools/factory/app_ui/drafting.py), and the summary is written into log lines that `events.LINE` parses with `re.DOTALL` [events.py:14](tools/factory/app_ui/events.py). `next_key` is computed outside the queue lock, so two concurrent creates can collide [controller.py:437-438](tools/factory/app_ui/controller.py).

**Gaps / fixes**
- **High:** run drafting read-only. Use the CLI's plan/read-only mode (for Claude, `--permission-mode plan` with no Bash/Python allow list; for Codex, a `read-only` sandbox) instead of the lane's build command. Drafting needs no execution. Add a consent screen on first run, as the plan already proposes.
- **Medium:** make templates come from the stack profile (Next.js / TypeScript wording and examples).
- **Low:** have `clean_paths` reject protected-path globs from the stack profile and control characters, and collapse newlines in `summary`.

### Inferences
- "Model output is data" is implemented well for the ticket JSON. The bigger trust boundary is the agent's tool permissions, which belong to the lane config, not the parser.

### Gaps
- Not tested what Claude Code actually does with `acceptEdits` plus the allow list when an injected instruction asks for `python -c ...`. No real CLI was run.

---

## 4. Setup wizard: CLI detection, sign-in, lanes.local.yaml scope, secrets

### Takeaway
The wizard is a safe allowlisted catalog with no password handling, and its readiness signal is real
(see section 2). Three things block the alpha. Settings are per project, so `lanes.local.yaml` and
`.factory/setup.json` are created inside each user repository, which may not gitignore them. Desktop
mode never runs first-run setup. Installation needs Node/npm and possibly admin rights. The Claude
"paste the code" path also conflicts with the plan's own reading of Anthropic's terms.

### Cited Findings
- **Detection (confirmed):** `missing_program` uses `shutil.which` on the lane's binary, or on `docker`/`ollama` [setup.py:181-198](tools/factory/setup.py). Sign-in is checked with `claude auth status`, `codex login status` and `agy models`, with `SIGNED_OUT_PATTERN` [setup.py:89-126, 166-173](tools/factory/setup.py). The signed-in check runs only if the lane actually runs that tool [setup.py:222-224](tools/factory/setup.py).
- **Install (confirmed):** only `npm install -g <catalog package>`. It needs `npm`, otherwise "Install Node.js first". EACCES is mapped to "This account may not install programs" — [setup.py:398-419](tools/factory/setup.py). After an install the CLI may not be on PATH until restart [setup.py:411-416](tools/factory/setup.py). The desktop shell resolves the login-shell PATH for the engine [lib.rs `login_path::resolved_path`](desktop/src-tauri/src/lib.rs).
- **Sign-in (confirmed):** spawns `claude auth login` and similar, scrapes the first `https://` URL from output, and lets the user paste a one-time code to the CLI's stdin. `can_paste_code=True` is set for claude and antigravity — [setup.py:89-114, 307-310, 421-447](tools/factory/setup.py). The plan says: "Sign-in happens in Claude Code's own window. Today the Set up page passes a sign-in code to the CLI; remove that for Claude" — [end-to-end-product.md:410-416](docs/plans/end-to-end-product.md). **The code has not been changed yet (confirmed).**
- **Settings scope (confirmed):** `ensure_local_settings(root)` writes `root/lanes.local.yaml` [setup.py:135-143](tools/factory/setup.py). Test results go to `root/.factory/setup.json` [setup.py:42, 154-163](tools/factory/setup.py). `save_lane_enabled` and `save_setting` write to the same per-project file [config.py:63-68, 100-102](tools/factory/config.py). No code adds these files to `.gitignore` or `.git/info/exclude` (grep found only a docstring mention in config.py:1). The plan lists "Settings per user, not per project" and "Where Handoff keeps its files: in the user's app data folder" as gaps — [end-to-end-product.md:351-352, 408](docs/plans/end-to-end-product.md).
- **Desktop skips first-run setup (confirmed):** `cmd_app` calls `controller.prepare_settings()`, but `cmd_serve` (the desktop engine) does not — [__main__.py:120-126 vs 142-168](tools/factory/__main__.py).
- **Secrets (confirmed, strength):** Handoff stores no credentials; each CLI keeps its own. The worker name comes from `git config user.name` [setup.py:130-132](tools/factory/setup.py). OmniRoute/Jira keys are not handled yet, and the plan proposes Windows Credential Manager [end-to-end-product.md:296](docs/plans/end-to-end-product.md).
- **Publishing default (confirmed):** new users get `remote: local-only` (a remote that does not exist) [setup.py:43, 509-515](tools/factory/setup.py); [controller.py:162-167](tools/factory/app_ui/controller.py).
- **Shortcut (confirmed):** Linux and `uv` only [setup.py:519-556](tools/factory/setup.py).

**Gaps / fixes**
- **Critical for "open any folder":** move `lanes.local.yaml`, the AI test results and the publishing choice to a per-user config, using `platformdirs`-style app-data locations. Keep only project facts (the stack profile) in the repository. Until then, write `.git/info/exclude` entries for `lanes.local.yaml` and `.factory/`, so agents and users do not commit them. The plan's bug 8 (`git add -A` picking up `.factory/task.md`) shows this class of problem is real.
- **High:** run first-run setup in `cmd_serve`, or move it into the controller constructor.
- **High (Windows alpha):** do not require Node to install Claude. Detect and offer Anthropic's own installer, or link to it, which the plan prefers for licensing [end-to-end-product.md:414-415](docs/plans/end-to-end-product.md). Also add a git-for-Windows check (P5 lists a "git check").
- **Medium:** remove the paste-code path for Claude, per the plan.

### Inferences
- The CATALOG model (a name maps to a fixed command) is a good pattern to keep as setup grows to Docker and OmniRoute.

### Gaps
- Not verified against current CLI releases: whether `claude auth status` / `codex login status` exit codes behave as assumed. Doing so would mean running real CLIs.

---

## 5. Desktop shell: sidecar lifecycle, handshake, packaging, signing, updates, macOS CI

### Takeaway
The supervision design is good: a handshake on stdout, the token kept out of HTML, restarts with
backoff, and quit through stdin EOF then kill. The **release build is not shippable**, though. The
PyInstaller engine is built in a separate "spike" job and never put into the Tauri bundle. The release
engine is started with no `--project`. There is no folder picker, no updater, no signing and no release
artifact. The macOS CI "timeouts" are runner starvation, not a code problem.

### Cited Findings
- **Lifecycle (confirmed, strength):** `supervise` restarts up to 5 times with 1/2/4/8/16 s (max 30 s) backoff; the count resets after 60 s of healthy run [engine.rs:22-26, 49-52, 81-102](desktop/src-tauri/src/engine.rs). The handshake times out after 90 s [engine.rs:22, 117-123](desktop/src-tauri/src/engine.rs). The handshake line is never echoed to logs [engine.rs:163-175](desktop/src-tauri/src/engine.rs). Quit closes stdin, waits 12 s, then kills [engine.rs:145-160](desktop/src-tauri/src/engine.rs); [lib.rs RunEvent::Exit](desktop/src-tauri/src/lib.rs). Windows uses `CREATE_NO_WINDOW` [engine.rs:227-232](desktop/src-tauri/src/engine.rs). The front end reconnects SSE with backoff and `Last-Event-ID`, and swaps address and token on restart [event-stream.ts](desktop/src/api/event-stream.ts); [app.tsx:27-49](desktop/src/app.tsx).
- **Release engine command (confirmed):** release builds run `<exe dir>/factory-engine serve`, with no `--project` and no `.exe` suffix [engine.rs:212-219](desktop/src-tauri/src/engine.rs). Without `--project`, the engine uses `load_config()`, whose default root is `Path(__file__).parents[2]` [config.py:10, 38](tools/factory/config.py); [__main__.py:164](tools/factory/__main__.py). In a PyInstaller build that is the bundle's extraction folder, not a user project (suspected effect; not run). `Command::new` on Windows does add `.exe` automatically (Rust std behaviour, from memory; not verified here). Debug builds always run `serve --demo` [engine.rs:197-211](desktop/src-tauri/src/engine.rs).
- **The sidecar is not bundled (confirmed):** `tauri.conf.json` has no `bundle.externalBin` or `resources` [tauri.conf.json](desktop/src-tauri/tauri.conf.json). The `engine-packaging` job builds `dist-engine/factory-engine` and only times its start and runs a Defender scan. It uploads no artifact and nothing is copied into `src-tauri` [desktop.yml:78-118](.github/workflows/desktop.yml). The `shell` job runs `pnpm tauri build` without the engine [desktop.yml:41-76](.github/workflows/desktop.yml).
- **No updater, signing or release (confirmed):** Cargo dependencies are `tauri`, `serde` and `serde_json` only, with no `tauri-plugin-updater` [Cargo.toml](desktop/src-tauri/Cargo.toml). There is no signing identity, Windows certificate or notarisation step, and no `upload-artifact` or release job in desktop.yml. The plan accepts "Unsigned at first, so Windows warns on first open" [end-to-end-product.md:144-145](docs/plans/end-to-end-product.md) and puts signing in P9 [end-to-end-product.md:486](docs/plans/end-to-end-product.md).
- **Naming (confirmed):** the shell is "Workshop" (`productName`, identifier `app.workshop.desktop`, handshake `WORKSHOP-ENGINE`) while the product and server are "Handoff" [tauri.conf.json](desktop/src-tauri/tauri.conf.json); [server.py:38, 79](tools/factory/app_ui/server.py).
- **Packaged checks (from the plan, not re-verified):** bug 14, "`{python}` means `sys.executable`, which is Handoff itself once packaged", so the installed app could not run its checks [end-to-end-product.md:366](docs/plans/end-to-end-product.md). The PyInstaller spec excludes pandas and streamlit [desktop.yml:97](.github/workflows/desktop.yml).
- **macOS CI (confirmed through the GitHub API, run 50030104137 on PR #2, `fix/A1-false-ready`):** all three macOS jobs (`shell (macos-latest)` and two `engine-packaging (macos-latest, …)`) have `runner_name: ""` and **zero steps**. They were cancelled at 15m01s. The check-run annotations say: "The job was not acquired by Runner of type hosted even after multiple attempts" and "Due to capacity constraints, jobs targeting macOS arm64 runners may experience longer queue times." The repository is private. The previous run, 50028101558, also failed at 15m02s. Every Linux and Windows job passed in 1–6 minutes. The workflow has no `timeout-minutes`, so the job was never acquired; it did not time out.
- **Engine start-up was measured but not used as a gate:** measure_start.py prints a median and has no threshold [measure_start.py](desktop/engine/measure_start.py).

**Fixes**
- **Critical:** finish packaging. Build the engine (onedir is better for start-up and antivirus) and declare it as a Tauri sidecar (`bundle.externalBin: ["binaries/factory-engine"]` with the target-triple suffix), or as a resources folder. Pass `--project <chosen folder>`. Add `tauri-plugin-dialog` (scoped) for "Open folder", and keep the recent-project list in per-user app data. Upload the Windows installer (NSIS/MSI) as a workflow artifact or draft release.
- **High:** add `tauri-plugin-updater` with a signed update manifest; it needs its own key, not a code-signing certificate. At minimum, add a "new version" check against GitHub Releases, as P5 lists.
- **High:** write engine and shell logs to the app-data log directory (e.g. `tauri-plugin-log`), and replace "see the log in the terminal".
- **Medium (CI):** drop macOS from PR CI for the Windows-only alpha, or run it with `workflow_dispatch` or nightly. Alternatively use `macos-13` (Intel) or another explicit label and set `timeout-minutes` so a starved queue fails fast. On a private repository, macOS minutes are also billed at a higher multiplier.
- **Low:** settle on one product name (Handoff) across the bundle, identifier and handshake.

### Inferences
- The desktop app is still effectively a dev-mode demo viewer: debug runs `--demo`, and release has no project and no engine binary. The browser app (`data-factory app`) is the only path that works end to end today, and it needs a terminal and `uv`.

### Gaps
- Not checked: Windows SmartScreen and Defender behaviour on the actual bundled installer, because none is produced. The spike's Defender scan ran on the bare engine only.
- Not checked: the WebView2 bootstrapper settings for clean Windows machines.

---

## 6. Gaps against the founder's alpha (one ticket, one Next.js project, Claude, Windows)

### Takeaway
Of the alpha's A2 loop ("open a folder, paste a ticket, build, checks, Try it, Approve → PR or update
main"), only "paste a ticket", "build" and "checks" exist in the app. Open-a-folder, Try it, solo
Approve, feedback, updates and the Windows installer are all missing as architecture, not just as UI.

### Cited Findings
- **Open a folder: missing (confirmed).** No API endpoint accepts a project [server.py:207-257](tools/factory/app_ui/server.py). The browser app uses the repository it was started in (`load_config()` default ROOT) [__main__.py:235-237](tools/factory/__main__.py). The desktop has no dialog plugin [capabilities/default.json](desktop/src-tauri/capabilities/default.json). The controller is single-project by design: "Only one project at a time" [controller.py:5](tools/factory/app_ui/controller.py).
- **Try it / preview: missing (confirmed).** There are no preview or run endpoints [server.py:232-257](tools/factory/app_ui/server.py). The engine CSP `default-src 'self'` would block an iframe preview; the plan notes it [end-to-end-product.md:358-360](docs/plans/end-to-end-product.md). The plan's design is at [end-to-end-product.md:117-136, 202](docs/plans/end-to-end-product.md).
- **Approve: partial (confirmed).** Approve works only when the project has a real git remote. It pushes the exact checked commit with `--force-with-lease` and opens a PR with `gh` [engine.py:874-899](tools/factory/engine.py); [controller.py:458-486](tools/factory/app_ui/controller.py). For a solo or local project, `_can_approve` is false because `git remote get-url local-only` fails [controller.py:458-465](tools/factory/app_ui/controller.py). Since `local-only` is the default for new users [controller.py:162-167](tools/factory/app_ui/controller.py), **a new user cannot approve anything** until they connect GitHub and `gh`. "Approve updates main for a solo project" [end-to-end-product.md:393-395](docs/plans/end-to-end-product.md) is not implemented: `publish` raises "this project is not set to send work to GitHub" [engine.py:878-879](tools/factory/engine.py). The desktop UI has no Approve action at all: it uses only `/api/tickets/retry`, `/api/tickets/add|draft` and `/api/history` [needs-you.tsx:9](desktop/src/panels/needs-you.tsx); [ticket-dialog.tsx](desktop/src/panels/ticket-dialog.tsx); [notebook.tsx:19](desktop/src/panels/notebook.tsx).
- **Setup in desktop: missing (confirmed).** No desktop panel calls `/api/setup*`. The Set up page exists only in the browser UI [setup.js](tools/factory/app_ui/web/setup.js).
- **Windows install: missing (confirmed)** (see section 5). The browser path needs `uv` and a terminal. The applications-menu shortcut is Linux-only [setup.py:519-521](tools/factory/setup.py). `open_browser_quietly` uses `os.dup(1)`/`os.dup(2)`, which can raise when there is no console, e.g. under `pythonw` on Windows (suspected) [server.py:272-288](tools/factory/app_ui/server.py).
- **Feedback: missing (confirmed).** There is no endpoint, UI or log export. The plan wants private in-app feedback, and where its inbox is hosted is still open [end-to-end-product.md:155-159, 503](docs/plans/end-to-end-product.md).
- **Updates and version migration: missing (confirmed).** There is no updater (section 5), and no version field in saved files; the plan requires one [end-to-end-product.md:163-164](docs/plans/end-to-end-product.md).
- **Next.js fit: missing (confirmed).** The templates and prompts assume pandas (section 3). Worktrees have no `node_modules`, and agents may not edit dependency files [end-to-end-product.md:345-347](docs/plans/end-to-end-product.md).
- **Stop/cancel a single ticket: missing.** Only Stop (wait) and Stop now (all) exist [controller.py:133-147](tools/factory/app_ui/controller.py).
- **Consent and cost guardrails: missing (confirmed).** There is no consent screen before agents run as the user, and no usage estimate or limit [end-to-end-product.md:353-356](docs/plans/end-to-end-product.md).

### Inferences
- Missing architectural pieces, in priority order for A2/A3:
  1. A project registry and open-folder flow with per-user settings in app data.
  2. A packaged engine passed `--project`, with an installer artifact.
  3. A local "approve updates main" path (fast-forward or merge the checked commit into the local main), alongside the PR path.
  4. A preview runner driven by the stack profile: start the dev server in the worktree on a free port, open it in a separate window (not an iframe), and keep the token away from it.
  5. Logs, a feedback channel, and an update check.
  6. Stack-profile-driven templates for Next.js.
- The plan document already lists most of these, and the code matches the plan's own "still open" items. No hidden progress was found beyond what the plan claims.

### Gaps
- The `fix/A1-false-ready` items were not checked against a real Windows machine; the plan itself says they have not been tried there.

---

## 7. Front-end code quality, tests, and duplication between app_ui/web and desktop

### Takeaway
There are two separate front ends for the same engine, plus a third prototype:
- the browser UI (vanilla JS, about 1,300 lines of JS and 1,500 of CSS, polling);
- the desktop UI (Preact + PixiJS TypeScript, about 3,300 lines, SSE);
- an untracked `web/workshop/` preview (about 1,000 lines of JS) that the desktop scene was ported from.

The browser UI has features the desktop lacks (Set up, Approve, History tab), and the desktop has the
scene. The desktop code is typed, linted and unit-tested. The browser UI has no front-end tests.

### Cited Findings
- **Sizes (confirmed):** app.js 1,125, setup.js 190, index.html 372, style.css 1,521; workshop/preview.js 814, sprites.js 200, workshop.css 885 (untracked) — `wc -l` on tools/factory/app_ui/web. Desktop: about 4,110 lines across `src/**` and `src-tauri/src/*.rs`, with the scene at about 2,280 lines (agent.ts 502, room.ts 491, choreography.ts 295, bean.ts 259, workshop-scene.ts 228).
- **Duplication (confirmed):** two ticket forms, [ticket-dialog.tsx](desktop/src/panels/ticket-dialog.tsx) (279 lines) and the form in app.js. Two state clients: `/api/state` polling every 1 s [app.js:966, 1121](tools/factory/app_ui/web/app.js) versus SSE [event-stream.ts](desktop/src/api/event-stream.ts). The desktop `bean.ts` says it is "drawn from the approved preview rig (tools/factory/app_ui/web/workshop/sprites.js)" [bean.ts:2](desktop/src/scene/bean.ts). API types are hand-written in [types.ts](desktop/src/api/types.ts) (153 lines), with no schema shared with the Python views.
- **Tests (confirmed):** desktop vitest has 8 files and 45 tests covering the SSE parser, event stream, scene layout, choreography, agent, frame budget, describe and engine-state. ESLint (airbnb-extended, perfectionist, unused-imports) and Prettier are clean. There are no component tests for the panels and no end-to-end test of the Tauri window. Rust has 4 unit tests (handshake, backoff, status serialisation) [engine.rs:236-276](desktop/src-tauri/src/engine.rs). Python tests: test_app.py (224 lines) covers drafting and validation, token and Host checks and the controller; test_engine_service.py (243) covers the SSE hub, CORS/Origin and the handshake/stdin lifecycle; test_setup.py (217) covers setup. CI runs only `test_engine_service` and `test_app` in the desktop workflow [desktop.yml:19](.github/workflows/desktop.yml). The browser UI (app.js/setup.js) has **no tests**.
- **Code quality, browser UI (confirmed):** a hand-rolled keyed DOM diff with `innerHTML` and `esc()` [app.js:120-140](tools/factory/app_ui/web/app.js), a few unescaped interpolations (section 1), and a reload-once-on-403 token refresh [app.js:109-115](tools/factory/app_ui/web/app.js). **Desktop:** Preact signals store [store.ts](desktop/src/state/store.ts), a typed client [engine-client.ts](desktop/src/api/engine-client.ts) and clean separation of api/state/scene/panels. `retryDelay` and the SSE parser are pure and tested.
- **Event contract (confirmed, fragile):** the scene depends on `events.parse_event`, which regex-parses human log lines into kinds [events.py:19-50](tools/factory/app_ui/events.py). Any rewording of a log message silently turns an event into a `note`.

**Fixes**
- **High:** choose one UI for the alpha. The desktop is the shipping vehicle, so port Set up, Approve and History into Preact, then retire or freeze `app_ui/web`. Alternatively, serve the desktop build from the engine for browser mode, so there is one codebase.
- **Medium:** emit structured events from the Dispatcher and controller (kind plus fields) and render log text from them, instead of regex-parsing log lines. Generate `types.ts` from one schema (pydantic/TypedDict to JSON Schema) or add a contract test that loads a real `state()` snapshot into the TS types.
- **Medium:** add `tools.tests.test_setup` (and the rest of the suite) to the desktop workflow, or rely on gates.yml. Add a smoke test that starts `serve --demo`, connects SSE and creates a ticket, run on Windows.
- **Low:** commit or delete the untracked `web/workshop/` prototype; it is the design source for bean.ts.

### Inferences
- Maintaining two front ends is the biggest drag on velocity for one maintainer. The desktop codebase is the better-engineered one.

### Gaps
- Test coverage percentages were not measured; no coverage tooling is configured for vitest or Python here.
