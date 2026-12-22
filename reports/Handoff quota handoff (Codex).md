# Handoff quota interruption — Codex takeover

On 2026-12-21 Claude Code reached its weekly limit while editing local approval on
`feat/HO-1-start-new-project` at base `9034690`. Its screen announced automatic
continuation at 6 pm Asia/Karachi. This was an external interactive CLI session.
The user transferred the work to Codex manually.

## State observed at takeover

The [approved plan](../docs/plans/start-new-project-onboarding-claude.md) is the
source of acceptance criteria. The working tree includes untracked files essential
to the build. The opening-page backend, path discovery, installation helpers and
onboarding tests exist. Local approval is partially wired. The opening page still
uses the old selector, the Try runner is missing, and drafting still assumes pandas.

## Reproduction and acceptance for automated handoff

1. Start an implementation with one fake provider. Write tracked and new files,
   leave one call site incomplete, then report a quota limit with a reset time.
2. Preserve the base revision, workspace changes including new files, acceptance
   criteria, provider, remaining tasks and verification results. Exclude secrets
   and local credentials. Keep the interrupted revision out of review.
3. Transfer ownership once to an eligible, available provider. A delayed retry
   from the original provider must not resume writing into that workspace. If no
   provider is eligible, show the pause and let the user resume later.
4. Have the successor inspect the existing changes, finish the call site and run
   the original checks. Verify the first provider's files survived and both
   contributions are present in the exact revision offered for approval.
5. Record both providers, the reason for transfer and final check results. A
   failed check must keep the work out of approval.

Existing coverage in [test_approval.py](../tools/tests/test_approval.py) exercises
quota recovery between managed ticket attempts. External interactive sessions
need separate coordination with their own automatic resume mechanism.

## Continuation checklist for Claude Duet or another successor

Read sections 8–10 of Claude's plan first. Keep one active writer. Use a separate
checkout if the original CLI might resume. Do not assume local session permissions
carry into another session. Confirm the onboarding scope with the owner.

- M1–M3 have backend changes and offline tests. Verify the installer commands
  against current vendor documentation before releasing. Do not run real installers
  in tests.
- M4 still needs the UI. Wire the existing setup actions to the opening page.
  Check the no-project and existing-project paths separately. In the latter,
  ensure AI tests use the same settings location and provider definitions as
  new-project discovery. Keep user input intact during refresh.
- M5 stopped in local approval. The board still says “Approve and send to GitHub”
  for local work. Distinguish local and remote actions, preserve the existing
  no-send guarantee, and test branch movement, dirty files, paired tickets and
  the exact checked revision. Check the case where another branch is checked out.
- M6 needs the approved Try command, setup in the real folder, bounded output,
  stop and cleanup on project switch and shutdown.
- M7 needs stack-neutral drafting and first-change guidance. Search both the
  templates and the drawer placeholders for data-profiling assumptions.
- M8 needs single-provider end-to-end coverage, all gates, the factory suite,
  desktop onboarding and Windows and Linux verification. Record what remains
  unverified. Keep the checkpoint separate from a merge-ready revision.

### Codex checks at takeover

The standard test gate passed 28 tests. The selected non-server onboarding and
new-project classes passed 52. The approval suite passed 10 of 11. Reproduce with
`python -m unittest tools.tests.test_approval -v`. The failure at
`test_a_project_kept_on_this_computer_offers_no_sending` expects can_approve to
be false. Preserve coverage that local approval sends nothing to GitHub while
testing the separate local action. No full gate or desktop run at takeover.
