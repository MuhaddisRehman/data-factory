# Handoff onboarding: continuation after the quota handoff

On 2026-12-21 Claude (in Claude Duet) continued HO-1 from Codex's checkpoint
`checkpoint/HO-1-duet-onboarding` (b8b4801) on `claude/HO-1-onboarding-continued`,
following [the approved plan](../docs/plans/start-new-project-onboarding-claude.md), sections 8–10.
Nothing here is merged into `main`.

## What was finished

| Milestone | State | Where |
| --- | --- | --- |
| Failing local approval test | Replaced: a local-only project can now be approved, sends nothing, and the old no-send guarantee is still asserted | `tools/tests/test_approval.py` |
| Cross-module test import | `WithFakeAI` and its constants moved to `tools/tests/support/new_project.py` | `test_boundaries` passes |
| M1 routes without a project | Kept from the checkpoint | `server.py` `NoProject` |
| M2 fresh PATH | Kept from the checkpoint | `paths.py` |
| M3 vendor installers | Rechecked against the vendors' pages (see below) | `setup.py` `CATALOG` |
| M4 opening page | Two paths, Get ready with Git and AI cards, Check again keeps typing, Start waits for a ready AI and Git, default folder, plain approval summary with patterns under Advanced, stage and elapsed time, ticked "Use <AI> for changes" box, Back link | `open.html`, `open.js`, `new-project.js`, `ai-steps.js` |
| M5 local approval | Uses PR #17's trusted approval (merged into this branch on 2026-12-22): approving moves main to exactly the checked commit and refuses when the branch, main or the checks changed. The button says "Approve: add to my project". The checkpoint's own `apply_locally` was removed. | `approval.py`, `controller.py`, `app.js` |
| M6 Try it | Runs only the approved `try` words, setup first and only when the commit changed, one run at a time, last 200 lines kept, Stop ends the process tree, closing or switching projects stops it | `try_it.py`, `try.js` |
| M7 drafting and first change | Templates and placeholders name no stack and tell the AI to follow AGENTS.md; an empty project opens on its board with "What should change first?", which says whether Start is needed | `drafting.py`, `index.html`, `app.js` |
| M8 one AI end to end | Draft, implementation and tests by the same fake AI, checks, local approval, Try it | `tools/tests/test_one_ai.py` |

Also: an AI test passed on the opening page counts in every project (and the other way round) when the
command is identical; results live in Handoff's settings folder. The factory tests now default
`HANDOFF_HOME` to a throwaway folder, so they never write into the real settings folder.

## Checks run

- `python tools/gate.py all`: lint, format, 28 tests, smoke and protect all pass.
- `python -m unittest discover -s tools/tests -t .`: 440 tests pass (415 at takeover, 2 failing).
- The opening page and the project page were driven in jsdom against a live engine with no
  project and a fake Claude: start, approve, done, open, the first-change guide and Try it output.

## Installer commands (checked 2026-12-21)

- Claude Code: `curl -fsSL https://claude.ai/install.sh | bash` and `irm https://claude.ai/install.ps1 | iex`
  match code.claude.com/docs/en/setup. No administrator rights needed.
- Codex: `curl -fsSL https://chatgpt.com/codex/install.sh | sh` and the PowerShell `irm … | iex` form
  match the Codex README.
- Antigravity: the POSIX command matches its getting-started page. Its install page shows the Windows
  script downloaded first and run with `-File` (and `--skip-path`); Handoff pipes it to `iex` with no
  flags. Not tried on Windows.

## Not verified

- No desktop build or run, no Windows VM and no Linux desktop session: the §5 walkthrough without a
  terminal, spaces in paths, no Git identity, and the Roblox/Vinegar scenario are all untested.
- No real installer, sign-in or AI ran. `claude auth status`, `codex login status` and
  `agy login --status` behaviour comes from the catalog and docs only.
- The pages were checked in jsdom, not a real browser or the Tauri web view: layout, focus,
  the dialog and dark mode were not seen.
- Try it on Windows (process groups and `taskkill`) and a project whose try command never ends
  in the desktop app.
- Local approval follows PR #17: unsaved edits in the project folder are kept and the merge goes ahead, and Git refuses only when the approved work would overwrite one. Plan §9 asked for a refusal on any unsaved change to a tracked file; that difference is deliberate and untested by a person.
  this right after their first change; a smoother path needs a pause in the dispatcher.
- `desktop/` frontend and Rust tests were not run (nothing there changed).

## Overlaps

- PR #17 (`feat/trusted-approval`) is merged into this branch, so its approval is the one kept. Merge #17
  first; this PR's diff then shrinks to the onboarding work.
- PR #18 (`feat/in-app-updater`) is merged into main and touches none of these files.
- The local Claude Code session on `feat/HO-1-start-new-project` edits the same files in its own
  working tree. Keep one writer.

## The opening page in a small window

The app's shell keeps the page itself from scrolling and lets its panels scroll. The opening page has no
panels, so on a short window its lower part was cut off and could not be reached. It now scrolls, and
narrows to fit a small window. Its forms no longer bring back text from an earlier visit.
