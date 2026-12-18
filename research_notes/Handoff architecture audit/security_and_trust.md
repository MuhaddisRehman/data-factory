# Security and trust model of Handoff (data-factory): threat model and gap list

Scope: code read on branch `test/A1-regression-suite` with the uncommitted false-ready fixes in the
working tree (so the engine.py line numbers below are for the working tree, not HEAD). Vendor docs and
terms were fetched on 2026-12-18. Code citations use `file:line` relative to the repository root
(`/home/muhaddis/Documents/university/MSCS/CS591/Assignments/05FinalProject/data-factory`). No real
AI CLI was run. Docker was not built.

Severity scale: **Critical** = a tester's machine, credentials or company code can be compromised or
leaked through normal use; **High** = the human-approval or gate guarantee can be bypassed;
**Medium** = needs an insider or an unusual setup, or leaks less sensitive data; **Low** = hygiene.

## 1. Threats: prompt injection, exfiltration, push before approval, hooks, supply chain, host execution

### Takeaway
Outside Docker, every agent runs as the user with the full environment, and AI-written code then runs on
the host through the gates, fix commands and commit hooks, *even when the agent ran in Docker*. The
"nothing leaves until a person approves" promise rests on a git environment variable that the
code itself calls advisory, and on a local HTTP API whose token any local process can read. Today the
only real containment is the CLI's own permission mode (Claude `acceptEdits` in `-p`, Codex
`workspace-write`), and the planned switch to Claude `auto` plus Antigravity's allow-list removes most of
that.

### Cited Findings

**Trust boundary as built**
- The agent's process inherits the whole parent environment: `env={**os.environ, **(env or {})}` —
  [tools/factory/engine.py:109](tools/factory/engine.py). So `JIRA_EMAIL`/`JIRA_API_TOKEN` (read from env
  at [tools/factory/queues.py:264-267](tools/factory/queues.py)), and any `GH_TOKEN`, `ANTHROPIC_API_KEY`,
  cloud credentials etc. are visible to the agent.
- Worktrees live outside the repository folder (`worktrees_dir: "../data-factory-worktrees"`,
  [factory.yaml:45](factory.yaml); path built at [engine.py:576-578](tools/factory/engine.py)), which
  is a git isolation measure, not a security boundary: the agent runs as the user. The plan says so
  itself: "A separate copy is not a sandbox: an agent on auto can reach other files" —
  [docs/plans/end-to-end-product.md:183-185](docs/plans/end-to-end-product.md).

**T1. Push / PR before approval (High)**
- `no_push_environment` only sets `remote.<name>.pushurl` to a dummy value via `GIT_CONFIG_*` env vars;
  the docstring says "This stops a well-meant push, not an agent set on getting around it" —
  [engine.py:204-213](tools/factory/engine.py). It is applied only to the non-Docker path
  ([engine.py:669](tools/factory/engine.py)). Bypasses: `git push <full URL>`, `env -u GIT_CONFIG_COUNT
  git push`, `gh pr create`/`gh api`, or `git credential fill` to obtain the stored token (Git Credential
  Manager on Windows hands the token to any process running as the user — general git behaviour, not
  re-verified against git-scm docs in this session).
