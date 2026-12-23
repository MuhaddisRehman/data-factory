# Handoff new-user project creation audit — Codex review

**Author** — OpenAI Codex  
**Reviewed** — 2026-12-21, branch `feat/HO-1-start-new-project`, including uncommitted changes  
**Original audit** — [Neon's new-user report](Handoff%20new-user%20project%20creation%20audit.md)  
**Scope** — [Revised HO-1 plan](../docs/plans/start-new-project.md)

## First priority for Claude

A user with a paid AI subscription, no installed AI CLI and no repository reaches
“Set one up first” without a setup action. Make tool setup available before a
project opens. Keep opening an existing folder usable while discovery runs.

## Findings from Neon that Codex confirmed in source

| Priority | Issue | Recommended action |
| --- | --- | --- |
| High | Setup is available only after opening a project. Disabled AI options hide explanations. | Offer install, sign-in and help actions on the opening page. Show the reason for each unavailable tool outside the selector. |
| High | The opening page omits plan labels and ignores help links. | Reuse the catalog labels and links so users can identify the tool for their subscription. |
| Medium | Discovery waits for the slowest tool. | Display results as they arrive. Enable Start only when a usable tool is selected. |
| Medium | Gemini has no configured authentication probe. | Explain when sign-in cannot be verified and provide a way to test access. |
| Medium | The opening page emphasizes Git and factory.yaml and lacks a return link. | Offer equally visible creation and opening paths. Show a link back to the current project when one is open. |
| Medium | Long generation, proof and repair steps show static messages. | Display elapsed time, current stage and cancellation status. |
| Low | Path examples assume Windows. | Use platform-appropriate examples or neutral Browse guidance. |

Relevant code includes [open.html](../tools/factory/app_ui/web/open.html),
[new-project.js](../tools/factory/app_ui/web/new-project.js),
[AI discovery](../tools/factory/new_project.py#L492) and the
[tool catalog](../tools/factory/setup.py#L89).

## Additional findings from Codex

1. **AI availability cannot be refreshed directly.** The existing Check again
   action checks project dependencies. Add a separate refresh for AI tools after
   installation or sign-in. Preserve the idea, folder and name during refresh.
2. **Unknown authentication can look ready.** [tool_view](../tools/factory/setup.py#L214)
   can return an unknown sign-in state with no problem. The choices response drops
   the sign-in state. Distinguish unverified access from confirmed access for all
   providers, including tools whose status check times out.
3. **First-run API dispatch needs backend changes.** [NoProject](../tools/factory/app_ui/server.py#L61)
   lacks history, setup and setup_jobs. The [GET dispatcher](../tools/factory/app_ui/server.py#L240)
   eagerly accesses missing methods even for a state request. Route first-run
   requests independently and test state, setup and unsupported actions without an
   open repository. Keep project-specific actions unavailable until one opens.
4. **Describe approval precisely.** Handoff defers proposed setup and check
   commands until approval. The generating AI still has its own tool permissions.
   Avoid promising that no command can run during generation.

## Where Codex recommends a different approach

- **Future AI use.** Neon recommends enabling the selected AI automatically.
  HO-1 specifies a one-time choice. Offer an unchecked “Use this AI for future
  changes to this project” option. Explain how to enable it later if left off.
- **Discovery timing.** Neon observed 10–16 seconds. Codex did not reproduce that
  timing. The probes already run concurrently, but the response waits for all of
  them. Also, the empty AI selector is required, so browser validation may block
  submission before the reported backend error.
- **Antigravity.** Its command permissions favor Python. Keep approved checks in
  Handoff and avoid broadening generation permissions solely to run more checks.
- **Plain browser and Try command.** The desktop shell handles engine restart.
  Treat standalone browser restart as a separate support decision. Launching a
  project with Try remains outside HO-1.

## Regression checks and handoff

The reviewed revision addressed the earlier Codex findings about cancellation
saving or remembering a project, generated settings overriding approved settings,
missing program persistence and cancelled starts remaining visible. It also
rechecks known AI problems at start. Keep those regression tests.

Codex ran the standard gate tests (28 passed) and the new-project unittest suite
(40 passed). The endpoint tests required local loopback access. Codex did not
repeat Neon's live browser session, the full gate or the Windows installer run.

### Suggested acceptance scenario

- [ ] Start on a fresh Windows VM with a paid AI subscription, no AI CLI and no repository.
- [ ] Find the matching AI, follow installation and sign-in guidance, then refresh without losing form entries.
- [ ] Verify a slow or unavailable provider does not block a ready one or opening an existing folder.
- [ ] Create, approve, prove and reopen a project. Verify both choices for future AI use.
- [ ] Verify first-run API responses, unknown authentication, cancellation and navigation back to an open project.
