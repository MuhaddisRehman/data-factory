# Handoff engine reliability audit (code as of 2026-12-18, branch test/A1-regression-suite, uncommitted fix applied)

Method: read tools/factory/{engine,model,queues,routing,config}.py, tools/gate.py, factory.yaml,
app_ui/controller.py; ran the full suite; wrote throwaway probes reusing the `FalseReady` harness
(fake agents, real gates, no network). Probe files:
`/tmp/claude-1000/s/898411794354/scratchpad/probes/probe_holes.py`, `/tmp/claude-1000/s/898411794354/scratchpad/orphan.py`.
"CONFIRMED" = reproduced on this checkout. "SUSPECTED" = from reading code only.
All links are repo-relative paths; line numbers are from the current working tree.

## Trust boundaries: can an agent still reach "review" without real work after the half-applied fix?

### Takeaway
Yes. The 4 known holes are closed (all 13 existing FalseReady tests pass), but 4 NEW false-ready paths were
reproduced. They share one root cause: the gate checks the agent's mutable working directory, with code
resolved from that directory, while "ready" records the commit. Disk != commit, and code on disk != factory code.

### Cited Findings
- STRENGTH: protect now runs the factory's own `protect_violations` on `git diff base...HEAD` before the gate, so editing tools/gate.py, conftest.py, pytest.ini, ruff.toml is caught; all 13 FalseReady tests pass — [engine.py:780-787](tools/factory/engine.py), [model.py:26-44](tools/factory/model.py), [factory.yaml stack.protected](factory.yaml)
- CRITICAL, CONFIRMED (new hole 1, module shadowing): agent adds a root `pytest.py` that prints "1 passed" and exits 0, plus broken code. Outcome `review`. Cause: checks run `{python} -m pytest|ruff` with cwd = worktree, and `-m` puts cwd first on sys.path; `pytest.py` is not protected for impl tickets — [factory.yaml checks](factory.yaml), [gate.py:42-50 `_run(cwd=ROOT)`, ROOT = the worktree](tools/gate.py), probe `probe_pytest_shadow`
  - Same mechanism means the factory's own fix commands (`{python} -m ruff ... --fix`) execute agent-planted `ruff.py` BEFORE protect runs, on the host, with the factory's full environment (no `no_push_environment`) — [engine.py:634, 768-769](tools/factory/engine.py)
  - Fix: run every check and fix with `python -P` / `PYTHONSAFEPATH=1` (3.11+), run protect before fix commands, and treat any new top-level module named like a checker (pytest, ruff, _pytest, pluggy...) as protected.
- CRITICAL, CONFIRMED (new hole 2, ignored files): agent appends `conftest.py` to `.gitignore` (not protected) and writes a skip-all `conftest.py`. `git add -A` skips it, so the diff shows only `.gitignore`; pytest still loads it from disk. Outcome `review` with broken code — [engine.py:416-427 `_stage_work`](tools/factory/engine.py), [engine.py:782](tools/factory/engine.py), probe `probe_gitignore_hides_conftest`. Same effect via `.git/info/exclude` / `core.excludesFile` (SUSPECTED, not tried).
  - Fix: before the gate require `git status --porcelain --ignored -- . ':!.factory'` to be empty (except known caches), or `git clean -ffdx -e .factory`; best: gate a fresh detached checkout of the exact SHA.
- CRITICAL, CONFIRMED (new hole 3, skip-worktree): agent runs `git update-index --skip-worktree tools/gate.py`, then overwrites gate.py with `print('GATES PASSED')`. `git add -A` ignores it, the diff is clean, and the engine executes the worktree's gate.py. Outcome `review` — [engine.py:631 gate_command relative `tools/gate.py`](tools/factory/engine.py), [factory.yaml gate_command](factory.yaml), probe `probe_skip_worktree_gate`. Needs an agent that may run git (codex/claude Bash permitting); `assume-unchanged` is the same.
  - Fix: run the factory's own gate.py (absolute path from the Handoff install), never the worktree copy; reject `git ls-files -v` entries with lowercase/`S` flags.
