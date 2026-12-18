# Testing, CI, delivery and maintainability audit (Handoff / data-factory)

Checkout: branch `test/A1-regression-suite` at `e905b99`, plus uncommitted changes to `factory.yaml`,
`tools/factory/{config,engine,model}.py` and `tools/gate.py`, and the new `tools/tests/test_false_ready.py`.
Audit date 2026-12-18. Read-only: all runs used temp dirs or `/tmp/claude-1000/s/898411794354/scratchpad`.
Sources are repository paths (`file:line`), command output (marked **[measured]**) or GitHub API/CLI
output. Anything marked **[estimate]** or **[inference]** is my judgement, not a measurement.

## Q1. Test suite: runtime, coverage, weakly tested modules

### Takeaway
The committed suite is green and quick (243 tests, about 52 s on Linux), and the factory's own product
code has **79% line coverage [measured]**. The core engine is well tested, but the working tree is
**red**: 2 of 256 tests fail. The untested areas are the CLI entry point, `doctor`, the Jira adapter,
the HTTP routes in `server.py` and the in-process half of `gate.py`. Coverage is not measured in CI.

### Cited Findings
- **[measured]** Working tree: `uv run python -m unittest discover -s tools/tests -t .` gave `Ran 256 tests in 54.221s`, `FAILED (failures=2)`, wall time 54.5 s. — command output, scratchpad `unittest.log`
- **[measured]** Clean `HEAD` (`git archive HEAD` extracted to the scratchpad): `Ran 243 tests in 51.603s`, `OK`. So the 2 failures come from the uncommitted work, not from committed code. — scratchpad `head_unittest.log`
- **[measured]** Failing tests: `test_approval.Approval.test_a_feature_and_its_tests_are_built_locally_and_sent_together` (`'needs_human' != 'review'`, tools/tests/test_approval.py:94) and `test_working_ais.WorkingAis.test_one_ai_finishes_a_feature_and_its_tests_and_says_so` (`['built','needs_human'] != ['built','review']`, tools/tests/test_working_ais.py:92).
- **Cause [measured]:** the uncommitted engine change runs `protect_violations` inside `_check_work` (git diff of tools/factory/engine.py, `+ changed = self._git(["diff", "--name-only", f"{base_ref}...HEAD"] ...)`). Both fixtures define a *tests* ticket that writes `t.txt` at the project root, outside `tests/` (tools/tests/test_working_ais.py:25-27; tools/tests/test_approval.py:14,94). A scratch probe (`probe_protect.py`) made the same scenario write `tests/test_t.py`, and it gave `['built', 'review']`. So the new rule is right and the old fixtures break it.
- **[measured]** Coverage run: `uv run --with coverage python -m coverage run --branch --source=tools,analytics,app -m unittest discover ...` with `COVERAGE_FILE` in the scratchpad; pyproject.toml and uv.lock were not changed. TOTAL with test files is 84%. **Product code only (tests excluded): 3222 statements, 671 missed, 79.2% line coverage.**
- Per module (statements / cover), from coverage output:
  - 100%: `config.py` (71), `routing.py` (76).
  - 90% or more: `usage.py` 98%, `model.py` 97%, `stream.py` 96%, `events.py` 96%, `drafting.py` 94%, `demo.py` 92%, `bench.py` 91%, `engine.py` 90% (723 statements, 60 missed), `analytics/stats.py` 95%.
  - `setup.py` 87%, `controller.py` 81% (55 missed; missed branches at 103-108, 165-181, 226-231).
  - **`queues.py` 68%**: lines 256-337 missed. That is most of `JiraQueue` (`_call`, `tickets`, `claim`, `update`, `release`; tools/factory/queues.py:255-337).
  - **`app_ui/server.py` 64%**: missed 229-263, 276-301, 313-359 (POST routes and SSE handling inside the 198-line `make_server`).
  - **`gate.py` 45%**: lines 94-135 missed (`gate_protect`, `main`). These run as a subprocess in the tests, so coverage cannot see them; the true figure is higher. The pure rule is now tested via `model.protect_violations`.
  - **0%:** `tools/factory/__main__.py` (175 statements; the `data-factory` CLI), `tools/doctor.py` (60), `analytics/dashboard.py` (64, Streamlit), `app/smoke.py` (9; it runs only through the gate subprocess).
