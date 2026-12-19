# Handoff V0.1 release readiness audit

| Audit detail | Value |
| --- | --- |
| Author | Codex (OpenAI) |
| Model | GPT-6 |
| Reasoning effort setting | Unavailable in this session |
| Review scope | Handoff desktop and browser applications, Data Factory engine, verification, approval and recovery |
| Date | 2026-12-19 |
| Repository revision | main at `d2f0260091f164f7979d2d6d81a60cfe709a8c8a` |

## NO-GO for V0.1

The engine creates isolated Git worktrees, verifies a committed revision in a fresh checkout, preserves unfinished work and refuses to publish a ticket branch that changed after verification.

**Handoff cannot yet establish that the change a person reviewed is the change that reaches their target branch.** It can also declare work ready when no checks ran.

## Audit scope and results

The tracked working tree was clean. Five pre-existing untracked entries were present, including two audit reports and `tickets.yaml`. They remained unchanged. Previous audits and the project summary were excluded as evidence.

| Local verification | Result |
| --- | --- |
| `python tools/gate.py test` | PASS — 1 test |
| `python tools/gate.py all` | PASS — lint, format, test, smoke, protect |
| `python -m unittest tools.tests.test_approval tools.tests.test_false_ready tools.tests.test_saving_work` | PASS — 54 tests |
| Missing, empty, skipped, unavailable and timed-out check probes | Both zero checks and a simulated skipped-only result passed |
| Packaged desktop application and live GitHub integration | Not verified |

The smoke test reported **0 pipeline steps** and the protection gate examined **0 commits** on the current branch. Those green results provide limited release evidence.

All testing was local. Existing engine tests used disposable repositories, simulated agents and a fake GitHub CLI. No tracked files were edited, no changes were committed to the audited project and no live provider credentials were used.

## Actual execution path

**Desktop.** Tauri starts the engine and Preact renders the application. Development defaults to `serve --demo`. Release mode starts `factory-engine serve` without specifying a project. The default configuration root is derived from the engine source location. Real-project selection through the desktop interface was not established. See `desktop/src-tauri/src/lib.rs:17–25`, `desktop/src-tauri/src/engine.rs:191–219`, `desktop/src/main.tsx:5`, `tools/factory/__main__.py:157–168` and `tools/factory/config.py:10–14`.

**Browser.** `data-factory app` starts the Python controller and local web server. This interface contains the working approval action. See `tools/factory/__main__.py:120–126,235–241`.

The following trace uses ticket `T-1` from the approval test fixture. The tests exercised the controller and engine. The UI connections were traced in source.

| Stage | Actual behavior | Evidence |
| --- | --- | --- |
| Claim | Claims the ticket and checks ownership again. | `tools/factory/engine.py:515–536` |
| Worktree | Creates or resets an agent branch from the base reference or saved work. The base normally comes from the remote-tracking branch when available, with a local fallback. A covering tests ticket starts from the feature branch. | `tools/factory/engine.py:399–411,595–615` |
| Agent | Writes `.factory/task.md` and executes the configured lane command. | `tools/factory/engine.py:653–668` |
| Verification | Formats, commits, checks protected paths, then checks out the commit into a fresh detached worktree and runs the contract. Uncommitted and ignored files in the agent worktree are excluded. | `tools/factory/engine.py:762–813` |
| Evidence | Records the checked commit and a summarized outcome. | `tools/factory/engine.py:725–730,787–792,872–887` |
| Review | Desktop lists the ticket. Browser offers approval when a remote exists. | `desktop/src/panels/needs-you.tsx:42–55`, `tools/factory/app_ui/web/app.js:426–435` |
| Approval | Browser submits the ticket key. Controller resolves its current state and calls `publish()`. | `tools/factory/app_ui/server.py:252`, `tools/factory/app_ui/controller.py:467–486` |
| Application | Pushes the checked SHA to an agent branch and optionally opens a PR. The target branch remains unchanged. | `tools/factory/engine.py:896–922` |

