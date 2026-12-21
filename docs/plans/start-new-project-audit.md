# HO-1 audit — Start a new project inside Handoff

Reviewed the [proposal](start-new-project.md) on 2026-12-21 against
`feat/HO-1-start-new-project` at `9034690`. This is a design review. Live Roblox
and Windows testing remains outstanding.

**Recommendation — revise before implementation.** Keep the stack-independent design,
reuse the existing setup and clean-copy checks, let users install dependencies, and
keep Git identity local to the repository. Keep local approval and game launching
outside HO-1.

## Five decisions to make before implementation

1. **Require approval before running proposed commands.** Step 4 would run AI-generated
   version commands before the user reviews them in step 5. Argument lists and
   [shell-operator filtering](../../tools/factory/project_setup.py#L58) still allow
   programs to perform arbitrary actions. Discover executables without running them.
   Show exact commands and request approval before execution, including changed
   commands after repair. Test that unapproved probes never run.
2. **Define what the single repair attempt retains.** The
   [default AI commands](../../tools/factory/default_lanes.py) do not establish a
   shared resume mechanism. If same-session repair is required, specify and test
   resume support for each offered provider. Otherwise allow a fresh invocation
   with the original request, current files, approved proposal and failure output.
3. **Prove the repaired revision.** [prove_checks](../../tools/factory/project_setup.py#L137)
   creates a detached worktree from HEAD. Commit the starter, prove it, then commit
   any repaired files before proving again. Command-only edits can reuse the same
   revision. Save settings and remember the project only after success. Preserve
   the user's files and show the failure if the retry fails.
4. **Define destination ownership.** Browse should select a parent. Validate the
   project name as one legal directory component, reject paths outside the parent,
   and create the child exclusively. Refuse existing destinations, including
   symlinks. Never automatically delete pre-existing files. Test collisions,
   traversal, Windows names and cancellation.
5. **Make AI selection work before opening a project.** All
   [default lanes](../../tools/factory/default_lanes.py) start disabled and the
   [initial controller](../../tools/factory/app_ui/server.py#L61) has no project.
   Specify how Handoff discovers available tools, handles missing tools or sign-in,
   and invokes the selected tool in the new folder. Separate this one-time choice
   from enabling agents for future work.

## Integration gaps

- **Proposal format.** [SetupAnswers](../../tools/factory/project_setup.py#L38)
  accepts checks, setup, tests and check_settings. Define a versioned JSON schema,
  including the mapping from check to checks, and decide where try and required
  programs belong. Validate types, arguments and HTTPS links before rendering.
  Test that editing and saving preserves arguments containing spaces and Windows
  backslashes. [project_contract](../../tools/factory/config.py#L182) alone does
  not validate this proposal.
- **First commit.** [Existing setup](../../tools/factory/project_setup.py#L186)
  adds local exclusions after proof. Install exclusions immediately after Git
  initialization, before generation or staging. Verify the staged files exclude
  prompts, proposals, Handoff metadata and credentials.
- **Returning users.** [Startup](../../tools/factory/projects.py#L162) reopens the
  last project. Expose **Start something new** in the
  [project switcher](../../tools/factory/app_ui/web/index.html#L35) as well as on
  the opening page. Preserve the busy check when agents are running.
- **Job lifecycle.** Define a job identifier, polling states and actions for
  dependency rechecks, proposal edits and confirmation, Git identity, repair,
  cancellation and recovery after interruption. Prevent duplicate submissions
  from creating multiple commits or consuming a second repair attempt.
- **Git preflight.** [check_repository](../../tools/factory/projects.py#L122)
  expects an existing directory and verifies a repository. Check Git availability
  before initialization. Distinguish missing identity from other commit failures
  and verify that global Git settings stay unchanged.

## Acceptance checklist

Use offline fake tools for automated coverage. Keep Roblox-specific expectations
in the manual scenario so the implementation remains stack-independent.

- [ ] Reject malformed proposals and shell operators. No unapproved command runs.
- [ ] Cover a fresh launch, a returning user and unchanged existing-project setup.
- [ ] Verify failed proof leaves no settings and cancellation preserves user files.
- [ ] Run the full gate with `python tools/gate.py all`.
- [ ] On Linux, generate a Roblox project with a concrete behavior such as checkpoints.
- [ ] Identify missing tools, install them manually and verify **Check again** detects them.
- [ ] Inspect the first commit for Handoff files and prove the checks on a clean copy.
- [ ] Break a tested behavior in a test revision and verify the check fails on that revision.
- [ ] Verify one AI repair produces a passing committed revision and a second retry is unavailable.
- [ ] Restart Handoff and verify the project reopens with the approved settings.
- [ ] Repeat through the Windows installer in the VM with spaces in the path and no
      Git identity. Studio is unnecessary for the checks.

## Suggested implementation order

1. Proposal validation and command approval.
2. Safe folder creation, Git initialization and local exclusions.
3. Pre-project AI discovery and generation.
4. Dependency detection and proposal editing.
5. Commit, proof, repair and settings persistence.
6. UI integration and interrupted-job recovery.
7. Linux and Windows acceptance runs.

## Repository notes

The plan was untracked at review time. Remove its closing permission note before
implementation. The plan itself cannot override the restriction on editing
`tools/` in [AGENTS.md](../../AGENTS.md). Resolve that scope explicitly when
authorizing implementation.