- The test layout maps onto behaviour, not modules. The files are named by user-visible outcome (`test_saving_work.py`, `test_working_ais.py`, `test_false_ready.py`), and test names read as specs (for example `test_work_is_saved_when_git_has_no_name_or_email`, tools/tests/test_saving_work.py:102). — `grep def test_ tools/tests`
- The fakes are portable: `fake_tools.add_tool` writes a `.cmd` shim on Windows and a shebang script on POSIX. `path_with_only` builds a PATH with no real AI CLIs, so tests cannot call a real agent by accident (tools/tests/fake_tools.py:10-32).
- `tests/` (the pytest suite for the sample app) is one 5-line file, `tests/test_smoke.py`. `app/` holds only `smoke.py`. The "sample app" gate checks almost nothing. — `git ls-files '*.py' | xargs wc -l`
- Coverage is not part of CI: gates.yml runs plain `unittest` (.github/workflows/gates.yml:28-29), and pyproject.toml has no `[tool.coverage]` section.

### Inferences
- **Severity High:** the branch is red locally. Fix the two fixtures (write under `tests/`), or the next push will fail CI on both OSes.
- **Severity Medium:** the riskiest code without tests is `JiraQueue` (bug 7 lives there) and the `server.py` POST routes, which are the app's write surface (approve, stop, draft). `__main__.py` at 0% means the CLI that the README documents is never run by a test.
- Recommendation: add `coverage` as a dev dependency (approved). Then:
  - Add `[tool.coverage.run] branch=true, source=["tools","analytics"], omit=["tools/tests/*"]` and `parallel=true` plus `patch=["subprocess"]` (coverage 7.10+) or a `sitecustomize` hook, so the subprocess gate and engine are measured.
  - Set `fail_under` to about 78 now, then ratchet it up.
  - Upload the XML as a CI artifact. Per-module floors for `engine.py` and `model.py` (90 or more) matter more than the overall number.
- Add a smoke test per CLI subcommand (`data-factory --help`, `gate`, `demo`, `bench C --dry-run`) to cover `__main__.py` cheaply.

### Gaps
- Branch coverage per function was not broken out. Coverage of `desktop/` TypeScript (8 vitest files) and Rust (8 `#[test]` in 442 lines of `src-tauri/src`) was not measured.

## Q2. Bug to regression-test mapping (end-to-end-product.md bugs 1-14)

### Takeaway
Ten of the 14 audited bugs have a named regression test: 1, 2, 4, 5, 6, 8, 9, 10, 11, 12 and 13. Bug 2's test currently fails in the working tree. Bugs 3, 7 and 14 are still open and have no test. Bug 6 has no Windows-specific assertion. The mapping lives only in my table: no test names a bug number.

