<!-- Proposed 2026-12-21, revised after start-new-project-audit.md; not started. -->
# Plan: start a new project inside Handoff (HO-1), revised after the audit

Branch `feat/HO-1-start-new-project`, from `origin/main`. Opening an existing project works as it does now; starting a new one is optional. Revised on 2026-12-21 to answer every point in `start-new-project-audit.md`.

## What the person sees
1. **Start something new** is on the "Open a project" page and in the project switcher. The switcher keeps its busy check: no switching while agents work.
2. The person describes the idea, types a name and uses Browse to choose the folder to put it in. They pick an AI from the ones Handoff found installed and signed in. That choice is for this one run only; turning AIs on for later tickets stays on the Set up page.
3. Handoff checks that Git is installed, creates `<folder>/<name>`, runs `git init -b main`, and adds its working files to the local exclude list before anything is written.
4. The AI writes the starter files and a proposal in JSON: setup, checks, try, test patterns, check-settings patterns, and the programs needed (name, https link, version command).
5. Handoff looks for each program on the PATH without running anything. It then shows the whole proposal: every command exactly as it will run, the missing programs with their links, and **Check again**. The person edits it if they want, then approves it. Nothing proposed runs before that approval.
6. Handoff commits the starter and proves the checks on a clean copy of that commit. Settings are saved and the project is remembered only when that passes.
7. If it fails: the output is shown, and **Ask the AI to fix it** is offered once. That starts a new run with the original request, the current files, the approved proposal and the failure. The changed files go into a new commit, which is proved again. If the commands changed, they need approving again. If only the commands were edited, the same commit is proved again. After a second failure the files stay as they are, the failure is shown, and the repair button is gone.

## Safety
- The proposal is data, with a versioned schema (`version: 1`). It is checked for types, argument lists, https links and safe paths before it is shown. `checks` maps to `SetupAnswers.checks`, one command per line. `try` and the required programs are kept with the settings. Arguments with spaces or Windows backslashes survive editing and saving, and a test proves it.
- **The destination folder:** the name must be one valid folder name, Windows-reserved names included. The folder must not exist yet, symlinks included. It is created exclusively and must stay inside the parent folder. Handoff never deletes files that were there before.
- **Git name and email:** a missing identity is told apart from other commit failures, asked for in the app, and saved in this repository's own settings only. A test proves the global Git settings are untouched.
- No per-stack code: Roblox appears only in the manual run, never in the code or the tests.

## How a start runs
A start has its own id and moves through these states: creating, generating, needs approval, proving, repairing, failed, done. The actions are Check again, edit, approve, Git identity, repair and cancel. Pressing a button twice can't make a second commit or use up the repair. After a crash or restart, an unfinished start is shown with its folder kept, so it can be resumed or cancelled. Cancelling keeps the person's files.

## AIs before any project is open
Handoff starts with no project and every AI turned off. This step uses the existing tool check (`setup.py` / `lane_problem`) on the default AIs to list the ones that are installed and signed in, and runs the chosen one in the new folder. If none can run, it says which to install or sign in to.

## Code
- `tools/factory/new_project.py` (new): the proposal schema, folder and Git setup, finding programs, commit, proof and repair, and the state of each start.
- `drafting.py`: share the code that reads JSON from an AI's reply. `project_setup.py`: reuse `build_settings` and `prove_checks`, and add exclusions early.
- `server.py` / `projects.py`: endpoints to start a project and to send each action, with polling like drafting.
- `open.html`, `index.html` (switcher), `projects.js`: the forms, the approval view and the list of missing programs.

## Order
Proposal schema and approval; then the folder, Git and exclusions; then running the AI before a project is open; then finding programs and editing the proposal; then commit, proof and repair; then the page and resuming after a crash; then the Linux and Windows runs.

## Tests (offline, `fake_tools.py`)
- A bad proposal is refused, and so are shell operators. No command runs before approval.
- A first launch, a returning user, and setting up an existing project still working as before.
- A failed proof leaves no settings behind, and cancelling keeps the files.
- Folder names that collide, escape the parent, or are reserved on Windows.
- A missing Git identity.
- Two clicks can't make two commits, and there's only one repair.
- The full gate: `python tools/gate.py all`.

## Manual runs
- **Linux, with Studio through Vinegar:** a Roblox idea with real behaviour, such as checkpoints. Handoff lists the missing programs; I install them and Check again finds them. No Handoff files in the first commit. The checks pass on a clean copy, and they fail on a commit where tested behaviour is broken on purpose. One repair works and a second isn't offered. After a restart, the project reopens with the approved settings.
- **Windows VM, through the installer:** a path with spaces and no Git identity. Studio isn't needed there.

## Out of scope
Approving a change on this computer for a project with no remote, and launching the game with Try it. Both are next tickets.

## Needs your answer before I start
`AGENTS.md` on main says never to edit `tools/`, and this work is all in `tools/`. Your unmerged commit `e144fc7` limits that rule to ticket work. Either merge that commit first, or say directly that this session may edit `tools/`.