The worktree, queue, contract and publication machinery are generic. The pandas application, Ruff, pytest, smoke command and simulated CSV agents are fixture-specific.

## Ranked release findings

### 1. Critical — Approval does not identify the complete reviewed revision

**Confirmed**

A user can approve work based on stale information. A changed target branch can leave a previously verified ticket looking ready, including when the candidate conflicts with the current target.

The engine checks a fresh checkout of the candidate commit and remembers its SHA. Publication compares the ticket branch tip against that SHA and refuses a mismatch. However, the engine does not persist and enforce a corresponding target SHA, contract identity or immutable review identifier. The approval request contains only the ticket key. The browser does not display the checked SHA or the exact diff being authorized.

| Change after verification | Current behavior |
| --- | --- |
| Ticket branch moves | Review can still appear ready. Publication refuses the mismatched tip. |
| Target branch moves | No equivalent freshness check at approval. |
| Retry after failure | Saved work is checked again, but a conflicting retry can retain its old base. |
| Lane handoff | Saved work is resumed and subsequent changes are checked again. |
| Verifier contract changes | Existing review has no persisted contract fingerprint to invalidate it. |
| Restart | Persisted review state can be approved by a new controller without repeating verification. |

**Evidence.** `tools/factory/engine.py:638–642,738–760,787–813,872–887,896–909`, `tools/factory/app_ui/controller.py:458–482`, `tools/factory/app_ui/web/app.js:1059–1063`.

**Observed.** The existing moved-branch rejection test passed. The test at `tools/tests/test_saving_work.py:243–249` explicitly expects a retry that conflicts with updated main to reach review while retaining the old work. That test passed.

**Smallest correction.** Persist a verification record containing the target reference and SHA, candidate SHA, contract fingerprint and verification identifier. Display that record and its diff. Require the approval request to identify the record. Reject stale approvals and reverify whenever the candidate, target or verifier changes. Treat a failed integration as a conflict.

**Regression test.** Verify candidate C1 against target B1. Advance the target to conflicting B2 and approve using the original review. Assert that publication and application are blocked, the ticket becomes stale or conflicted and no approval is reusable until fresh verification succeeds.

### 2. Critical — Zero checks and skipped checks can produce a passing verdict

**Confirmed**

An agent can receive a green review status without any independent check having established correctness. The default contract supplies an empty check list. The runner uses `all()` over its results, which succeeds on an empty collection. Individual commands are judged by exit status and configured output markers. There is no general requirement that tests actually executed.

**Evidence.** `tools/factory/config.py:17–25,142–163`, `tools/factory/checks.py:49–71`, `tools/factory/engine.py:101–133,787–811`.

**Observed.** Local probes exercised the actual contract parser and check runner.

| Input | Observed result |
| --- | --- |
| Missing contract | **Pass**, empty report |
| `checks: []` | **Pass**, empty report |
| Check with `run: []` | Rejected with `ContractError` |
| Exit 0 with output `1 skipped` | **Pass**, `[test] ok 1 skipped` |
| Missing executable | Failed, command not found |
| Command exceeding a one-second timeout | Failed, timeout reported |

The skipped-check probe used a local command simulating a successful process that reports skipped tests. Other operating-system launch errors were not exercised. The approval fixtures default to an empty check list in `tools/tests/test_saving_work.py:71–80`, so passing approval tests do not establish that meaningful checks ran.

**Smallest correction.** Reject empty effective check sets before dispatch or mark the outcome explicitly unverified and ineligible for approval. Support required checks with explicit skip and no-execution handling. Preserve launch failures and timeouts as distinct results.

**Regression test.** Parameterize missing, empty, invalid, skipped-only, zero-executed, unavailable, timed-out and passing checks. Only genuinely successful required checks should produce an approvable verification record.

