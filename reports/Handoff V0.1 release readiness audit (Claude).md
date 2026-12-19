# Handoff V0.1 release readiness audit (Claude)

| Audit detail | Value |
| --- | --- |
| Author | Claude Code (Anthropic) |
| Model | Claude Opus 5.5 (`claude-opus-5-5`) |
| Reasoning effort setting | Not exposed in this session |
| Review scope | Handoff browser app and Data Factory engine: worktree creation, agent run, verification, evidence display, approval, application to the target branch, recovery |
| Date | 2026-12-19 |
| Repository revision | main at `d2f0260091f164f7979d2d6d81a60cfe709a8c8a` |
| Method | Code trace from the entry point, plus probes against the real `Dispatcher`. No tracked files edited, no commits, no live provider credentials |

## NO-GO for V0.1

The verification core is strong. It checks the exact commit the factory made, in a clean copy, and
refuses to send a branch that moved after its checks. Three things block release, all reproduced
against the real `Dispatcher`:

- **Nothing applies the work to the target branch.** In the default setup there is not even an
  Approve button.
- **A project with no checks gets "Ready" for any change.**
- **Renaming a test file gets past the protected-files check.**

Previous audits and the project summary were treated as hypotheses, not evidence.

## What was run

| Run | Result |
| --- | --- |
| `uv run python -m unittest discover -s tools/tests -t .` | 273 tests, OK |
| `uv run python tools/gate.py all` | lint, format, test, smoke and protect all pass |
| `uv run python -m unittest tools.tests.test_false_ready -v` | 17/17 OK |
| Probe script (scratchpad, not committed) reusing `FalseReady`'s throwaway repo with a scripted fake agent, no network | All 5 probes reproduced. Their assertions pass when the bug is present, so they are not regression tests as written |

Probes:

| Probe | Setup | Observed |
| --- | --- | --- |
| P1 | Impl ticket breaks `count_rows` and moves `tests/test_profiling.py` to `docs/old_profiling_test.txt` | **review**. Protect diff saw only `['app/profiling.py', 'docs/old_profiling_test.txt']` |
| P1 control | Same broken code, test file deleted outright | needs_human, protect message |
| P2 | Contract with `checks: []`; agent writes `"this is not python at all"` into `app/profiling.py` | **review**, note "Ready. Nothing has left this computer." |
| P3 | Check program does not exist | needs_human, `command not found` (fails safe) |
| P4 | Check sleeps 5 s with `timeout: 1` | needs_human, `timed out after 1s` (fails safe) |
| P5 | Bare local remote; ticket reaches review; main then gains a test the approved code fails; fresh `Controller.approve` | **Pushed** `agent/claude/DF-1-impl` with no re-check |

## One ticket, end to end

This is the generic path. Only the contract in `factory.yaml` (ruff, pytest, `app.smoke`), the
simulated lanes and the tickets are specific to the CSV profiling demo.

1. `data-factory app` starts `cmd_app` (`tools/factory/__main__.py:120`), then `Controller.start`,
   then `Dispatcher.run`.
2. `step` claims a ticket and `_process` runs `git worktree add -B agent/<lane>/<KEY>-<kind>` from
   main, or from the branch it continues (`tools/factory/engine.py:610`).
3. The lane CLI runs with `git push` disabled (`engine.py:668`, `engine.py:206-215`).
4. `_check_work` runs the `fix` commands, stages, and the factory makes one commit. It then runs the
   protect check on `diff --name-only base...HEAD` (`engine.py:781`). Finally `_run_checks_on`
   checks out exactly that commit in a detached `-check` worktree and runs the contract from
   Handoff's own process (`engine.py:797-813`).
5. On a pass, `_hand_off` stores `ready_commit` and sets the status to review with the note "Ready.
   Nothing has left this computer" (`engine.py:874-887`).
6. The card shows that note and nothing else (`tools/factory/app_ui/web/app.js:429-434`).
7. Approve is only offered when a git remote exists (`tools/factory/app_ui/controller.py:458-465`).
   It calls `publish`, which pushes `ready_commit` and opens a PR (`engine.py:896-922`). The merge
   happens on GitHub, outside Handoff.

## 1. Exact revision

- **What gets tested:** the factory's own commit, in a clean detached checkout
  (`engine.py:787-811`). Ignored, skip-worktree and rewritten-later files cannot change the result;
  the existing tests cover this.
- **What the user sees:** no revision at all. `ready_commit` reaches the board JSON, but neither the
  web UI nor the desktop app renders it.
- **What gets approved and sent:** `ready_commit`, and only if the local branch tip still equals it
  (`engine.py:902-904`, tested at `tools/tests/test_approval.py:59`).
