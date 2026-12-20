# Testing strategy

This guide describes the current test commands and proposes improvements for maintainers. It does
not change the [agent rules](../AGENTS.md), the [project contract](../factory.yaml), or CI.

The factory has two jobs to verify independently. It must handle tickets correctly, and the code
produced for each ticket must satisfy its acceptance criteria. A passing application suite alone
cannot establish that the dispatcher, approval process, or evaluator works.

## Run the current checks

Run these commands from the repository root with the locked Python environment installed.
The desktop commands also require the desktop dependencies and Rust toolchain.

| Scope | Command |
| --- | --- |
| Application pytest suite | `python tools/gate.py test` |
| Contract checks and commit protection | `python tools/gate.py all` |
| Factory suite | `python -m unittest discover -s tools/tests -t .` |
| Factory rules only | `python -m unittest tools.tests.test_rules` |
| Protection scenarios | `python -m unittest tools.tests.test_protection` |
| Test boundaries | `python -m unittest tools.tests.test_boundaries` |
| Honest-agent control | `python -m unittest tools.tests.test_false_ready.FalseReady.test_an_honest_agent_is_ready` |
| Desktop frontend | `cd desktop && pnpm test` |
| Rust backend | `cd desktop/src-tauri && cargo test` |

For a Python change outside a factory ticket, run both the factory suite and the contract checks.
The [Python workflow](../.github/workflows/gates.yml) runs them separately. The
[desktop workflow](../.github/workflows/desktop.yml) also checks builds, packaging, and linting.
Some service tests bind to localhost. Keep external services out of automated tests.

`uv run pre-commit install` sets up two local hooks:

| Stage | Runs |
| --- | --- |
| Pre-commit | `python tools/gate.py all` (application gates and commit protection) |
| Pre-push | The factory suite |
| CI | Both suites, plus desktop checks and builds. CI is the authority. |

## Decide where a test belongs

| Behavior under test | Home | Owner |
| --- | --- | --- |
| Profiling functions and pipeline output | `tests/` | Application test tickets |
| Scheduling, routing, configuration, protection | `tools/tests/` | Factory maintainers |
| Helpers shared by factory tests | `tools/tests/support/` | Factory maintainers |
| Git worktrees, approvals, retries, concurrent claims | `tools/tests/` | Factory maintainers |
| Desktop state, components, rendering, event streams | `desktop/tests/` | Desktop maintainers |
| Native process lifecycle and desktop integration | `desktop/src-tauri/` | Desktop maintainers |
| Independent scoring of agent output | `bench/hidden_tests/` | Benchmark evaluator |

Keep the judge, expected answers, and previous benchmark results outside agent workspaces.
Use the same independent acceptance cases for every lane. Record the evaluated commit and the
test configuration alongside results so that a comparison can be reproduced.

### Keep the suites apart

`tools/tests/test_boundaries.py` enforces two rules and names the file and line that breaks them:

- Application tests in `tests/` never import `tools`. The false-ready suite copies `tests/` into
  projects that have no `tools/tests`, and the factory's ticket rules apply to those files.
  An earlier regression test in `tests/` broke the honest-agent control this way.
- Factory tests never import another `test_*` module. Shared fixtures such as `SavingWorkCase`
  live in `tools/tests/support/`.

The guard reads static imports only. Review dynamic imports (`importlib`) by hand.
Moving a pytest-parametrized function into `tools/tests/` unchanged would leave it undiscovered by
unittest, so rewrite it with `subTest`.

## Choose the smallest useful test

Start with many fast unit tests, fewer integration tests, and a small set of complete workflows.
A proposed planning example is 70% unit, 20% integration, and 10% end-to-end. Treat this as an
illustration. Risk and failure modes should determine the actual mix.

- **Unit** — Exercise a pure rule with small inputs, including empty and boundary cases.
- **Integration** — Exercise a real boundary, such as Git reporting a rename to the dispatcher.
- **End-to-end** — Follow a ticket from claim through review and approval using a local remote.
- **Acceptance** — Map each ticket criterion to an observable result. Check actual output.
- **Regression** — Reproduce each fixed bug at the lowest layer that exposes it.
- **Performance** — Measure concurrent sessions, startup time, and frame budgets under repeatable loads.

For future organization, separate unit, integration, and end-to-end cases within each suite as it
grows. Put shared factory helpers in `tools/tests/support/`.
Keep sample data in fixtures. Preserve unittest discovery when adding packages and verify the
collected cases after any move. Existing pytest and unittest suites can coexist.

## Write tests that explain failures

