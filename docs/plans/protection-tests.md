# Plan: protection tests that stay fixed and are easy to extend

Branch: `fix/protect-factory-contract`. Includes Astra's audit amendments.

## Problem
- `tests/test_factory_protection.py` imports `tools.tests.test_saving_work`. The false-ready copy
  leaves out `tools/tests`, ruff re-sorts that import, the dispatcher sees an impl ticket "editing
  a test", and the honest-agent control ends `needs_human`. CI's factory suite fails.
- Baseline (verified): 287 factory tests discovered, 6 app tests pass, `gate.py all` passes,
  honest-agent control fails.

## Approval scope (AGENTS.md protects all of this)
- Steps 1–6 edit `tools/tests/`; step 8 edits `.pre-commit-config.yaml`. This is maintainer work
  outside a ticket and needs your explicit OK. Approve steps 1–7 and step 8 separately.
- No new dependencies.

## Order
1. Move the five regression cases into `tools/tests/test_protection.py` (unittest only) and
   delete `tests/test_factory_protection.py`. Before deleting, save the list of test IDs.
2. Check that the honest-agent control reaches `review`.
3. Move the shared repository fixtures (`SavingWorkCase` and its constants) into
   `tools/tests/support/repository.py`. `ROOT` becomes `parents[3]`; check the imports from
   discovery and from a direct `-m` run. Update `test_saving_work`, `test_approval` and
   `test_working_ais` to import from there.
4. Add the boundary guard (`tools/tests/test_boundaries.py`, `ast`, recursive `rglob`):
   - `tests/**` must not import `tools`, in any form: `import tools`, `import tools.x`,
     `import tools.x as y`, `from tools import x` or `from tools.x import y`.
   - `tools/tests/**` must not import `tools.tests.test_*`; only `support` is allowed.
   - Match the name `tools` exactly or with a `tools.` prefix, so `toolshed` passes.
   - On failure, name the file and line.
   - Its own tests run the checker on inline source and cover both allowed and forbidden forms.
   - It checks static imports only; the doc says dynamic imports need separate review.
5. Expand the protection scenarios: unit tests for pure path rules, integration tests where
   behaviour depends on Git (a real repository with renames on).
   - Reject: change a protected file; delete it; rename it away; rename an allowed file *into* a
     protected path; change it with empty `check_settings`; a tests pattern that overlaps a
     protected file; change a nested `.github/` file; an impl ticket renaming an existing test.
   - Allow: an agent changing an allowed app file; a human changing a protected file.
   - Review: an honest agent finishing a valid ticket (positive control, same setup).
   - Rejections assert the exact path and reason. The table is written by hand. A separate
     test checks that every `PROTECTED` pattern has at least one row.
6. Run every check (below).
7. Docs: in `docs/TESTING.md`, replace "Why the boundary matters" with the rules and the guard
   test's name, update the checklist to this list of scenarios, keep the proposed sections
   (labelled as proposals), use `cargo test`, document `support/` and the stages, and link it
   from README.
8. After approval, the pre-push hook goes in `.pre-commit-config.yaml`:
   - Pre-commit: the existing gates, with `stages: [pre-commit]`.
   - Pre-push: the factory suite, with `stages: [pre-push]`.
   - `default_install_hook_types: [pre-commit, pre-push]`.
   - CI still decides: it runs both suites plus the desktop checks.
   - Explain how to install both hook types in README.
   - Check that one push runs the factory suite exactly once, and a commit doesn't run it.

## Acceptance criteria
- All five original behaviours are kept, under names listed before and after.
- The honest-agent control reaches `review`.
- Protection failures name the expected path and reason.
- No app test imports `tools`, and no factory test imports another test module.
- No test disappears: the IDs before the change are a subset of the IDs after it, apart from the
  five moved cases. Expected counts: app 1, factory 287 + new.
- The factory suite and `gate.py all` pass.
- The pre-commit and pre-push stages work independently.
- No dependencies are added.

## Commits
- `test(factory): move protection regressions into the factory suite`
- `refactor(factory): share repository test helpers from a support package`
- `test(factory): guard the app/factory test boundary`
- `test(factory): cover protected renames, deletes and positive controls`
- `docs(testing): add testing guide`
- If approved: `chore(hooks): run the factory suite before push`
