# Handoff verification and product direction audit

| Audit detail | Value |
| --- | --- |
| Author | Codex (OpenAI) |
| Model | GPT-6 |
| Reasoning effort setting | Unavailable in this session |
| Review scope | Second pass covering implementation, product direction and research design |
| Date | 2026-12-19 |
| Repository revision | main at `d2f0260` |

## Recommendation

Keep **Handoff** as the application name and **Data Factory** as the orchestration and research engine. Preserve the existing Python dispatcher and regression tests. Focus the next release on one developer completing a real task in an existing project.

> Describe the change. Let your AI build it. See what was verified. Try it. Approve when you're satisfied.

The most valuable part of Handoff is independent verification. Make it easy for a reviewer to see what changed, what the checks established, and what still needs judgment. Prioritize this work ahead of additional providers, animation, parallelism, Jira enhancements, OmniRoute, advanced routing and cross-platform distribution.

## Findings in priority order

### 1. An empty verification contract reports success

**Reproduced.** The [default contract](../tools/factory/config.py#L17) contains no checks. The [runner](../tools/factory/checks.py#L63) uses Python's `all()`, which returns true for an empty collection.

```python
from pathlib import Path

from tools.factory.checks import run_all
from tools.factory.config import DEFAULT_CONTRACT

print(run_all(DEFAULT_CONTRACT, Path.cwd()))
# (True, '')
```

This reproduces the runner result. The repository's own [contract](../factory.yaml) configures four checks. The audit did not run a complete ticket with an empty contract.

**Change first.** Validate the selected checks and their dependencies before dispatch. If no checks run, record the work as **Unverified** and prevent verified approval. Add regression tests for an empty contract and a selection matching no checks.

### 2. Passing the configured checks leaves acceptance criteria unresolved

The [engine](../tools/factory/engine.py#L762) checks a clean copy of the saved commit. Existing tests can pass even when a requested behavior is missing. The repository's [smoke pipeline](../app/smoke.py) currently succeeds with zero steps.

Show evidence for each acceptance criterion. For example, a CSV export feature could produce this illustrative report.

| Requirement | Evidence | Result |
| --- | --- | --- |
| Export a report as CSV | Export test | Passed |
| Preserve column order | Ordering test | Passed |
| Handle an empty dataset | Empty dataset test | Passed |
| Explain export failures | No supporting test | Unverified |

Record the command, test result and checked commit. Where practical, show that a new test failed before the feature was implemented and passed afterward. Let people identify requirements that need manual review.

### 3. The Godot test runner has conflicting protection rules

The [Godot example](../docs/stacks/godot.yaml#L8) lists `game/tests/run_tests.gd` as a check setting and includes it under `game/tests/*`. The [protection rules](../tools/factory/model.py#L27) give test files an exception to check-setting restrictions. That exception is intentional for some [Python test fixtures](../tools/tests/test_rules.py#L64), but it also applies to the Godot runner.

Define an explicit category for immutable verification infrastructure. Give it precedence over editable test patterns. Validate overlaps during setup and test both the Godot runner and the intended Python fixture behavior.

### 4. Reviewers need evidence and a complete approval path

The [browser ticket card](../tools/factory/app_ui/web/app.js#L409) shows status, ownership, notes and a GitHub approval action. Give reviewers the diff, check results, outstanding requirements and an opportunity to try the change before approval.

An illustrative review screen might look like this.

```text
DF-104 · Add CSV export                     Ready for review

Changes         3 files    +124 / -18
Tests           18 passed, 4 new
Requirements    3 verified, 1 needs review
Duration        3m 42s
Cost            $0.38 estimated

✓ Formatting    ✓ Existing tests    ✓ New tests    ✓ Smoke check

[View changes]  [Try it]  [Request changes]
[Reject]        [Approve and merge]
```

The [controller](../tools/factory/app_ui/controller.py#L458) requires a remote for approval. [Publication](../tools/factory/engine.py#L896) can push a branch or open a pull request. The [scheduler](../tools/factory/model.py#L136) waits for dependencies to reach `done`. In a two-ticket scheduling check, a published parent in `review` still blocked its child. Changing the parent to `done` released it.

Support local integration and team pull requests separately. Preserve user changes, detect conflicts and confirm that the reviewed revision is still current. Mark the feature and its covering tests complete only after confirming integration. Keep an open pull request visible as pending.

### 5. Routing rewards intermediate outcomes

Both [routing](../tools/factory/routing.py#L27) and [analytics](../analytics/stats.py#L19) count `built`, `review` and `passed` as successful outcomes. An implementation can reach `built` before its covering test ticket runs. Keep lane performance and completed feature outcomes separate.

| Engineering metric | Product metric |
| --- | --- |
| Gate pass rate | Human acceptance rate |
| Implementation cost | Total cost per merged feature |
| Retry count | Human corrections |
| Execution duration | Time to acceptance |
| Lane availability | Post-merge defects |
| Token usage | Rejection rate |

Link implementation, testing, retries and handoffs to the same feature. Preserve unknown costs and label estimates. Evaluate whether downstream outcomes improve routing once enough observations exist.

### 6. The research pilot needs repeated trials

The [project plan](../docs/plans/plan.md) reports one pilot round. Extend the [benchmark](../tools/factory/bench.py) with a fourth condition to measure the effect of learned routing.

| Condition | Approach |
| --- | --- |
| A | Single AI, single prompt |
| B | Single AI, structured tickets |
| C | Multiple AIs, structured tickets |
| D | Multiple AIs, learned routing |

Repeat comparable tasks under fixed evaluation criteria. Use separate routing history and evaluation tasks. Report uncertainty alongside hidden-test pass rate, total cost per successful feature, elapsed time, retries, human intervention, regressions and handoff success.

## Proposed architecture and user experience

Gradually extract lifecycle management and verification from the dispatcher. Keep YAML for project configuration and JSONL for research exports. Consider SQLite for operational state if transactional updates and crash recovery justify migration. Maintain one primary frontend during the alpha.

```mermaid
flowchart TD
    UI[Handoff application] --> Project[Project manager]
    Project --> Tasks[Task manager]
    Tasks --> Scheduler[Scheduler and routing]
    Scheduler --> Agents[Claude Code, Codex and other agents]
    Agents --> Workspace[Isolated Git workspaces]
    Workspace --> Verify[Independent verification]
    Verify --> Evidence[Evidence report]
    Evidence --> Preview[Preview and review]
    Preview --> Decision{Human decision}
    Decision -->|Approve| Merge[Local integration or pull request]
    Decision -->|Request changes| Scheduler
    Decision -->|Reject| Archive[Archive]
    Merge --> Confirm[Confirm integration]
    Confirm --> Metrics[Outcome analytics]
    Metrics --> Scheduler
```

Show a simple lifecycle while retaining detailed scheduling, retry and recovery states internally.

```mermaid
flowchart LR
    A[Backlog] --> B[Working] --> C[Verifying] --> D[Ready for review]
    D -->|Local merge confirmed| E[Completed]
    D -->|Pull request opened| P[Awaiting merge]
    P -->|Merge confirmed| E
    D -->|Changes requested| B
    C -->|Retry| B
    B --> F[Needs attention] --> B
```

At every stage the user should be able to answer three questions. What is happening? What has been verified? What do I need to do next?

## Proposed release sequence

### V0.1 — Trustworthy execution

- [ ] Reject empty verification runs and resolve conflicting protection rules.
- [ ] Validate the execution environment and record baseline check results before dispatch.
- [ ] Persist evidence against the exact commit and distinguish unverified work.
- [ ] Add regression tests for missing checks, unavailable tools and changed revisions.

### V0.2 — Complete one task

- [ ] Open an existing project, create a task, select an agent and run it.
- [ ] Display the diff and evidence. Allow preview, rejection and requests for changes.
- [ ] Support local approval and remote pull requests.
- [ ] Confirm integration and release dependent tickets in an end-to-end test.

### V0.3 — External developer alpha

- [ ] Support one additional stack with project-specific drafting and preview.
- [ ] Verify interruption recovery and execution isolation before external use.
- [ ] Onboard three developers and collect structured feedback.

### V0.4 — Research and routing

- [ ] Expand benchmark conditions and repeat trials.
- [ ] Measure complete feature costs and human acceptance.
- [ ] Evaluate routing based on final outcomes and publish reproducible results.

## Proposed alpha success criteria

These are targets for deciding whether to expand the product.

| Metric | Target |
| --- | --- |
| Unverified work shown as verified | 0 |
| Lost user changes | 0 |
| Unauthorized publication | 0 |
| Projects successfully onboarded | At least 3 |
| Real tickets completed per tester | At least 5 |
| Tickets accepted without manual code corrections | At least 60% |
| Testers returning the following week | At least 2 of 3 |
| Verification evidence for verified work | 100% |
| Duration and cost recorded where provider data permits | 100% |

## Subjective assessment

These ratings reflect reviewer judgment. They have no calibrated scoring rubric.

| Area | Score out of 10 |
| --- | ---: |
| Product concept | 9 |
| Orchestration engine | 8 |
| Automated test engineering | 8 |
| Verification completeness | 5 |
| User experience | 5 |
| Project portability | 4 |
| Security and isolation readiness | 4 |
| Research maturity | 5 |
| Production readiness | 4 |
| Overall potential | 9 |

## Verification and limits

The second pass reran `python tools/gate.py test` and `python tools/gate.py all`. Both passed. The standard gate ran one application test, zero smoke steps and checked zero commits relative to main. The empty-contract reproduction was separate.

During the first pass, 262 factory tests passed in the sandbox and the remaining 11 localhost tests passed in a focused rerun with the project environment activated. A separate full run without activation had six failures and one error. At least one failure showed a subprocess selecting Python 3.14 without Ruff. The desktop type check and 45 frontend tests passed.

This review did not establish production security, test a live Godot project, or measure the proposed alpha targets. The next milestone is one developer completing, inspecting and accepting a real change without opening a terminal.