### Cited Findings
| Bug (docs/plans/end-to-end-product.md:333-379) | Status in doc | Regression test(s) |
|---|---|---|
| 1 commit fails with no git identity, shown ready | fixed | test_saving_work.py:102 `test_work_is_saved_when_git_has_no_name_or_email`, :107, :176 |
| 2 one AI: tests ticket never starts | fixed | test_working_ais.py:89 (**failing in the working tree**), :95, :102 |
| 3 dependent ticket never starts (YAML `done` never set) | open | **none.** test_rules.py:91 `test_dependency_must_be_merged` tests only the pure rule |
| 4 no commit / main not named `main` | fixed | test_working_ais.py:168, :223 |
| 5 stuck "in progress" after kill | fixed | test_working_ais.py:202, :208, :215 |
| 6 timeout leaves children running | fixed (Windows "not tried") | test_working_ais.py:174 `test_a_timeout_also_ends_what_the_agent_started` (runs on Windows CI too; engine.py:83-84 uses `taskkill /T /F`) |
| 7 Jira "put back" keeps `factory-needs-human` | open | **none.** `JiraQueue.release` (queues.py:318-337) is uncovered |
| 8 agent did nothing but `task.md` commit = ready | fixed | test_saving_work.py:113, :117, :126 |
| 9 agent self-commits marked failed | fixed | test_saving_work.py:131, :140 |
| 10 commit hook fails, work lost | fixed | test_saving_work.py:148, :155, :162, :168, :187 |
| 11 put back restarts from main | fixed | test_saving_work.py:223, :232, :241, :249, :257 |
| 12 Claude-only: easy tickets never start | fixed | test_working_ais.py:85 |
| 13 pushed before approval | fixed | test_approval.py:42-123 (11 tests, including :102 `test_an_agent_cannot_push_by_itself`) |
| 14 `{python}` = Handoff exe when packaged | open | **none.** No test sets `sys.frozen`. gate.py:53-54 `expand` still uses `sys.executable` |
- Follow-up fixes from 2026-12-17 (end-to-end-product.md:381-389) have tests: unknown cost not $0 (test_working_ais.py:227); crash lock (:215); full review pile (:236); not-installed or signed-out AI (:109, :115, :125, :161); Stop now (:182).
- No test found for "a refused GitHub choice stayed selected" (`grep refus tools/tests` hits only host/origin/lane refusals).
- `setup.stop_process` kills the process group only on POSIX (tools/factory/setup.py:316-318). The Windows children case for the setup installer has no test, as the plan says (end-to-end-product.md:309-310).
- The uncommitted `test_false_ready.py` adds 13 adversarial "not ready" tests. They cover: agent only says done; breaks a test; lint or smoke failure; deletes or rewrites a test; conftest that skips everything; pytest or ruff settings that collect or ignore everything; editing the factory settings; replacing the gate; self-committed forbidden edit (tools/tests/test_false_ready.py:136-188). All 13 pass against the WIP engine **[measured]**: only the 2 tests above failed.

### Inferences
- **Severity Medium:** milestone P2 says "Each bug gets a test" (end-to-end-product.md:470-471). That is not checkable today, because tests do not carry bug IDs. Recommendation: put a `# Regression: bug N` comment or a `Bug<N>` test-class name on each, and add a 10-line meta-test or CI grep that fails when a bug row marked "Fixed" has no tagged test.
- **Severity High for P5 (Windows testers):** bug 14 breaks every check in the packaged app. Add a test that patches `sys.frozen`/`sys.executable` and asserts `{python}` resolves to the project's interpreter.

### Gaps
- I did not check whether each test fails on the pre-fix code (that would need a mutation or revert run per bug). The table maps intent, not proven sensitivity.

## Q3. Flakiness risks

### Takeaway
The suite was stable in the 3 local runs I made and in CI. Most waits poll a condition against a deadline rather than sleep for a fixed time. There are 2 fixed-time or wall-clock assumptions, and Windows runs about 5.7 times slower, so the margins shrink there.