### 3. Critical — Approval publishes an agent branch while target application and rejection remain unfinished

**Confirmed**

A user cannot complete the proposed review-to-application workflow within Handoff. Browser approval pushes the candidate SHA and tries to create a pull request. A successful push can be recorded as published even when PR creation fails. No application command merges or fast-forwards the target branch.

The desktop review panel has no approval action. A project with no remote cannot use the browser approval action either. The explicit `push_before_approval` configuration path publishes automatically, which conflicts with an unconditional promise that nothing leaves the computer before approval.

**Evidence.** `tools/factory/engine.py:308–310,866–887,896–922`, `tools/factory/app_ui/controller.py:458–486`, `tools/factory/app_ui/server.py:233–256`, `desktop/src/panels/needs-you.tsx:28–55`, `tools/factory/app_ui/web/setup.js:136`.

**Observed.** Existing tests confirmed that default publication waits for approval, a fake remote receives the checked SHA, a local-only project cannot approve and early-sharing configuration publishes automatically. See `tools/tests/test_approval.py:42–65,80–83,109–112`. The separate merge operation at `tools/factory/bench.py:124` belongs to benchmarking and is disconnected from production approval.

**Smallest correction.** Implement one shared, approval-enforced local application operation for V0.1. Require the verified target and candidate identities, refuse dirty or changed targets and apply only when safe. Wire it into desktop review. Add explicit rejection and distinguish applied, published, conflicted and rejected states. Disable early publication in the approval-required workflow.

**Regression test.** In a temporary real Git project without a remote, finish a ticket. Confirm the target remains unchanged before approval and after rejection. Approve fresh work and assert that only the reviewed revision reaches the expected target. Repeat with a changed target, dirty working tree and conflict, asserting no unintended modification.

### 4. High — Verifier governance and review evidence are incomplete

**Confirmed**

The strength of independent verification depends on project configuration. The UI also lacks enough information for a person to judge what the checks established.

The dispatcher loads the contract before executing the agent. Personal lane configuration cannot replace the shared contract. Checks run in a fresh detached checkout. The engine checks protected paths before verification. Agent claims alone do not make a ticket ready.

Generic protection does not always include `factory.yaml`. A project must declare relevant verifier settings. Test files are explicitly exempt from the check-settings rule, allowing a tests ticket to modify matching test infrastructure.

The successful check report is discarded when `_check_work()` returns. Run history contains aggregate outcomes and failure counts. Neither review interface presents a durable per-check report linked to the candidate and acceptance criteria.

**Evidence.** `tools/factory/config.py:45–54`, `tools/factory/model.py:10–46`, `tools/factory/engine.py:271–272,725–730,778–813`, `factory.yaml:10–31`, `tools/factory/app_ui/web/app.js:426–435`, `desktop/src/panels/needs-you.tsx:42–55`.

**Observed.** The false-readiness suite passed, including tests covering modified checks, hidden files, broken implementations and agent claims. Direct protection-rule probes confirmed that generic implementation rules allow `factory.yaml` without configured protection and a tests ticket can modify `tests/conftest.py` despite a matching settings pattern. The CSV fixture has stronger protections than the generic defaults.

**Smallest correction.** Make the active contract and declared verifier infrastructure unconditionally protected. Treat changes to test infrastructure separately from ordinary test additions. Persist structured check results and distinguish agent-reported work, independently executed checks, acceptance criteria without supporting evidence and human review decisions.

**Regression test.** Import a minimal non-CSV project, attempt to change its contract and test-runner settings through agent work and require a protection failure. Verify that an otherwise successful ticket with an unsupported acceptance criterion clearly displays that criterion as unchecked.

### 5. High — Cancellation and restart can leave decision state uncertain

**Inferred.** The control flow is present in source. The complete cancellation race was not reproduced.

Handoff distinguishes graceful stopping from immediate stopping. Recovery of an active ticket saves its work and requeues it or requests human attention when saving fails.