- CRITICAL, CONFIRMED (new hole 4, TOCTOU disk vs commit): agent writes broken code and starts a detached child (`start_new_session=True`) that waits for the factory's commit, then writes the good version. The gate passes on disk; `ready_commit` holds the broken tree (`git show ready_commit:app/profiling.py` contains `return 0`). Outcome `review` — [engine.py:117-131 run_cmd kills the group only on exception](tools/factory/engine.py), [engine.py:853-854 ready_commit = branch tip read after the gate](tools/factory/engine.py), probe `probe_background_rewrite`
  - Fix: after every agent run, kill its whole process tree (cgroup / Job Object, not just pgid, because setsid escapes); record the SHA before the gate and verify `HEAD == sha` and a clean status after; gate a read-only export of that SHA.
- STRENGTH: approval pushes exactly `ready_commit` and refuses if the local branch tip moved — [engine.py:874-887](tools/factory/engine.py). It protects after-the-fact edits, but not hole 4 (the wrong SHA was recorded as "passed").
- HIGH, SUSPECTED: order in `_check_work` is fix commands, then `git commit` (runs the project's commit hook, which reads the worktree's `.pre-commit-config.yaml`), then protect. An agent-edited hook config runs on the host before protect rejects it. This repo has no hook installed, so not reproduced — [engine.py:768-787](tools/factory/engine.py)
- HIGH, inferred from hole 1: `isolation: docker` is undermined. The container sees only the worktree, but the host then runs agent-authored code (fix commands, gate, tests, conftest for tests tickets) with the user's environment and credentials. The container is removed only on start/timeout, not on halt or factory crash — [engine.py:220-233, 662-667](tools/factory/engine.py)
- MEDIUM: `no_push_environment` is explicitly advisory ("not an agent set on getting around it"); the agent inherits the full `os.environ` (tokens, SSH agent) — [engine.py:204-213, 109](tools/factory/engine.py)

### Inferences
- Root-cause fix that closes all 4 holes at once: after the agent's process tree is dead, commit, then
  `git worktree add --detach <check-dir> <sha>` (or `git archive`), run the factory-owned gate (absolute path,
  `python -P`, scrubbed env) there, and record that SHA as `ready_commit`. Protect then becomes a diff on the
  same SHA. Cost: one extra checkout per check (seconds for small repos), 0 tokens.
- Each hole should become a case in tools/tests/test_false_ready.py (they fit the existing harness unchanged).

### Gaps
- Did not test Windows behaviour of these holes, `.git/info/exclude`, or `.pth`/sitecustomize in site dirs.
- Did not run real CLIs, so whether each CLI's sandbox lets the agent run `git update-index` is unverified.

## State, concurrency and crash recovery