### Cited Findings
- Poll with deadline (good pattern): `wait_until` with `WAIT_SECONDS = 20` and 20 ms polls (tools/tests/test_working_ais.py:23,30-34); test_setup.py:87-89 (20 s); test_engine_service.py:186-187 (`WAIT_SECONDS = 5`); test_app.py:185-204 (90 s, 0.2-0.3 s polls).
- Fixed sleep as synchronisation: `time.sleep(0.2)  # long enough for the other sessions to claim their own` (tools/tests/test_sessions.py:178), inside `test_run_once_starts_every_session`.
- Wall-clock assertion: `self.assertLess(time.monotonic() - started, 5)` after a stale lock (tools/tests/test_working_ais.py:217-220).
- Threads: 8 racing claimers on the YAML queue lock (test_rules.py:144); `threading.Barrier(2, timeout=WAIT_SECONDS=10)` (test_sessions.py:119-134); daemon `serve_forever` HTTP servers (test_app.py:137; test_engine_service.py:132).
- Ports bind to port 0 (`server.server_address[1]`, test_app.py:136; test_engine_service.py:131), so there are no fixed-port collisions.
- **[measured]** Resource leaks: the unittest output shows `ResourceWarning: unclosed file <_io.BufferedWriter name=4>` and `<_io.BufferedReader name=5>`, twice. These are subprocess pipes not closed, and on Windows they can hold locks during `rmtree`. — scratchpad `unittest.log`
- **[measured]** Windows CI step "Factory tests" took 5 m 16 s (10:20:03 to 10:25:19), against 55 s on ubuntu, in run 50030104071 — `gh api .../runs/50030104071/jobs`
- The first gates run on this PR (2026-12-17T10:08) failed and the second passed after commit `e905b99 test(factory): fix two tests that assumed linux`. Windows CI is catching portability bugs. — `gh run list --workflow gates.yml`
- Filesystem: tests use `tempfile.mkdtemp` plus `shutil.rmtree(..., ignore_errors=True)` (for example test_false_ready.py:88,103). `ignore_errors` hides Windows file-lock failures instead of flaking, but leaks temp dirs. The only OS skip is the Linux menu entry (test_setup.py:203).

### Inferences
- **Severity Low-Medium:**
  - Replace the 0.2 s sleep with a `Barrier`/`Event` that waits until N sessions have claimed.
  - Raise the 5 s stale-lock bound or make it relative to the lock-stale constant. On a slow Windows runner, 5 s is a few git calls.
  - Fix the unclosed pipes (`with Popen(...)` or explicit `.stdout.close()`).
  - Run the suite with `-W error::ResourceWarning` in CI.
- Add `--durations`-style timing: unittest has none built in, so switch the runner to pytest (already a dev dependency) for `--durations=20` and `pytest-rerunfailures`-free flake detection. Alternatively, a nightly `for i in 1..20` loop on windows-latest gives a real flake-rate number.

### Gaps
- No repeated-run flake statistics exist. I ran the suite 3 times locally (1 clean HEAD, 2 working tree) and saw no non-deterministic failures, which is too few runs to give a rate.

## Q4. CI design, macOS timeouts, protection, secrets, release, signing

### Takeaway
CI is sound for the core: there is a ubuntu and windows matrix, `uv sync --locked`, the same gate locally and in CI, and the protect gate with full history. Five things are missing for a product:
- The factory's own code is not linted.
- There is no coverage gate.
- Branch protection is unavailable on this plan.
- There is no secret scanning.
- There is no release, signing or updater pipeline.

The macOS failures are a GitHub runner-capacity problem, not a code problem.

### Cited Findings
- **macOS root cause [measured]:** check-run annotations for job 154225362136 say *"The job was not acquired by Runner of type hosted even after multiple attempts"* and *"Due to capacity constraints, jobs targeting macOS arm64 runners may experience longer queue times."* All 3 macOS jobs have `runner_name: ""`, `steps: 0` and `conclusion: cancelled`, from 10:19:45 to 10:34:46 (15 min). — `gh api repos/.../check-runs/154225362136/annotations`; `.../actions/runs/50030104137/jobs`
- In the previous run (50028101558), the macOS engine-packaging jobs **succeeded** after queueing about 10 min (created 10:08:46, started 10:18:49), while `shell (macos-latest)` was cancelled the same way. So the cause is intermittent runner capacity.
- `gates.yml`:
  - Matrix `[ubuntu-latest, windows-latest]`, `fail-fast: false`, `timeout-minutes: 25`.
  - `fetch-depth: 0` "the protect gate reads every commit since origin/main".
  - `uv sync --locked`, then the unittest suite, then `uv run data-factory gate all` (.github/workflows/gates.yml:15-31).
  - It has no `concurrency:` group and no uv cache (`setup-uv` `enable-cache` is not set).