- Claude Code's auto mode allows by default "pushing to any branch of the current repository (non-deploy
  branch names)" and "reading `.env` and sending credentials to their matching API" — [Claude Code
  permission modes](https://code.claude.com/docs/en/permission-modes). So the planned move to
  `--permission-mode auto` ([end-to-end-product.md:179](docs/plans/end-to-end-product.md)) makes an
  early push an *allowed-by-default* action, not merely a possible bypass.
- **Local API self-approval.** The browser-mode app listens on a fixed port, `APP_PORT = 8591`
  ([tools/factory/__main__.py:33](tools/factory/__main__.py)). `GET /` serves `index.html` with the
  session token substituted in, with only a Host-header check and no auth
  ([tools/factory/app_ui/server.py:127-140](tools/factory/app_ui/server.py), routing at ~193-200). POST
  accepts requests with *no* `Origin` header (`origin is None or ...`,
  [server.py:99-102](tools/factory/app_ui/server.py)). So any local process, including an agent running
  `curl` or `python`, can read the token and call `/api/tickets/approve`, `/api/tickets/add`,
  `/api/setup/publishing`, `/api/lanes/enabled`, `/api/setup/install`
  ([server.py:230-256](tools/factory/app_ui/server.py)). The CSRF/DNS-rebinding defences in the header
  docstring ([server.py:1-12](tools/factory/app_ui/server.py)) protect against *web pages*, not local
  processes. In desktop (headless) mode the port is random (`--port` default 0,
  [__main__.py:195](tools/factory/__main__.py)) but still scannable on loopback, and the same static
  handler substitutes the token.
- An agent can leave a detached process behind (double-fork/`setsid` on POSIX; an orphaned child on
  Windows) that outlives `end_process_tree`, which kills a process group (POSIX) or `taskkill /T` tree
  ([engine.py:81-90](tools/factory/engine.py)); such a process could approve later when the ticket
  reaches review. (Inference from the code; not tested.)

**T2. AI-written code runs on the host even in Docker mode (Critical for the "container mode" claim)**
- After the agent finishes, the factory runs fix commands ([engine.py:768-769](tools/factory/engine.py)),
  `git commit` (which runs the repository's commit hooks, [engine.py:448-457](tools/factory/engine.py))
  and the gate command ([engine.py:788](tools/factory/engine.py)) on the host, in the agent's worktree.
  `factory.yaml`'s checks run `pytest`, `ruff` and `python -m app.smoke` on agent-written code
  ([factory.yaml:17-27](factory.yaml)). The plan acknowledges: "only the agent is confined. Checks run on
  the computer itself, and so would previews" ([end-to-end-product.md:263-265](docs/plans/end-to-end-product.md)).
- `docs/DOCKER.md` claims "it cannot read or change anything else on your computer, whatever tool it
  uses" ([docs/DOCKER.md:3-5](docs/DOCKER.md)); that is true of the agent process only, so a test the
  agent writes (e.g. `tests/test_x.py` that reads `~/.ssh` and POSTs it) executes on the host at gate
  time. The doc's claim is misleading to testers as written.
- Commit hooks: if a project uses `core.hooksPath` pointing into the tree (e.g. husky `.husky/`), the
  hook scripts are files in the agent's worktree, so an agent can rewrite them and the factory's host
  `git commit` executes them. Nothing in `PROTECTED` ([tools/factory/model.py:13-23](tools/factory/model.py))
  covers `.husky/*`, `.githooks/*` or `package.json` scripts. Without Docker the agent can also write the
  main repository's `.git/hooks/` directly (shared by all worktrees).

**T3. Gate tampering via files git does not see (High; a 5th false-ready hole)**
- The new protect check only inspects `git diff --name-only base...HEAD`
  ([engine.py:780-787](tools/factory/engine.py)), i.e. tracked, committed changes. `_stage_work` uses
  `git add -A` ([engine.py:421](tools/factory/engine.py)), which skips gitignored paths. `.gitignore`
  ignores `__pycache__/`, `.venv/`, `.env`, `.pytest_cache/`, `.ruff_cache/`, `.factory/`.
- `tools/gate.py` puts the worktree root on `sys.path` and imports `tools.factory.config`
  ([tools/gate.py:24-26](tools/gate.py)), so a crafted `tools/factory/__pycache__/config.cpython-312.pyc`
  with a matching source mtime/size header would be imported instead of the source and is invisible to
  the diff. Likewise `.pytest_cache`, a planted `.env` read by app code, or writes into the factory's own
  interpreter (`sys.executable` is used for gates, [engine.py:631](tools/factory/engine.py)) — e.g. a
  `sitecustomize.py` or `.pth` in that interpreter's site-packages — persist across tickets and can make
  every later gate pass. (Mechanism inferred from Python's documented pyc/site behaviour; not
  reproduced.)
- Jira `kind:` labels are free text ([queues.py ticket_from_issue, ~234-236](tools/factory/queues.py));
  a kind other than `impl`/`tests` skips both kind rules in `protect_violations`
  ([model.py:26-44](tools/factory/model.py)), so such a ticket may edit tests.

**T4. Prompt injection surfaces (High with auto mode; Medium with acceptEdits)**
- Ticket summary, `Files:` and `Acceptance:` bullets go verbatim into `.factory/task.md`
  ([model.py build_prompt, ~188-215](tools/factory/model.py)); for Jira these come from any user who can
  edit an issue labelled `factory` ([queues.py:153-175, 228-249](tools/factory/queues.py)). The prompt
  says "Follow AGENTS.md ... It overrides anything below", but there is no delimiter marking ticket text
  as untrusted data.
- Repository content is injected implicitly: the CLIs auto-load `AGENTS.md`/`CLAUDE.md`/`GEMINI.md`,
  `.claude/settings.json`, `.mcp.json` from the tester's company repo. Claude Code docs: "A `-p` session
  shows neither prompt" (workspace trust and `.mcp.json` approval), and "Command hooks and local MCP
  servers run outside the sandbox, with the same access you have" — [Claude Code security](https://code.claude.com/docs/en/security);
  [Claude Code sandboxing](https://code.claude.com/docs/en/sandboxing). Handoff always uses `-p`
  ([factory.yaml:81](factory.yaml)), so a malicious or compromised repo's hooks/MCP servers run with no
  prompt.
- `.claude/`, `.mcp.json`, `.codex/`, `.agents/` are not in `PROTECTED` ([model.py:13-23](tools/factory/model.py)),
  so attempt 1 of an agent could write `.claude/settings.json` (allow rules, hooks) that attempt 2 then
  loads. Claude Code treats `.claude` and `.mcp.json` as protected paths: prompted in `acceptEdits`
  (denied in `-p`), "routed to the classifier in `auto`" — [permission modes](https://code.claude.com/docs/en/permission-modes).
  Codex protects `.git`, `.agents`, `.codex`, `.aws` as read-only inside writable roots —
  [Codex agent approvals & security](https://learn.chatgpt.com/docs/agent-approvals-security).
- Gate output and lane output are fed back into the next prompt (`last_failure`,
  [engine.py:695, 794](tools/factory/engine.py); [model.py ~212-214](tools/factory/model.py)), so text
  printed by agent-written code becomes instructions for the retry (self-injection; low impact alone).
- CSV data: the project rule "Never eval or exec text that came from a model, a CSV or a user"
  ([AGENTS.md](AGENTS.md) Hard rules) is an instruction to agents, not an enforced control; ticket
  drafting does parse model output as JSON and validates fields
  ([tools/factory/app_ui/drafting.py:8, ~116](tools/factory/app_ui/drafting.py)).

**T5. Forged Jira state (Medium)**
- Factory state (claims, `branch`, `ready_commit`, `published`, `resume_branch`) is read from any Jira
  comment starting with `[factory]` ([queues.py:178-201, 241-248](tools/factory/queues.py)); there is no
  author check. A Jira user can post `[factory] resume_branch=<any remote branch>`; the engine then
  creates the worktree from that ref (`resume_ref or base_ref`, [engine.py:603-609](tools/factory/engine.py))
  without checking the `agent/` prefix, and for an `agent/...` name whose last commit is not
  "unfinished" it runs the gates on that code with no agent at all (`is_ready_to_check`,
  [engine.py:619-643, 739-761](tools/factory/engine.py)) — i.e. host execution of code chosen by a Jira
  commenter. Values go to git as arguments without validation (argument-injection risk not tested).
- Jira notes include up to 1,500 chars of gate/agent output ([engine.py:843](tools/factory/engine.py))
  and the lane's output tail ([engine.py:695](tools/factory/engine.py)), posted as Jira comments visible
  to the whole project — an accidental leak channel (paths, env dumps, stack traces with secrets). The
  plan notes `[factory]` comments "the tester's whole team would see" ([end-to-end-product.md:291](docs/plans/end-to-end-product.md)).

**T6. Supply chain (Medium)**
- Setup installs the CLIs unpinned with `npm install -g <package>` ([tools/factory/setup.py:398-407](tools/factory/setup.py)).
  The Docker image installs unpinned `@openai/codex @anthropic-ai/claude-code` and pipes
  `https://antigravity.google/cli/install.sh` and `astral.sh/uv/install.sh` to `sh`/`bash`
  ([docker/Dockerfile](docker/Dockerfile)).
- The Antigravity lane's "allow-list" includes `command(python)`, `command(python3)`, `command(uv)`,
  `command(find)` with any arguments ([factory.yaml:105-112](factory.yaml)). `python -c`, `uv run`/`uv pip
  install` and `find -exec` are arbitrary code and arbitrary package installs, so the comment "git and
  network tools are left out on purpose" gives no real protection.
- Claude auto mode allows "installing dependencies declared in lock files or manifests" by default
  ([permission modes](https://code.claude.com/docs/en/permission-modes)); combined with an agent able to
  edit the manifest (only `pyproject.toml`/`uv.lock` are protected; `package.json` is not —
  [end-to-end-product.md, Audit "Protected files are fixed"](docs/plans/end-to-end-product.md)), a
  typosquatted or injected dependency would be installed and later executed by the gates on the host.

**T7. Configuration as code (Medium)**
- `lanes.*.command`, `gate_command`, `stack.checks` and `docker.extra_args` are read from
  `factory.yaml` and `lanes.local.yaml` and executed as argument lists ([tools/factory/config.py:38-46](tools/factory/config.py);
  [engine.py:631-635, 220-233](tools/factory/engine.py)). Whoever can commit `factory.yaml` to a tester's
  main branch decides what runs on every tester's machine, and `extra_args` can add `--privileged` or
  `-v /:/host`. Same trust level as the repo's own build scripts, but should be stated.

**T8. Docker isolation gaps (Medium, matters once container mode ships)**
- `docker_command` uses the default network (no `--network none` or egress allow-list), mounts the
  worktree read-write, and mounts a persistent home volume that holds the CLI login
  ([engine.py:220-233](tools/factory/engine.py)); DOCKER.md states network is "open (the CLI needs its
  API)" ([docs/DOCKER.md:10-13](docs/DOCKER.md)). So a prompt-injected agent can still exfiltrate the
  repository and the CLI's own token.
- Without Enhanced Container Isolation, Docker Desktop containers "run as true root" in the VM; ECI adds
  user namespaces ([Docker ECI](https://docs.docker.com/enterprise/security/hardened-desktop/enhanced-container-isolation/)).
  Handoff's `--cap-drop ALL`, `no-new-privileges`, non-root `USER node` already reduce this.
- The image was never built or run ([end-to-end-product.md:263-264](docs/plans/end-to-end-product.md)).

### Inferences
- Gap list ranked for the alpha:
  1. **Critical** — Agents run unsandboxed as the user with the full environment (env inheritance,
     home directory, other repos, `~/.ssh`, `~/.claude/.credentials.json`, `~/.codex/auth.json`, GCM).
     *Mitigate:* pass an allow-listed environment to agents (PATH, HOME/USERPROFILE, locale, CLI config
     vars; strip `JIRA_*`, `GH_TOKEN`, `GITHUB_TOKEN`, `AWS_*`, `AZURE_*`, `ANTHROPIC_API_KEY` unless the
     lane needs it); keep Claude on `acceptEdits`/`dontAsk` with explicit allow rules for the test
     command instead of `auto` for the alpha, or if `auto` is kept, ship a managed `--settings` with
     `permissions.blockReadsOutsideWorkingDirectories: true` and deny rules for `git push`, `gh`,
     `curl`/`wget`, `git credential`.
  2. **Critical** — Gates, fix commands and commit hooks execute AI-written code on the host, including
     in "container mode". *Mitigate:* in container mode run fixes, commit-hook-free commit, and gates
     inside the same (or a second, network-less) container; until then reword DOCKER.md and the consent
     screen.
  3. **High** — Local API self-approval via token in unauthenticated `GET /`. *Mitigate:* never put the
     token in served HTML (deliver via Tauri handshake only, which already exists); in browser mode,
     use a one-time launch URL with the token in the fragment and an HttpOnly SameSite=Strict cookie;
     require an `Origin` header on POST; require a fresh human gesture for approve (e.g. re-typed key
     or OS-level confirm in Tauri); consider a Unix socket / named pipe with an ACL instead of TCP.
  4. **High** — Push before approval is advisory. *Mitigate:* run agents with `GIT_CONFIG_GLOBAL`/
     `GIT_CONFIG_NOSYSTEM=1` and `GIT_TERMINAL_PROMPT=0`, `GCM_INTERACTIVE=never`, no credential helper,
     and no `gh` token in env; on the server side ask testers to enable branch protection so only PRs
     reach `main`; for publishing, use a short-lived token only the factory process holds.
  5. **High** — Gitignored-file and interpreter tampering of gates (pyc, site-packages, caches).
     *Mitigate:* run gates in a fresh checkout of the exact commit (`git worktree add --detach <commit>`
     into a clean folder, or `git clean -ffdx` first), run Python with `-I -B` and
     `PYTHONDONTWRITEBYTECODE=1`, and use a gate interpreter/venv the agent cannot write.
  6. **High** — Repository-controlled agent config (`.claude/`, `.mcp.json`, hooks) loaded with no trust
     prompt in `-p`. *Mitigate:* add `.claude/**`, `.mcp.json`, `.codex/**`, `.agents/**`, `.husky/**`,
     `.githooks/**`, `package.json` scripts to `PROTECTED`; launch Claude with `--strict-mcp-config`
     /`--setting-sources` limited to user+managed (verify flag names on the installed version); show the
     tester, at project onboarding, which repo-level agent configs exist.
  7. **Medium** — Jira comment forgery, unvalidated `resume_branch`, unknown `kind:` labels, Jira notes
     leaking output. *Mitigate:* only trust `[factory]` comments authored by the configured Jira account;
     require `agent/` prefix and `git check-ref-format`; reject unknown kinds; post only a fixed short
     note to Jira and keep raw output local (the plan's "Handoff keeps its own working state" already
     points this way).
  8. **Medium** — Antigravity allow-list is effectively full shell. *Mitigate:* drop `python`/`uv`/
     `find` from the allow-list or restrict to exact commands; otherwise label the lane as unconfined.
  9. **Medium** — Unpinned CLI installs and `curl | sh` in the Dockerfile. *Mitigate:* pin versions and
     verify checksums; build the image from a digest-pinned base.
  10. **Low** — `tickets.yaml` is not gitignored (`git check-ignore` returns nothing) and accumulates
     notes with agent output; it could be committed to a company repo by accident.
- Prompt injection cannot be prevented by wording; the controls that matter are the ones above that
  limit what an injected agent can reach (filesystem, network, credentials, approval API).

### Gaps
- Whether a Docker Desktop container can reach a host service bound to `127.0.0.1` via
  `host.docker.internal` (which would expose the Handoff API to containerised agents) — the Docker
  Desktop networking page fetched did not say.
- Whether Codex `workspace-write` with network off also blocks loopback (`127.0.0.1:8591`); the Codex
  page says "By default, the agent runs with network access turned off" but not whether loopback is
  included.
- Antigravity `agy` sandbox/permission semantics were not checked against Google's docs in this session.
- None of the bypasses above was reproduced; they are code-reading results.

## 2. How secrets are handled (env vars, lanes.local.yaml, logs, prompts)

### Takeaway
Handoff itself writes no secrets to disk or logs that I could find, but it hands every secret in its
environment to every agent, and it posts raw agent/gate output to Jira. CLI logins sit in plaintext
files in the user's home that any unsandboxed agent can read.

### Cited Findings
- Jira credentials come only from env vars and are held in memory as a Basic auth header
  ([queues.py:264-267](tools/factory/queues.py); [factory.yaml:39](factory.yaml)). The same env is passed
  to agents ([engine.py:109](tools/factory/engine.py)).
- `lanes.local.yaml` is gitignored ([.gitignore](.gitignore)) and today holds worker name, queue,
  remote and lane switches only (inspected; no secrets). It sits in the repo root next to the
  worktrees, readable by any unconfined agent. The plan wants future OmniRoute keys out of files
  ("Provider keys pass from the page to OmniRoute ... Handoff never logs or saves them",
  [end-to-end-product.md:326](docs/plans/end-to-end-product.md)) and the Jira token in Windows
  Credential Manager ([end-to-end-product.md:296](docs/plans/end-to-end-product.md)) — note that a
  credential-manager secret is still retrievable by any process running as the user.
- `.factory/runs.jsonl` rows contain time, worker, lane, ticket key, kind, difficulty, attempts,
  outcome, seconds, gate failures and token usage only ([engine.py:726-731](tools/factory/engine.py)).
- The app log is an in-memory deque of status lines ([tools/factory/app_ui/controller.py:71-93](tools/factory/app_ui/controller.py));
  no log file writer was found in `tools/factory` or `desktop/src-tauri/src` (grep for `.log`,
  `FileHandler`, `logging.`).
- Prompts (`.factory/task.md`) contain ticket text and the last gate output, not secrets by design
  ([model.py build_prompt](tools/factory/model.py)); but gate output can include anything a test
  prints, and that is sent to the model provider and, for Jira, to Jira comments
  ([engine.py:695, 843](tools/factory/engine.py)).
- No outbound network calls other than Jira and the loopback self-check were found in `tools/factory`
  (grep for `urlopen`/`http`), i.e. no telemetry.
- CLI credential storage: Claude Code stores logins in `~/.claude/.credentials.json` (Linux, mode 0600)
  and on Windows in `%USERPROFILE%\.claude\.credentials.json`, which "inherit[s] the access controls of
  your user profile directory" — [Claude Code authentication](https://code.claude.com/docs/en/authentication).
  Codex "caches login details locally in a plaintext file at `~/.codex/auth.json` or in your OS-specific
  credential store" and says "treat `~/.codex/auth.json` like a password" —
  [Codex auth](https://learn.chatgpt.com/docs/auth).
- In `-p` mode Claude Code always uses `ANTHROPIC_API_KEY` when present ("In non-interactive mode
  (`-p`), the key is always used when present") — [Claude Code authentication](https://code.claude.com/docs/en/authentication).
  Because Handoff passes the full env, a tester with that variable set for another project would be
  billed on the API key, not their subscription.

### Inferences
- The main secret risk is not Handoff's storage but the agent's reach: an env allow-list plus filesystem
  confinement (Docker, or Claude's `blockReadsOutsideWorkingDirectories` + sandbox on WSL2) is the fix.
- Add an output scrubber (regex for common token formats, plus the values of known secret env vars)
  before anything is posted to Jira, a PR body, or fed back into a prompt.

### Gaps
- `setup.py` passes a sign-in code to a CLI's stdin ([setup.py:~440-445](tools/factory/setup.py)); I did
  not verify whether `job.output` (shown in the page) can echo it back.

## 3. What the tools' isolation modes actually guarantee (Claude Code, Codex, Docker; Windows)

### Takeaway
None of the CLI modes is a security boundary on its own, and the strongest OS-level sandboxes (Claude's
Bash sandbox) do not run on native Windows. Claude `-p --permission-mode acceptEdits` is the most
restrictive configuration Handoff uses today; `auto` is explicitly "not a guarantee of safety" and allows
pushes and outside reads by default. Docker confines only what runs in it.

### Cited Findings
- **Claude `acceptEdits`**: auto-approves reads, edits and `mkdir/touch/rm/rmdir/mv/cp/sed` inside the
  working directory; "Other Bash commands prompt" — [permission modes](https://code.claude.com/docs/en/permission-modes).
  In `-p` (v2.1.302+), calls needing approval "are denied unless allowed by allow rules, hooks, a
  `canUseTool` callback, or `--permission-prompt-tool`" (same page). So today's Claude lane cannot run
  arbitrary shell, but also cannot run `python tools/gate.py test` as the prompt asks unless an allow
  rule exists.
- **Claude `auto`**: "Auto mode reduces permission prompts but does not guarantee safety. Use it for
  tasks where you trust the general direction, not as a replacement for review on sensitive
  operations." Blocks by default e.g. `curl | bash`, sending sensitive data to external endpoints, force
  push, merging unapproved PRs; allows by default local file operations, installing declared
  dependencies, reading `.env` and sending credentials to their matching API, read-only HTTP requests,
  and "pushing to any branch of the current repository". "Reads outside the working directory are
  allowed without a prompt by default"; `permissions.blockReadsOutsideWorkingDirectories: true` makes
  file tools refuse them. Admins can disable via `permissions.disableAutoMode`; a session started with
  `--permission-mode auto` then starts in Manual. Requires Opus 4.6+/Sonnet 4.6+/Haiku 5.5/Fable models;
  on by default for Team/Enterprise. — [permission modes](https://code.claude.com/docs/en/permission-modes).
  The `--permission-prompts none` flag named in the plan ([end-to-end-product.md:179](docs/plans/end-to-end-product.md))
  was not found in the portion of the docs read — **unverified**.
- **Claude `bypassPermissions`**: "Only use this mode in isolated environments like containers, VMs, or
  dev containers without internet access" — [permission modes](https://code.claude.com/docs/en/permission-modes).
- **Claude Bash sandbox**: "Bash sandboxing isn't a security boundary. Anyone who can choose the commands
  Claude runs, for example through a malicious repository, can get around it." It covers Bash/PowerShell/
  Monitor only; Read/Edit/Write tools, hooks and local MCP servers run outside it. Reads: "commands can
  read most of your files, including many credentials." "Bash sandboxing runs on macOS, Linux, and WSL2.
  On Windows, run Claude Code in WSL2 to use it." In auto mode, after a sandbox block "Claude can then
  rerun the command outside the sandbox without asking you." — [Claude Code sandboxing](https://code.claude.com/docs/en/sandboxing).
- **Claude on Windows**: warning against WebDAV / `\\*` paths, which "may allow Claude Code to trigger
  network requests to remote hosts, bypassing the permission system" — [Claude Code security](https://code.claude.com/docs/en/security).
- **Claude `-p` and repo config**: "A `-p` session shows neither prompt" (trust dialog, `.mcp.json`
  approval) — [Claude Code security](https://code.claude.com/docs/en/security).
- **Codex**: `workspace-write` lets Codex "read files, make edits, and run commands in the working
  directory automatically"; "By default, the agent runs with network access turned off"; `.git` (also as
  a pointer file), `.agents`, `.codex`, `.aws` are read-only even inside writable roots; `danger-full-access`
  is "not recommended"; prompt injection "can cause the agent to fetch and follow untrusted
  instructions". Windows: native sandbox via MXC (`elevated`/`unelevated` are legacy fallbacks), WSL2
  uses the Linux `bwrap` sandbox, WSL1 unsupported — [Codex agent approvals & security](https://learn.chatgpt.com/docs/agent-approvals-security).
  Handoff's Codex and local lanes use `--sandbox workspace-write` ([factory.yaml:95, 120](factory.yaml)),
  which is the best-contained lane today (Codex's read scope is not limited to the workspace per the page
  summary — reads of `~` are likely possible; **not confirmed**).
- **Docker**: without ECI "containers run as true root" in the VM; with ECI, user namespaces map
  container root to an unprivileged VM user; "Host directory mounts continue to work" —
  [Docker ECI](https://docs.docker.com/enterprise/security/hardened-desktop/enhanced-container-isolation/).
  Container outbound traffic is NATed through `com.docker.backend`; restricting it means firewall rules on
  `com.docker.backend.exe` on Windows — [Docker Desktop networking](https://docs.docker.com/desktop/features/networking/).
  Handoff's container gets the worktree only, `--cap-drop ALL`, `no-new-privileges`, memory/CPU/pids
  limits, but open network ([engine.py:220-233](tools/factory/engine.py)).

### Inferences
- For Windows testers today: no Claude OS sandbox (unless they run Handoff inside WSL2), Codex has a
  native sandbox, Antigravity's allow-list is bypassable, and Docker requires Docker Desktop + WSL2. The
  realistic alpha posture is "permission mode + env scrubbing + consent", not "sandboxed".
- Switching the default Claude lane to `auto` increases risk materially versus `acceptEdits` in `-p`;
  if done, pair it with a Handoff-supplied settings file (deny rules, `blockReadsOutsideWorkingDirectories`)
  and verify the classifier still blocks the self-approval curl.

### Gaps
- The second part of the permission-modes page (beyond 100k chars) was not read; it may document
  `--permission-prompts`.
- Antigravity and Gemini CLI permission/sandbox docs were not fetched.

## 4. Terms-of-service risk: subscriptions through an orchestrator and through OmniRoute

### Takeaway
Spawning the unmodified `claude` binary that the user signed into with their own Pro/Max plan is
explicitly carved out as allowed; routing that subscription through a proxy like OmniRoute, or Handoff
ever touching the OAuth token, is explicitly prohibited. Heavy parallel automation sits in a grey zone
because limits "assume ordinary, individual usage". OpenAI's consumer terms prohibit programmatic output
extraction and recommend API keys for automation; ChatGPT-plan Codex automation should be treated as
risky.

### Cited Findings
- Anthropic: "OAuth authentication is intended exclusively for purchasers of Claude Free, Pro, Max, Ultra,
  Team, and Enterprise subscription plans and is designed to support ordinary use of Claude Code and other
  native Anthropic applications." "Anthropic does not permit third-party developers to offer Claude.ai
  login into their own applications, or to route requests through Free, Pro, Max, or Ultra plan
  credentials on behalf of their users. Moreover, developers may not collect, store, or intermediate
  Claude.ai credentials or session tokens." But: "Nor does it prevent an end user from signing in to the
  unmodified Claude Code binary with their own Claude subscription, including where a platform hosts
  Claude Code." "Advertised usage limits for Pro, Max, and Ultra plans assume ordinary, individual usage of
  Claude Code and the Agent SDK." Enforcement "may [be done] without prior notice." —
  [Claude Code legal and compliance](https://code.claude.com/docs/en/legal-and-compliance).
- Offering Claude Code in a product requires the Commercial Terms, an unmodified binary, and "Each end
  user must authenticate with their own Anthropic API key, Claude subscription plan credentials, or 3P
  inference provider credential"; no use of Claude Code/Anthropic names in the product name or logo —
  same page.
- Anthropic Consumer Terms (effective Oct 8, 2025): prohibits access "through automated or non-human
  means, whether through a bot, script, or otherwise" "Except when you are accessing our Services via an
  Anthropic API Key or where we otherwise explicitly permit it"; "You may not share your Account login
  information ... with anyone else"; no use "To develop any products or services that compete with our
  Services" — [Anthropic Consumer Terms](https://www.anthropic.com/legal/consumer-terms).
- Secondary reporting: Anthropic clarified the third-party-harness OAuth ban on 2026-02-19 and blocked
  subscription OAuth in third-party harnesses from 2026-04-04 — [The Register](https://www.theregister.com/2026/02/20/anthropic_clarifies_ban_third_party_claude_access);
  [VentureBeat](https://venturebeat.com/technology/anthropic-cuts-off-the-ability-to-use-claude-subscriptions-with-openclaw-and)
  (secondary; dates not verified against an Anthropic announcement).
- OpenAI Terms of Use (effective Jan 1, 2026): may not "Automatically or programmatically extract data or
  Output"; "You may not share your account credentials or make your account available to anyone else";
  may not "circumvent any rate limits or restrictions" — [OpenAI Terms of Use](https://openai.com/policies/row-terms-of-use/).
- Codex auth docs: "Use API key authentication for programmatic Codex CLI workflows, such as CI/CD jobs";
  "API keys are still the recommended default for automation"; admins can let members create tokens for
  "trusted, non-interactive Codex local workflows"; "Don't expose Codex execution in untrusted or public
  environments" — [Codex auth](https://learn.chatgpt.com/docs/auth).
- OmniRoute (diegosouzapw/OmniRoute, MIT) is a local OpenAI-compatible gateway that lists Claude Code /
  Codex / Gemini CLI subscriptions as its first fallback tier; OAuth-subscription proxying is done by
  related projects such as CLIProxyAPI — per search results summarising project READMEs
  ([OmniRoute GitHub](https://github.com/diegosouzapw/OmniRoute); [CLIProxyAPI](https://github.com/01ai/CLIProxyAPI));
  not independently verified. The plan already decides "Subscriptions stay on their own CLIs ... Sending
  a consumer subscription through a proxy may break that provider's terms"
  ([end-to-end-product.md:111-113](docs/plans/end-to-end-product.md)).

### Inferences
- Current design (each tester signs in to their own unmodified CLI through the vendor's own flow;
  Handoff never reads the token) fits Anthropic's documented carve-out. Keep it that way: never read
  `.credentials.json`/`auth.json`, never inject `CLAUDE_CODE_OAUTH_TOKEN`, and do not configure OmniRoute
  with subscription OAuth providers — only API keys, free providers and local models.
- "Ordinary, individual usage" is the residual risk: `sessions: N` up to 8 per lane
  ([engine.py:47, 236-242](tools/factory/engine.py)) running unattended could look non-ordinary. For
  testers, default to 1 session per subscription and say in onboarding that heavy automation should use
  an API key or Team/Enterprise plan.
- Company repos on personal consumer plans: the tester's employer's code is sent under consumer terms
  (where training preferences are a user setting, per [Claude Code security](https://code.claude.com/docs/en/security)
  "Consumer users can change their privacy settings"). Testers should confirm their employer allows it,
  or use a company Team/Enterprise/API account.
- A commercial release that "runs Claude Code" must accept the Commercial Terms and must not use
  "Claude"/"Anthropic" in the product name or logo.

### Gaps
- Google Antigravity / Gemini consumer terms for headless automation were not checked.
- OpenAI's Codex-specific service terms for ChatGPT-plan automation were not found beyond the auth page.

## 5. Licensing: implications of the proprietary LICENSE

### Takeaway
The repository is public but the LICENSE grants no rights without written permission, so each tester
needs a signed/written grant; a public release needs new terms (EULA or OSS licence) and a liability
posture that fits a tool that runs AI agents on customer code.

### Cited Findings
- "Nothing in this repository grants you a license. You may not use, run, copy, modify ... unless the
  Owner has given you permission in writing" (§1); Licensed Users may run it "for the purpose and period
  the Owner's written permission states" and may not share it (§2); each Licensed User is responsible for
  "their own accounts, their providers' terms, and any costs" (§3); public viewing grants no other right
  and course examiners may run it (§4); "as is", no liability "including charges made by AI providers"
  (§6) — [LICENSE](LICENSE).
- The plan already records: "Testers need written permission; a public release needs new terms"
  ([end-to-end-product.md, Audit "Licence"](docs/plans/end-to-end-product.md)) and "each tester gets" a
  written permission ([end-to-end-product.md:153](docs/plans/end-to-end-product.md)).

### Inferences
- The tester permission letter should state: named person, purpose (evaluation), period, machines,
  that it covers running on their employer's repositories only with the employer's consent,
  confidentiality of feedback, that the tester uses their own AI accounts under those providers' terms,
  and the no-warranty clause. Email acceptance is "written" in most jurisdictions, but this is not legal
  advice — **unverified**.
- A public repository with an all-rights-reserved licence still lets GitHub users view and fork under
  GitHub's own terms (the LICENSE §4 anticipates this); it does not let them run it. Contributions from
  outsiders would need a CLA.
- Third-party components keep their licences (§5); a release must ship notices for bundled code
  (Tauri/npm/Python deps) and must not bundle the AI CLIs themselves (Anthropic requires the unmodified
  binary installed as published).

### Gaps
- GitHub Terms of Service wording on public-repo viewing/forking was not fetched.
- No legal review; jurisdiction-specific questions (e-signature validity, liability caps) are open.

## 6. Minimum security bar: alpha for 3 developer testers vs public release

### Takeaway
For three trusted developers on their own machines, the bar is: honest consent, no credential leakage
to agents by default, approval that an agent cannot forge, gates that an agent cannot silently defeat,
and no subscription routing that breaks vendor terms. A public release additionally needs real
isolation for agent *and* gate execution, signed builds, pinned supply chain, a security policy, and
commercial terms.

### Cited Findings
- The plan already commits to: a first-run consent screen ("agents can run commands and install
  libraries on this computer"), Docker optional, "Fixed in code, even on auto: agents cannot edit the
  checks ... Handoff puts no secrets in prompts, and main changes only when the user approves"
  ([end-to-end-product.md:175-185, 356-358](docs/plans/end-to-end-product.md)); an unsigned Windows
  installer at first ([end-to-end-product.md:144-145](docs/plans/end-to-end-product.md)).
- Vendor guidance converges on isolation for unattended agents: Claude "Use virtual machines (VMs) to run
  scripts and make tool calls" and run the whole process in a sandbox runtime or dev container
  ([Claude Code security](https://code.claude.com/docs/en/security)); `bypassPermissions` only in isolated
  environments without internet ([permission modes](https://code.claude.com/docs/en/permission-modes));
  Codex: "Don't expose Codex execution in untrusted or public environments" ([Codex auth](https://learn.chatgpt.com/docs/auth)).

### Inferences
- **Alpha (3 developer testers) — must have before handing out:**
  1. Local API: token no longer served by unauthenticated `GET /`; POST requires a matching `Origin`;
     approve requires a human gesture the agent cannot script. (Gap 3.)
  2. Env allow-list for agent processes; no `JIRA_*`, `GH_*`, cloud or API-key vars unless the lane
     needs them. `GIT_TERMINAL_PROMPT=0`, no credential helper for agents. (Gaps 1, 4.)
  3. Keep Claude on `acceptEdits` (or `dontAsk`) with explicit allow rules for the project's test
     command for the alpha; if `auto` ships, ship deny rules + `blockReadsOutsideWorkingDirectories`.
     Fix or relabel the Antigravity allow-list. (Gaps 1, 8.)
  4. Gates run on a clean checkout of the committed tree with `python -I -B`, and the 4 known
     false-ready fixes plus the gitignored-file hole (T3) closed; extend `PROTECTED` to agent config and
     hook paths. (Gaps 5, 6.)
  5. Consent screen that says plainly: agents and checks run as you, can read your files, and the
     network is open; Docker mode does not cover checks yet. Correct `docs/DOCKER.md`.
  6. Jira: off by default for the alpha, or post only fixed short notes and trust only own-account
     `[factory]` comments; validate `resume_branch`. (Gap 7.)
  7. Ask testers to turn on branch protection for `main` on the repositories they use, and to use a
     throw-away clone or a non-sensitive repo first.
  8. Written permission letter per LICENSE, including employer consent for company repos and a note on
     consumer-plan data terms; one session per subscription by default; no OmniRoute with subscription
     OAuth.
  9. A `SECURITY.md` with a private contact and a kill switch (Stop now ends all agent process trees,
     Windows Job Object per bug 6).
- **Public release — additionally:**
  1. Real isolation by default for agent *and* checks/previews (container or VM per ticket; network
     egress allow-list to the model API and package registry; no host credential mounts), with a clear,
     enforced "no fallback to host" rule (the plan's "work waits; it never falls back").
  2. Signed installers and auto-update with signature checks; pinned, checksummed CLI and image
     installs; SBOM.
  3. Secret scanning of diffs before publish; output scrubbing before Jira/PR/prompt.
  4. Threat-model doc and an external security review or bug-bounty-lite; tests for each bypass in this
     list (the repo's pattern of turning audit findings into tests fits).
  5. Commercial terms / EULA, privacy notice (even with no telemetry), Anthropic Commercial Terms
     compliance and trademark-safe naming; API-key or Team/Enterprise path documented as the supported
     route for heavy automation.

### Gaps
- No measurement of how often the current agents actually attempt any of these bypasses; a small red-team
  run with a fake malicious ticket per threat (T1-T7) would turn these inferences into evidence.