### Takeaway
The YAML path is mostly safe for one process (lock + atomic rename + flock'd dispatcher lock), but a kill -9
leaves agents running, Jira has no recovery at all, and dependencies on `done` can never be satisfied in YAML.

### Cited Findings
- STRENGTH: dispatcher lock uses flock / msvcrt, released by the OS on crash — [engine.py:179-201](tools/factory/engine.py); YAML writes go tmp + replace — [queues.py:73-76](tools/factory/queues.py); runs.jsonl reader skips torn lines — [engine.py:144-155](tools/factory/engine.py); claim is compare-and-set on `status == todo` under the lock — [queues.py:89-111](tools/factory/queues.py)
- HIGH, CONFIRMED: kill -9 of the dispatcher leaves the agent running (`start_new_session=True`, no parent-death signal). Probe: `run_cmd(['sleep', ...])` in a child, SIGKILL the child, the sleep is still alive. On restart `recover_abandoned` commits the worktree while the orphan may still write, and the next attempt does `worktree remove --force` under it — [engine.py:107-110](tools/factory/engine.py), [engine.py:926-958](tools/factory/engine.py), [engine.py:605-606](tools/factory/engine.py), probe `orphan.py`
  - Fix: write `{pgid, pid, path}` per session to `.factory/sessions/*.json`; recovery kills them first. Linux: `prctl(PR_SET_PDEATHSIG)` via preexec_fn or systemd-run/cgroup; Windows: Job Object with KILL_ON_JOB_CLOSE.
- HIGH, CONFIRMED by code (bug 3): `blockers` requires `depends_on` tickets to have status `done`; nothing in the YAML path ever writes `done` (approval only sets `published`). Dependent tickets wait forever. Only Jira maps a done category — [model.py:131-135](tools/factory/model.py), [controller.py:467-486](tools/factory/app_ui/controller.py), [queues.py:215-216](tools/factory/queues.py)
  - Fix: a dependency is met when the dep's `ready_commit` is an ancestor of `origin/<main>` (`git merge-base --is-ancestor`), checked each poll; optionally `published` for stacked work.
- HIGH: Jira mode skips `recover_abandoned` entirely, so a crash leaves tickets In Progress, claimed, forever — [engine.py:960-964](tools/factory/engine.py). Jira `release` is 3-6 separate REST calls (comment(s), "released", transition/labels); a crash between them leaves e.g. "released" posted but status still In Progress (claimed_by "" → never recovered, never picked) — [queues.py:318-337](tools/factory/queues.py). Jira `claim` is read-then-transition, not atomic; settled later by earliest-comment wins + jitter — [queues.py:303-311](tools/factory/queues.py), [engine.py:513-529](tools/factory/engine.py)
- MEDIUM: Jira search fetches `maxResults: 100` with no pagination; ticket 101+ is invisible and `depends_on` it reads as "unknown" — [queues.py:280-286](tools/factory/queues.py)
- LOW: Jira `update(note=...)` writes `key=value` tokens split on whitespace, so a note with spaces is garbled when read back — [queues.py:313-316](tools/factory/queues.py), [queues.py:190-199](tools/factory/queues.py), call at [engine.py:869](tools/factory/engine.py)
- MEDIUM: YAML lock steals a lock older than 10 s by mtime; check-then-unlink is not atomic (two waiters can both steal and both enter), and the lock is advisory, so a person saving tickets.yaml in an editor overwrites concurrent dispatcher writes (lost update). No fsync before rename — [queues.py:30, 39-65, 73-76](tools/factory/queues.py)
- MEDIUM: a second Handoff process that is not alone still runs all lanes; `reserved`, per-account `max_sessions` and cooldowns are per-process, so account caps can be exceeded and the same worker name hides who owns what — [engine.py:960-964](tools/factory/engine.py), [engine.py:274-283](tools/factory/engine.py)
- MEDIUM: crash after gates passed but before `release(review)` → recovery re-commits as "unfinished, X was cut off" (squashing the passed commit), and `_continue_work` treats CUT_OFF as needing an agent, so tokens are spent re-doing passed work — [engine.py:943](tools/factory/engine.py), [engine.py:749-753](tools/factory/engine.py)
- MEDIUM, SUSPECTED: `active_paths` is a plain set mutated by session threads while the halt thread copies it in a loop; "Set changed size during iteration" would silently kill the halt thread, leaving agents running — [engine.py:339-344, 583-587](tools/factory/engine.py)
- MEDIUM: a built impl waits for its tests ticket only while that ticket is todo/in_progress; if the tests ticket goes needs_human the impl stays `built` with no path to review — [model.py:181-185](tools/factory/model.py), [engine.py:847-852](tools/factory/engine.py)

### Inferences
- An explicit per-ticket state machine (allowed transitions, written once, with an attempt counter and
  `checked_sha`) would remove most of these: crash points become resumable states rather than guesses from
  commit subjects.

### Gaps
- Did not reproduce the lock-steal race or the halt-thread race (timing dependent).

## Git and worktree handling

### Takeaway
Careful about never losing the only copy of work, and non-main defaults are handled; but branches are
force-reset, nothing is ever garbage-collected, and submodules/dependency installs are not handled.

### Cited Findings
- STRENGTH: `find_main_branch` falls back setting → remote HEAD → master → current — [engine.py:158-176](tools/factory/engine.py); worktree kept when git could not save — [engine.py:724-725](tools/factory/engine.py); put-back attempts are replayed onto the new base with `merge-tree --write-tree`, falling back to the old base on conflict or old git (needs git ≥ 2.38; this machine has 2.56.1) — [engine.py:739-761](tools/factory/engine.py)
- MEDIUM, SUSPECTED: `git worktree add -B <branch>` force-resets the branch to the base whenever `resume_branch` is empty. The app's Retry sets it, but a person editing tickets.yaml (needs_human→todo, review→todo) gets the earlier commits orphaned (reflog only), despite the note "The work is saved on {branch}; a retry continues it" — [engine.py:608](tools/factory/engine.py), [engine.py:719-721](tools/factory/engine.py), [controller.py:444-455](tools/factory/app_ui/controller.py)
- MEDIUM: a persistent worktree failure (bad key characters, branch checked out elsewhere) releases to todo and is re-claimed every poll forever, with no attempt cap or backoff — [engine.py:608-613](tools/factory/engine.py), [engine.py:922-924](tools/factory/engine.py). Ticket keys go unsanitised into paths and branch names — [engine.py:576-578](tools/factory/engine.py), [model.py:91-92](tools/factory/model.py)
- MEDIUM: no `git worktree prune`, no deletion of `agent/*` branches after publish/merge, failed worktrees kept; one full checkout per concurrent session. Disk and ref growth are unbounded; large repos pay a full checkout per ticket (grep found no prune/branch -D in tools/factory) — [engine.py:605-608, 725, 956](tools/factory/engine.py)
- MEDIUM: submodules are not initialised in new worktrees and there is no per-worktree setup step (e.g. `npm ci`), so stacks that need installed dependencies fail every gate — [engine.py:608](tools/factory/engine.py)
- LOW: ready_commit read from `refs/heads/<branch>` after the gate, not the SHA that was checked (see hole 4) — [engine.py:853-854](tools/factory/engine.py)

### Gaps
- LFS and very large repositories were not exercised.

## Process control

### Takeaway
Timeouts kill the process group (Unix) or tree (Windows), but only on timeout/exception; normal exits leave
descendants, git calls cannot be halted, and setsid'd children escape group kills.

### Cited Findings
- STRENGTH: timeout/interrupt → SIGTERM then SIGKILL to the group; `taskkill /T /F` on Windows — [engine.py:81-90, 117-127](tools/factory/engine.py)
- HIGH, CONFIRMED (via hole 4): normal agent exit does not kill its process group; a detached child kept editing during the gate — [engine.py:117-131](tools/factory/engine.py)
- LOW: git/gh stay in the dispatcher's group and are not registered in `_running`, so Stop cannot end a hung fetch/push (300 s timeout); `GIT_TERMINAL_PROMPT` is not set — [engine.py:104-115, 390-391](tools/factory/engine.py)
- LOW: gate.py's own `subprocess.run(timeout=...)` kills only the direct child, not pytest's children — [gate.py:42-50](tools/gate.py)
- LOW, SUSPECTED: on Windows `shutil.which` resolves `.cmd` shims, so JSON arguments (agy `--settings`) pass through cmd.exe quoting — [engine.py:103](tools/factory/engine.py), [factory.yaml antigravity](factory.yaml)

## Coupling: what blocks "any project" (e.g. Next.js)

### Takeaway
The engine assumes the target repo contains Handoff's own `tools/` (gate + factory package), a Python
interpreter, AGENTS.md and Python config files. A Next.js repo cannot be driven without vendoring Handoff.

### Cited Findings
- HIGH: gate is `tools/gate.py` relative to the worktree, and gate.py imports `tools.factory.config/model` from its parent dir: the target repo must contain Handoff's tools/ — [factory.yaml gate_command](factory.yaml), [gate.py:23-27](tools/gate.py)
- HIGH (bug 14): `{python}` and literal `python` become `sys.executable` (Handoff's interpreter), so project checks run in Handoff's venv, not the project's — [engine.py:631-635](tools/factory/engine.py), [gate.py:53-54](tools/gate.py)
- MEDIUM: global `PROTECTED` hardcodes this repo's files (pyproject.toml, uv.lock, tools/*); a project with real code under `tools/` can never be edited by agents, and package.json / lockfiles / eslint, jest, vitest, tsconfig, next.config are unprotected unless the stack lists them — [model.py:13-23](tools/factory/model.py)
- MEDIUM: prompt hardcodes "Follow AGENTS.md" and "run: python tools/gate.py test" — [model.py:194, 210-212](tools/factory/model.py), [engine.py:74](tools/factory/engine.py)
- STRENGTH: checks, error markers, tests dir and protected list come from the `stack` block, which a personal file may not override; a Godot example exists — [config.py:38-46, 119-124](tools/factory/config.py), [docs/stacks/godot.yaml](docs/stacks/godot.yaml)

### Inferences
- Ship the gate inside Handoff (absolute path, run against the worktree as data), make `{python}` and other
  tools resolve per stack (`{project_python}`, `npm`), move `PROTECTED` into the stack profile, add a
  `setup:` step per worktree, and template the prompt per stack. This also fixes hole 3.

## Dependency semantics, tests tickets and routing

### Takeaway
Routing is code-decided but not reproducible, and it rewards "gates passed", so every false-ready hole also
trains the router to prefer whichever lane games the gate.

### Cited Findings
- HIGH: bug 3, see above — [model.py:134](tools/factory/model.py)
- MEDIUM: Thompson sampling uses an unseeded `random.Random()`, so the same queue and history can route differently on each run; the reward counts `review`/`built` (gates passed), never approval or merge — [engine.py:286](tools/factory/engine.py), [routing.py:27-29, 108-123](tools/factory/routing.py)
- LOW: each routing decision re-reads all of runs.jsonl under the global routing lock; the file grows forever — [engine.py:545-546, 556-568](tools/factory/engine.py)
- STRENGTH: routing is pure and unit-tested; retries that ran no agent (attempts 0) are excluded — [routing.py:67-85](tools/factory/routing.py)

### Inferences
- Seed the RNG from (ticket key, history length) and log the seed; feed back approve/reject and merge.

## Module size, cohesion and testability

### Takeaway
model.py and routing.py are pure and well tested; engine.py (986 lines, one ~45-method Dispatcher) mixes
scheduling, git workspace, process control, checking, publishing and recovery. The half-applied fix is not
ready to commit: it breaks 2 existing tests.

### Cited Findings
- Suite on this checkout: 256 tests, 2 failures: `test_approval...test_a_feature_and_its_tests_are_built_locally_and_sent_together` and `test_working_ais...test_one_ai_finishes_a_feature_and_its_tests_and_says_so`. In the approval case the fake tests agent writes `t.txt` at the repo root, which the new engine-side protect rejects (`needs_human` != `review`). Their fixtures assumed protect lived in a stubbed gate — [engine.py:782-787](tools/factory/engine.py), [tools/tests/test_approval.py](tools/tests/test_approval.py)
- STRENGTH: `runner` injection lets tests script git and agents without subprocesses — [engine.py:261-263](tools/factory/engine.py); model.py docstring "No I/O here, so every rule is unit-tested" — [model.py:1](tools/factory/model.py)
- Suggested split: `scheduler` (step/routing/reserve), `workspace` (worktree, stage, commit, continue), `checker` (snapshot + factory-owned gate, the fix for holes 1-4), `handoff` (release/publish), `recovery` (session files, orphan kill).

### Gaps
- Did not measure coverage; did not audit app_ui beyond retry/approve, or setup.py, usage.py, bench.py.