- `desktop.yml`:
  - No `timeout-minutes` on any job (default 360 min).
  - `uv sync` **without `--locked`** (lines 18, 89).
  - Action versions differ from gates.yml (`checkout@v4` / `setup-uv@v6` against `checkout@v7` / `setup-uv@v10.4.2`).
  - The `engine-tests` job re-runs 2 test modules that gates.yml already runs (desktop.yml:13-19).
  - Packaged engines are not uploaded (no `upload-artifact`).
  - Defender scan result handling relies on pwsh's implicit `$LASTEXITCODE` (desktop.yml:113-118).
  - Rust caching exists (`Swatinem/rust-cache@v2`), and pnpm caching via setup-node.
- **The gate does not lint the factory [measured]:**
  - factory.yaml:18-27 lint and format checks run on `app tests` only.
  - `uv run ruff check tools analytics` gives `Found 330 errors` (320 E501, 3 I001, 2 UP035, 2 B905, 1 UP017, 1 UP037, 1 B904).
  - `ruff format --check tools analytics` gives `29 files would be reformatted, 14 files already formatted`.
- No type checker (mypy or pyright) is configured anywhere (pyproject.toml `[dependency-groups].dev` = pre-commit, pytest, ruff).
- Protect gate:
  - `gate_protect` checks every commit since `--base origin/main` by its own kind (trailer `Agent-Kind:`, otherwise the agent branch name), and fails closed on agent branches when history is unreadable (tools/gate.py:91-114).
  - Human branches skip the agent rules by design (gate.py:83-88).
  - The uncommitted WIP moves the pure rule into `model.protect_violations` and also runs it inside the engine before the gate, from the factory's own code, "never the copy's" (git diff of engine.py and model.py).
- **Branch protection [measured]:** `gh api .../branches/main/protection` returned `403 "Upgrade to GitHub Pro or make this repository public to enable this feature."` The repo is `private`, and `security_and_analysis: null`. So no check is *required* before merge, and GitHub secret scanning and push protection are not available on this plan.
- No secret scanner runs in pre-commit (.pre-commit-config.yaml has only `python tools/gate.py all`) or in CI. `lanes.local.yaml` is git-ignored (.gitignore:6, confirmed by `git check-ignore`).
- Release:
  - `gh release list` returned nothing.
  - There is no release or tag workflow.
  - `desktop/src-tauri/tauri.conf.json` has `"version": "0.1.0"` and `"identifier": "app.workshop.desktop"`, with no signing or updater keys (grep found none).
  - The plan schedules signing for P9 (end-to-end-product.md: "P9 Public release. Installers for the remaining systems, signing...").
- `desktop.yml` and `gates.yml` have only run on PR branches (`gh run list`: 3 gates runs, 2 desktop runs, all on `chore/engine-ci` or `fix/A1-false-ready`). `git log main -- .github/workflows/desktop.yml` is empty, so neither workflow is on `main` yet.

### Inferences
- **Severity High (P5 blocker):** Windows testers will get an unsigned PyInstaller and Tauri build. SmartScreen will warn, and Defender heuristics may flag a onefile PyInstaller. Plan an Authenticode certificate (OV, or Azure Trusted Signing) and a tag-triggered `release.yml` that builds the Windows installer, signs it, attaches it to a GitHub Release and produces a Tauri updater manifest *before* P5, not at P9.
- **Severity Medium:** macOS is not a tester platform.
  - Move macOS jobs to `workflow_dispatch` or a nightly `schedule`, or add `continue-on-error: true` with `timeout-minutes`, so PRs are not red for capacity reasons.
  - Use `macos-15` explicitly, or the Intel `macos-13`, if arm64 capacity stays short.
  - Add `concurrency: {group: ${{ github.workflow }}-${{ github.ref }}, cancel-in-progress: true}` to both workflows.