- Graceful stop permits current work to finish.
- Immediate stop targets processes registered against active agent worktree paths. Verification runs in a different detached worktree.
- The success path accepts a passing check before examining the halted flag.
- Recovery handles active tickets. Completed review tickets retain their saved evidence without an automatic freshness assessment.
- A review ticket cannot be rejected or returned through the normal retry endpoint.

**Evidence.** `tools/factory/engine.py:93–98,335–346,582–589,697–704,803–813,948–985`, `tools/factory/app_ui/controller.py:133–147,445–465`, `tools/factory/queues.py:89–119`.

**Observed.** Existing saving-work tests passed. Approval tests construct a new controller around persisted ticket state and successfully publish previously completed work. A process crash during publication and a stop arriving during a passing check were not reproduced.

**Smallest correction.** Register verifier processes with their ticket's cancellation scope, check cancellation before recording success and invalidate pending decisions when their recorded inputs no longer match. Make interrupted publication or application recoverable through a persisted operation state.

**Regression test.** Pause a verifier immediately before success, issue immediate cancellation, then release it. Assert that the ticket cannot transition to ready or publish. Restart with a pending review and a changed target. Assert that the old approval is unavailable and the work remains recoverable.

## UI readiness

| Capability | Desktop | Browser |
| --- | --- | --- |
| Start engine and process tickets | Connected | Connected |
| Create and retry tickets | Connected | Connected |
| View review queue | Connected | Connected |
| Inspect exact candidate and verified diff | Missing | Missing |
| Inspect durable per-check evidence | Missing | Missing |
| Approve and publish | Disconnected | Connected, remote required |
| Reject reviewed work | Missing | Missing |
| Apply to local target | Missing | Missing |
| Resolve target integration conflict | Missing | Missing |

The standalone Workshop visual preview is explicitly scripted in `tools/factory/app_ui/web/workshop/preview.js:1–3`. The desktop development demo uses simulated lanes against a real engine. Neither establishes a successful real-project approval and application workflow.

## First three fixes in order

1. **Make verification fail closed.** Require meaningful checks, protect verifier settings and persist structured evidence bound to the candidate, target and contract.
2. **Make review and approval revision-specific.** Show the exact diff, check results and unchecked criteria. Require a matching verification identifier and invalidate stale decisions.
3. **Complete the target application workflow.** Implement approval-enforced application, rejection, conflict handling and interruption recovery, then connect the desktop controls.

## V0.1 release demo — pass/fail criteria

Use an existing non-CSV Git project with a meaningful test suite, a local target branch and a small independently testable feature. Use a real configured agent for the eventual release demonstration. No live provider was invoked during this audit.

| Demo step | PASS criterion |
| --- | --- |
| Open project | Handoff identifies the selected repository, target branch and configured checks. |
| Execute ticket | The agent works in an isolated worktree. The original target and its working files remain unchanged. |
| Verify | Required checks execute against the committed candidate. Missing or skipped-only checks cannot produce verified status. |
| Review | The user sees the target SHA, candidate SHA, exact diff, check results and unsupported acceptance criteria. |
| Reject | No target change or publication occurs. Work remains recoverable. |
| Retry or hand off | A new attempt receives fresh evidence. Previous approval cannot authorize it. |
| Change target | Existing approval becomes stale. A conflict blocks application and preserves both sides. |
| Cancel and restart | No cancelled attempt becomes ready. Pending evidence is revalidated before approval. |
| Approve and apply | One explicit approval changes the expected target to the verified result. Repeating the action cannot apply it twice. |
| Confirm result | The target project passes its checks, contains the reviewed change and has no unrelated modifications. |

**Release rule.** Every row must pass in one reproducible real-project demonstration. Any false-ready verdict, stale approval, unauthorized publication, lost work or discrepancy between reviewed and applied content keeps V0.1 at **NO-GO**.