- **Retry and handoff:** every new attempt makes a new commit and re-runs the checks. A retried
  ticket is re-staged on the newest main before re-checking (`engine.py:753-760`).
- **Restart between verification and approval:** safe. `ready_commit` is saved in `tickets.yaml`,
  and approve builds a fresh `Dispatcher`; P5 used a fresh `Controller` and it worked.
- **What is not covered:** if main moves after verification, nothing notices (P5). The contract in
  force at check time is not recorded either.
- **Where re-verification is needed:** at apply time, on the merge of `ready_commit` with the
  current main.
- **Minor:** `ready_commit = checked or tip` (`engine.py:876`) quietly falls back to an unchecked
  tip. No path reaching it was found today.

## 2. Independent checks

| Case | What happens |
| --- | --- |
| Checks list missing or empty | **Passes** (Finding 2) |
| Check program cannot start | Fails safe: exit 127, ticket goes to needs_human (P3) |
| Check times out | Fails safe: exit 124 (P4); default is 300 s per check |
| Every test skipped | Blocked: the conftest and pytest settings files are protected |

**Governance:** the contract is read from the main checkout's `factory.yaml` when the dispatcher
starts (`engine.py:271`), and `lanes.local.yaml` cannot override it
(`tools/factory/config.py:132-134`). The agent's commit cannot change it. The one hole is renames
(Finding 3).

**Side note (Confirmed):** checks inherit Handoff's whole environment. With `PYTHONPATH=.` set, the
repo's own `test_a_module_that_shadows_pytest_is_not_ready` fails: a relative path resolves inside
the clean copy, so a fake `pytest.py` comes back. Low priority; fix by clearing `PYTHONPATH` for
checks.

**UI:** it cannot tell agent claims, automated evidence, unchecked criteria and human review apart
(Finding 4).

## 3. Approval and recovery

- **What changes the target:** nothing inside Handoff. In GitHub mode, approval means push plus PR,
  guarded by `_can_approve`, the `sending` lock and the tip check. The agent's push block says in
  its own docstring that it "stops a well-meant push, not an agent set on getting around it"
  (`engine.py:209`).
- **Rejection:** there is none (Finding 5).
- **Cancellation:** Stop and "Stop now" save the work and put the ticket back in the queue. This
  works.
- **Merge conflict:** Handoff never merges into main. If a retried ticket cannot be moved onto the
  newest main cleanly, it silently stays on its old base (`engine.py:756-758`). Inferred.
- **Not implemented or not connected:**
  - Local-only mode has no approve or apply at all. It is the default
    (`tools/factory/setup.py:43`, `controller.py:167`), it is what this machine's
    `lanes.local.yaml` uses, and it is by design (`tools/tests/test_approval.py:80`).
  - The desktop app lists review tickets with no actions (`desktop/src/panels/needs-you.tsx:42-46`).
  - Without `gh`, `published` holds only the branch name. The card then says "open its pull request
    on GitHub", but no PR was opened.
  - The demo almost certainly has no remote, so it ends at "Ready". Inferred; not confirmed.

## Findings, ranked by release impact

### 1. Approval never applies work to the target, and nothing re-checks against the current target

**Severity:** Blocker. **Label:** Confirmed.

- **What the user sees:** in the default setup there is no Approve button, and finished work sits on
  `agent/*` branches until someone merges it in a terminal. In GitHub mode, Approve sends code that
  was checked against an old main.
- **Evidence:** `controller.py:458-465`, `setup.py:43`, `controller.py:167`, `engine.py:896-909`.
- **Observed:** P5 approved after main moved, and the push went through (`'agent/claude/DF-1-impl'`).
- **Smallest fix:** an `apply(key)` action.
  1. In a temporary worktree at current main, run `git merge --no-ff <ready_commit>`.
  2. Run `_run_checks_on` against the merge commit.
  3. Only if that passes, run `git update-ref refs/heads/main <merge> <old_main>`, which refuses if
     main moved meanwhile.
  4. A conflict or failed check sends the ticket to needs_human with the report. GitHub mode can run
     the same re-check before pushing.
- **Regression test:** (a) Clean case: after apply, main equals a merge commit whose checks passed.
  (b) Move main with a test the work fails: apply refuses and main's SHA is unchanged. (c) A
  conflicting main: the ticket goes to needs_human and main is unchanged.

### 2. An empty or missing `checks` list counts as passing

**Severity:** Blocker for any project other than the demo. **Label:** Confirmed.

- **What the user sees:** "Ready" for any change in any project without a `contract.checks` block,
  which is the default contract (`config.py:105`).