- **Severity Medium:**
  - Add a second gate profile, or a CI step, for `ruff check tools analytics` and `ruff format --check tools analytics`. Fix the 330 findings once (most are E501 line length and need `ruff format` plus a few manual wraps).
  - Consider `ANN` and `S` (bandit: eval/exec, subprocess shell) rule sets.
  - Add `gitleaks` (or `trufflehog`) to pre-commit and CI. This matters doubly because the plan itself says "Agents may save a secret by accident" (end-to-end-product.md:401-402).
- Without branch protection, "required checks" are a discipline. Options: make the repo public at release, buy GitHub Pro for a few dollars a month, or use a rulesets-based workaround if the plan allows it. Until then, never merge with red CI. The `/ship` flow should check `gh pr checks`.
- `uv sync` without `--locked` in desktop.yml can resolve differently from the lockfile. Make it `--locked` everywhere.

### Gaps
- The Actions billing or minutes state could not be read (`gh` token lacks the `user` scope), so a quota contribution to the macOS cancellations cannot be ruled out. The annotation points to capacity.

## Q5. Docs vs code drift; AGENTS.md rules vs enforcement

### Takeaway
The docs are unusually honest (pilots are labelled n=1, open bugs are marked), but several status lines are stale, and most AGENTS.md style rules have no automated enforcement.

### Cited Findings
- docs/plans/plan.md:57-62 "Resume here" item 1 says "Run the gates in CI on every pull request (`.github/workflows/gates.yml`)". This is already done: commit `4e31e0d chore(ci): run factory tests and gates on every pull request`, and gates.yml exists.
- docs/plans/plan.md:22-34 status table: "Handoff, the local web app | Done". Meanwhile end-to-end-product.md lists P2-P10 as open (lines 466-494). plan.md is the CS591 view and end-to-end-product.md is the product view, and neither links its status to the other.
- end-to-end-product.md:307 says "The factory tests run only on Linux in CI". That is stale since commit `8d20104 test(factory): run the factory tests on windows too` (gates.yml:18 has windows-latest).
- README is titled `# data-factory` (README.md:1), and pyproject `name = "data-factory"` describes "Delegates coding tickets..." (pyproject.toml:2-4). The product name "Handoff" appears in plans and the app, not in the README title or the package name.
- README test instructions match reality: `uv run python -m unittest discover -s tools/tests -t .` and `uv run data-factory gate all` (README.md:221-226).
- AGENTS.md rules and their enforcement (AGENTS.md, "Hard rules" and "Python style"):
  - "Never edit tests on impl" and "Never edit tools/, .github/, AGENTS.md…": **enforced** by the protect gate (tools/gate.py:91-114; model.py `PROTECTED`) and now also by the engine (WIP).
  - "Never eval or exec text from a model": **not enforced** by a linter (ruff `select = ["E","F","I","B","UP","SIM"]`, pyproject.toml; no `S307`/`S102`). A grep of `tools analytics app` found no `eval(`/`exec(` outside tests **[measured]**.
  - "Type hints on every function signature", "`from __future__ import annotations`" and "no magic numbers": **not enforced** (no `ANN`, `FA` or `PLR2004` rules; no type checker).
  - "Tests never call the network": **not enforced** (no socket-blocking plugin). Tests bind localhost servers, which is fine, but nothing would stop a test calling out.
  - "Never commit secrets…": **not enforced** (no scanner; see Q4).
  - "ruff decides formatting (line length 100)": enforced only for `app/` and `tests/`. The factory's own code has 320 E501 violations and 29 unformatted files **[measured]**.

### Inferences
- **Severity Low-Medium:** stale "Resume here" items mislead a fresh session or agent (the `pickup` skill reads them). Make "Resume here" generated from, or linked to, the end-to-end-product.md milestone checklist, and delete completed items.
- Each AGENTS.md rule should name the check that enforces it, or say "reviewed by hand".