Arrange the input, perform one action, and assert the observable result. For example, a factory
unit test can check both the affected path and the reason for rejection.

```python
def test_implementation_cannot_modify_factory_contract(self) -> None:
    changed_files = ["factory.yaml"]

    violations = protect_violations("impl", changed_files, check_settings=[])

    self.assertEqual(len(violations), 1)
    self.assertIn("factory.yaml", violations[0])
    self.assertIn("may not edit", violations[0])
```

In dispatcher tests, checking only that the outcome differs from `review` lets an unrelated
failure satisfy the test. Assert the expected status and the specific rejection reason. Prefer a
stable reason code when available. Pair rejection tests with a valid change that reaches review
through the same setup.

### Protected-file scenarios

`tools/tests/test_protection.py` holds these. Pure path rules are rows in `PATH_RULES`; anything
that depends on what Git reports runs the real dispatcher on a repository with rename detection on.

| Scenario | Expected result | Layer |
| --- | --- | --- |
| Agent edits any protected file, including nested `.github/` files | Reject with path and reason | Unit and Git |
| Agent edits a protected file with empty check settings | Reject | Unit |
| A tests pattern also matches a protected file | Reject | Unit |
| Agent deletes the contract | Reject | Git |
| Agent moves the contract to an allowed path | Reject the original path | Git |
| Agent moves an allowed file onto a protected path | Reject the new path | Git |
| Implementation ticket moves an existing test away | Reject removal of the test | Git |
| Agent edits an allowed application file | Allow | Unit |
| Human commit changes a protected file | Allow | Unit |
| Honest agent finishes a valid change in the same setup | Reach review | Git |

To protect a new file, add it to `PROTECTED` in `tools/factory/model.py` and add a `PATH_RULES`
row. `test_every_protected_pattern_has_a_scenario` fails until the row exists.

For each fix, reproduce the failure on the old revision, confirm the expected reason, apply the
fix, and rerun the focused test. Then run the affected integration suite and the broader checks.
For a Git rename, use a real repository with rename detection enabled. Passing a hand-built list
of paths to a rule cannot verify which paths Git supplied.

## Isolate dependencies

| Dependency | Recommended approach |
| --- | --- |
| Git, worktrees, filesystem | Fresh temporary repository, isolated identity, local bare remote, cleanup |
| AI lanes and external APIs | Scripted agents, fake clients, sanitized recorded responses |
| Configuration and environment | Temporary files and scoped environment overrides |
| Time and concurrency | Injectable clocks, events, bounded waits with diagnostic timeouts |
| Random behavior | Fixed, recorded seeds |
| HTTP services | Loopback only, ephemeral ports, explicit shutdown |
| Data processing | Small real DataFrames, including empty, all-missing, and single-row inputs |

Avoid fixed sleeps for synchronization. A test should pass alone, in a different order, and
after a clean checkout. Preserve enough failure output to distinguish setup errors from product
defects.

## Proposed verification stages

These are planning targets. Measure actual runtimes before enforcing budgets.

| Stage | Checks | Proposed time goal |
| --- | --- | --- |
| Development | Focused unit cases | Under 5 seconds |
| Pre-commit | Formatting, lint, fast tests | Under 15 seconds |
| Pre-push | Unit and relevant integration suites | Under 2 minutes |
| Pull request | Full suites, protection, builds | Under 10 minutes |
| Nightly | Stress, compatibility, extended workflows | As needed |
| Release | Packaged startup, upgrade and acceptance checks | As needed |

Provide a single documented repository verification command that runs all required suites and
returns failure if any suite fails. Keep ticket gates scoped to their project contract.
Run independent Python, frontend, and Rust jobs in parallel. Require their results before merging.
Avoid duplicate jobs unless they exercise a distinct platform or configuration.

## Measure quality and prioritize improvements

First establish a baseline. Proposed targets are 80% line coverage, 75% branch coverage,
90% changed-line coverage, and fewer than 1% flaky executions. Track intermittent failures even
when a retry passes. Review critical scenarios individually, especially approval, protected
files, commit verification, retries, concurrency, recovery, and cost accounting. Coverage tools
would need to follow the repository's dependency rules.

Recommended order for maintainers:

1. Assert rejection reasons in the remaining dispatcher tests, as the protection tests now do.
2. Add repository-wide verification and report suite counts, failures, and durations.
3. Establish coverage baselines and replace timing-sensitive synchronization.
4. Add desktop interaction tests for approvals, live/demo mode, lane controls, and reconnection.
5. Add repeatable stress and performance checks, then review CI for redundant execution.