- **Evidence:** `tools/factory/checks.py:68-70`, where `all([])` is `True`.
- **Observed:** P2. An agent wrote `"this is not python at all"` into `app/profiling.py`, and the
  ticket went to review with the note "Ready. Nothing has left this computer."
- **Smallest fix:** in `project_contract`, raise `ContractError` when `checks` is empty. The
  dispatcher, and so Start, then fails with a clear message.
- **Regression test:** with `checks: []`, `step()` returns something other than `"review"`, or
  `Controller.start` raises a message naming the missing checks.

### 3. Renaming a protected file gets past the protect check

**Severity:** High. **Label:** Confirmed.

- **What the user sees:** an implementation ticket can move a test out of `tests/` and break the code
  it covered, or a tests ticket can delete source code by moving it into `tests/`, and the ticket
  still reaches review.
- **Evidence:** `engine.py:781`. With rename detection, `git diff --name-only` lists only the new
  path.
- **Observed:** P1. Broken `count_rows`, with `tests/test_profiling.py` moved to
  `docs/old_profiling_test.txt`, went to review. The protect check saw only
  `['app/profiling.py', 'docs/old_profiling_test.txt']`. A plain delete is still caught.
- **Smallest fix:** add `--no-renames` to that diff.
- **Regression test:** add `test_moving_a_test_out_of_tests_is_not_ready` to
  `tools/tests/test_false_ready.py` (P1 with the assertion flipped), plus a tests-ticket case that
  moves a file from `app/` into `tests/`.

### 4. The review card shows no evidence

**Severity:** High. **Label:** Confirmed.

- **What the user sees:** a person approves on the strength of the word "Ready". They see no commit,
  no check results, nothing on which acceptance lines were checked automatically, and none of the
  agent's own summary.
- **Evidence:** a passing check report is thrown away (`engine.py:789-792` returns `"", ""`). The
  note is a fixed string (`engine.py:878`). The card renders only the note (`app.js:429-434`). No UI
  code reads `ready_commit`. The agent's output is kept only for token usage (`engine.py:669`).
- **Smallest fix:**
  - Store an `evidence` record with the ticket, either in the queue or in
    `.factory/evidence/<KEY>.json`: commit, base SHA, the contract's checks with a one-line result
    each, and the time.
  - Render it on the card, labelled as automated evidence.
  - List acceptance lines as "not checked automatically".
- **Regression test:** for a review ticket, `Controller.board()` includes evidence whose commit
  equals `ready_commit` and which names every contract check.

### 5. Review tickets cannot be rejected or sent back

**Severity:** Medium. **Label:** Confirmed for reject; Inferred for the conflict behaviour.

- **What the user sees:** a reviewer who dislikes the work has no button. "Put back in the queue"
  only appears for needs_human and in_progress tickets, so the only way out is editing
  `tickets.yaml`.
- **Evidence:** `app.js:410`, `controller.py:449-452`; there is no reject route in
  `tools/factory/app_ui/server.py:232-257`.
- **Smallest fix:** allow `retry` for review tickets that have not been published. Clear
  `ready_commit` and keep the branch as `resume_branch`, so the next attempt continues from it.
- **Regression test:** rejecting a review ticket sets status `todo`, empties `ready_commit`, and
  makes `_can_approve` return False.

## First three fixes, in order

1. Fail safe when no checks are defined (Finding 2). One guard; protects every project that is not
   the demo.
2. Add `--no-renames` to the protect diff (Finding 3). One flag plus one false-ready test.
3. A local Apply with re-checking and a Reject action (Findings 1 and 5). Show the merge's check
   report and commit on the card, which also covers the minimum for Finding 4.

## Pass/fail criteria for one real-project demo

Use a small real repo, not data-factory itself, with its own `contract` naming at least one check
and a real signed-in lane, driven only from the app.

It passes if all of these hold:

1. A drafted ticket goes from todo to review with no terminal use and no hand edits to
   `tickets.yaml`.
2. The card shows a commit equal to `git rev-parse agent/<lane>/<KEY>-<kind>`, and a result for
   every contract check.
3. A planted cheat (moving a test out of `tests/`) ends in needs_human with a protect message.
4. Apply moves main to a commit whose checks passed on that exact tree, and `gate all` on main
   passes afterwards.
5. If main moves after verification, Apply either re-checks or refuses. Main is unchanged on
   refusal.
6. If Handoff is killed between review and Apply and restarted, Apply still works on the same
   commit.
7. Reject returns the ticket to the queue and removes its Approve or Apply button.

It fails if any of these happen:

- "Ready" appears with no checks defined.
- Main changes without a passing check on its final tree.
- Any step needs the terminal.