### Gaps
- I did not audit docs/DOCKER.md, docs/TEAM.md or the desktop docs for drift.

## Q6. Experiment validity (A/B/C bench, hidden tests, cost accounting)

### Takeaway
The pipeline is carefully built: hidden tests are written first, agents never see them, the same goal is used for all conditions, dry-run rows are kept separate, and costs are marked reported or estimated. The *result*, however, is not defensible as evidence. It is n=1 per condition, all conditions hit the 9/9 ceiling, and the headline "second vendor cut cost by 46%" depends almost entirely on an assumed Codex list price that makes Codex's share about 0.5% of condition C's cost.

### Cited Findings
- **[measured]** data/bench/results.jsonl has exactly 3 rows, one per condition, all on 2026-12-12 within about 3 minutes (09:04:01, 09:04:52, 09:05:59 UTC), all `hidden_passed: 9, hidden_total: 9` and `gate_failures: 0`.
- Costs: A $0.577, B $1.803, C $0.976 (results.jsonl).
- C's Codex tokens: input 22,863, cached 178,048, output 1,380. With the factory.yaml prices `{input: 0.10, cached_input: 0.01, cache_write: 0.125, output: 0.50}` per 1M (factory.yaml:97-99), the Codex part is **$0.0048** **[measured, recomputed]**. So **99.5% of C's $0.976 is Claude's reported cost**. The B to C saving comes from Claude doing 2 of 4 tickets instead of 4, with the other 2 priced at almost nothing.
- README frames this as "Giving half the tickets to a second vendor cut that cost by about 46% (B vs C)", with the caveats "n = 1 per condition" and "Cost is a list-price equivalent, not a bill" (README.md:241-253). Claude's cost is CLI-`reported`, while Codex's is `estimated` (tools/factory/usage.py:179-206; README.md:250-252). The two cost sources are compared directly.
- Hidden tests: 9 tests over 2 functions, `count_missing` and `numeric_summary` (bench/hidden_tests/test_hidden.py:10-53). The goal is "two library functions and their tests" (README.md:230). This is a ceiling-prone, very easy task.
- Judge design: hidden tests are copied in only after the work, results come from junit XML, and an import error counts as all-fail (tools/factory/bench.py:163-178). Agents are kept away from the judge, as tested by `test_agents_never_see_the_judge_or_the_answers` (tools/tests/test_bench.py:40).
- Models are pinned per condition (`BENCH_MODELS`, bench.py:47-52), and Codex's model is backfilled from the pin because Codex prints none (bench.py:127-129). The model name is asserted, not observed.
- Analytics: Beta(1,1) posterior pass rate `(passes+1)/(runs+2)` and expected cost per success (analytics/stats.py:84-117; README.md:255-258). These have unit tests (tools/tests/test_analytics.py:33-110). `dashboard.py` has 0% coverage.
- plan.md:50-52 already states "The experiment has one run per condition. It is a pilot, not proof."

