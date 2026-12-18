# Handoff product audit: can the first tester use it?

Lighter pass, 2026-12-18. Read from the code, README and plans on branch `test/A1-regression-suite`.
No app run and no AI quota spent. Items marked *assumed* still need checking with the tester.

## Verdict

**The first tester cannot use Handoff on his Godot game today without the owner doing the setup.**
He is an intern-level, not very technical Godot user. Every step before the first ticket assumes a
Python developer working inside the data-factory repository. The engine itself is fine for him.
What he lacks is a way in.

- **Vibe coders** (no git, no terminal): same blockers as him, plus they cannot read a diff to
  approve one. The product only works for them once "Try it" exists (P-plan) and setup is automatic.
- **Veteran programmers:** they can get it running, but the question they will ask is "why not
  Claude Code plus my own CI?". The one answer only Handoff has is *the AI cannot mark its own work
  as done*, and that is now real for Python (17 false-ready tests). It is not proven for Godot.

## What the Godot tester hits, in order

1. **No way to point Handoff at his game.** `data-factory app` runs on the data-factory folder
   itself (`config.py:10`, `ROOT = Path(__file__).parents[2]`). Only the desktop `serve` command takes
   another folder, and there is no "Open project" in either UI. *Blocker.*
2. **His project must contain Handoff's files.** The gate is run as `tools/gate.py` inside the
   project, so `tools/`, `factory.yaml`, `AGENTS.md` and a Python setup would have to be copied in.
   An intern will not do this, and it mixes Handoff into his game's git history. *Blocker.*
3. **Install steps are terminal-only:** git, uv, `uv sync`, then `pip install gdtoolkit==4.5.0` and a
   Godot *console* build on PATH named `godot` (`docs/stacks/godot.yaml`). On Windows the console
   build is a separate `.exe` and PATH editing is the classic intern trap. README also says
   "WSL 2 recommended on Windows", but a Godot window will not open from WSL easily. *Blocker if he
   is on Windows (assumed).*
4. **Fixed folders and a test runner he does not have.** The profile expects `game/`,
   `game/tests/` and `res://tests/run_tests.gd`. Most small Godot projects keep `project.godot` at the
   root and have no tests at all. With no tests, the "test" check proves nothing and "ready" only
   means "it parses and runs for 120 frames". *Blocker for trust.*
5. **The AI is told it is writing pandas code.** `AGENTS.md`, the prompt
   (`model.py`, "run: python tools/gate.py test") and the drafting template (`drafting.py:37`,
   "pandas.DataFrame") are all Python-specific, so drafted GDScript tickets will be wrong or
   confused. *Painful, burns tokens.*
6. **Protected files do not cover Godot.** `PROTECTED` names `pyproject.toml`, `uv.lock` and
   `tools/*`; nothing protects `project.godot`, `export_presets.cfg` or the test runner, so an agent
   could switch tests off by editing them. The new `stack.protected` list can fix this with data
   alone. *Painful, cheap to fix.*
7. **He cannot approve.** New users get `remote: local-only`, so Approve is disabled until GitHub
   and `gh` are set up, and the desktop UI has no Approve button at all. *Blocker.*
8. **Words he does not know:** lane, gate, worktree, `kind:impl`, ticket, stack profile, PR.
   The plan already says these should not be needed. *Painful.*
9. **No way to see the change.** He will judge work by playing the game. "Try it" (open the changed
   scene in its own window) is planned but not built. *Painful: without it he approves blind.*

## Smallest path to put it in his hands (estimates, not measured)

The plan's long-term answer (the AI proposes the setup, P-milestones) is right but large.
For one tester, a **concierge setup** gets him started this week:

1. **Owner sets up his project once, by hand** (about 2 hours): a Godot stack profile with his real
   folders, `protected:` for `project.godot`, `export_presets.cfg` and the test runner, a GDScript
   `AGENTS.md`, and a tiny test runner with 2 or 3 real tests from his game. Leaves no Handoff
   code in his repo if item 2 below lands first; otherwise vendor `tools/` on a separate branch.
2. **Run the gate from Handoff, not from the project** (about half a day). Needed for Next.js anyway,
   and the audit already recommends it.
3. **`data-factory app --project <folder>`** (about 1 hour): the CLI flag only; a folder picker
   in the app can come later.
4. **Approve that merges locally** for a solo project (about half a day): fixes item 7 without GitHub.
5. **Stack-neutral prompt and drafting text** that read the language from the profile
   (about 2 hours).
6. **A 20-minute test script** for him: open his game, describe one small change in plain words,
   watch it build, open the game, approve or put it back. Write down every place he asks a question.

Later, not for his first session: the AI-proposed setup, a Godot console finder, "Try it", the
desktop Approve button, and plain words throughout the UI.

## Questions for the tester before setup

- Windows, macOS or Linux? Which Godot version, and the standard or .NET build?
- Does his game have any tests? Is it in git, and on GitHub?
- Which AI does he have: Claude Pro or Max, or another?
- What would he ask an AI to do first? Use that as the first ticket.

## What this pass did not do

No run of the app, no clean-machine install, no persona think-alouds and no competitor
comparison. The architecture audit (`reports/Handoff architecture audit.md`) covers the
competitors and the security gaps.