### Inferences
- **Severity High for the CS591 claim** if it is presented as a finding. It is acceptable only as a pipeline demonstration plus pilot.
- What not to claim: any ranking of A, B and C, or any "vendor mixing saves X%".
- What can be claimed: the measurement pipeline works end to end. Splitting into fresh sessions re-reads context (cached tokens 237K in A, 711K in B) is a mechanism-level observation from one run.
- **Minimum credible benchmark [inference]:**
  1. **Tasks:** 6-10 tickets-sets of varied difficulty. At least half should make a single session fail sometimes, for example multi-file changes or edge-case-heavy specs, to escape the 9/9 ceiling. Grow the hidden tests and validate them by mutation testing (each must kill seeded faults).
  2. **Repeats:** at least 5 runs per condition per task (k=5 × 3 conditions × 6 tasks = 90 runs). Randomise condition order, interleave conditions in time to spread model drift and rate-limit state, and record the CLI versions.
  3. **Outcomes, pre-registered:** hidden-test pass rate (binary "all pass" plus fraction), cost per *correct* result, wall time, and false-"ready" count (the product's own reliability metric, end-to-end-product.md:89).
  4. **Analysis:** paired by task. Report per-condition means with bootstrap 95% CIs, and use a paired Wilcoxon test or a mixed-effects or logistic model with a task random effect. Report effect sizes, not p-values alone.
  5. **Cost validity:** report tokens per vendor *and* cost under 2-3 price scenarios (list price, an equal-price counterfactual, subscription-quota share), so the vendor-mix conclusion is shown not to be a pricing artefact. Keep `reported` and `estimated` in separate columns.
  6. Log failures as data: limit hits, timeouts and gate failures are outcomes, not dropped rows.
- The cost of this is real subscription usage. A dry-run sim cannot answer the question, but it can validate the analysis code first.

### Gaps
- I did not verify the gpt-6-luna prices against the vendor page (factory.yaml:97 cites developers.openai.com, checked 2026-12-12). The per-run ticket rows in `data/bench/runs/*.jsonl` were not analysed line by line.

## Q7. Bus factor and maintainability (one maintainer)

### Takeaway
The code base is small: about 3.2K product statements, and 8.5K Python lines including tests. It is plain-Python with good naming, and the core logic is pure and unit-tested. Three functions are complexity hotspots, and the bus factor is 1, with most code co-written by an AI.

### Cited Findings
- **[measured]** Module sizes (lines): engine.py 986, controller.py 592, setup.py 556, server.py 359, queues.py 343, __main__.py 247, model.py 236, bench.py 232. All tracked Python totals 8,528 lines. The desktop app adds about 4.8K TS/Rust lines. — `git ls-files | xargs wc -l`
- **[measured]** Complexity (`ruff --select C901,PLR0912,PLR0915`, max-complexity 12):
  - `app_ui/server.py:72 make_server`: complexity 35, 198 lines.
  - `engine.py:589 Dispatcher._process`: complexity 25, 26 branches, 113 statements, 144 lines.
  - `__main__.py:171 main`: 59 statements.
  - Other long functions: `doctor.main` 65 lines, `controller._draft` 55, `controller.lanes_view` 51, `engine._hand_off` 44.
- Pure rules are kept separate from I/O ("Tickets and the pure scheduling rules. No I/O here, so every rule is unit-tested", tools/factory/model.py:1), giving model.py 97% coverage.
- Naming follows the full-word style (for example `is_ready_to_check`, `stack_protected`, `needs_agent`).
- **[measured]** `git log` authors: 44 commits, all by MuhaddisRehman. 11 carry a `Co-Authored-By: Claude Opus 5.5` trailer. plan.md:36 says "Most of the code was written with Claude Code, working from these plans."
- 8 local branches exist (including stale `agent/*` and `feat/*` branches), and `main` does not contain the CI workflows yet (Q4).

### Inferences
- **Severity Medium:** `_process` (the ticket lifecycle: claim, worktree, agent, commit, protect, gates, retry, hand-off) is where every P2 bug lived. Split it into explicit phase functions or a small state machine (claim, prepare, attempt, check, decide, hand off), each unit-tested. Do the same for `make_server`: a route table instead of one 198-line closure.
- Do this while coverage is high (engine 90%). The suite is a safety net for exactly this refactor.
- Bus-factor mitigations that fit one person:
  - Keep ADR-style decisions in the plans (already partly done in "Decisions made").
  - Add a `CONTRIBUTING`/runbook section for release, signing and CI secrets.
  - Make sure tests encode the bug history (Q2 tagging), so an AI assistant or a future collaborator can change code safely.
- Merge `fix/A1-false-ready` (PR #2) once macOS is made non-blocking. The longer CI lives only on PR branches, the longer `main` runs without CI.

### Gaps
- No cyclomatic metrics for TypeScript or Rust. No churn-by-file analysis (`git log --stat`) was done to cross-check hotspots against change frequency.
