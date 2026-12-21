<!-- Proposed 2026-12-21 by Claude; approved the same day with the decisions in §9. In progress. -->
# Plan: a brand-new user goes from nothing to a working project (HO-1 follow-up, Claude)

**Who it's for:** someone who already pays for Claude, ChatGPT or Google AI. They have no AI command-line
tool, no Git repository and no project, and they don't know what Git, YAML or a terminal is.
**Done means:** from the first launch, on Windows or Linux, they can make a project, see it run, ask
for one change, approve it and see the change, all without leaving Handoff.

I checked both audits against `feat/HO-1-start-new-project`, uncommitted changes included
(`new_project.py`, `new-project.js`, the `open.html` form, the `server.py` routes, `save_settings`,
`find_json(key)`).

## 1. Verdicts on the audit findings

### Accepted as written
- **No way to set up an AI before a project is open** (Neon 1.1, Codex first priority). Confirmed. The Set up
  tab exists only in `index.html`, and `NoProject` has no `setup_jobs`. `ai_choices()` drops the
  `help_url` it builds.
- **Disabled `<option>`s hide the reason** (Neon 1.2). Confirmed: `aiNote` only changes on `change`, and a
  disabled option can't be selected.
- **Plan labels dropped** (Neon 2.1). Confirmed: `ai_choices()` keeps neither `plan` nor `signed_in`.
- **Unknown sign-in looks ready** (Neon 2.3 + Codex 2). Confirmed. Gemini has no `status`, Docker or
  custom lanes return `"unknown"`, and a status check that times out returns `"unknown"` with no problem.
- **No separate refresh for AI tools** (Codex 1). Confirmed. **Check again** looks only for the
  project's own programs.
- **First-run API dispatch is broken** (Codex 3). Confirmed and worse than described. `do_GET` builds
  `views` by reading `controller.history` and `controller.setup`, so on `NoProject` even
  `GET /api/state` fails with an `AttributeError` before the route is checked.
- **Approval wording** (Codex 4). Accepted. The generating AI runs under its own permission mode, so
  the page must not say "nothing has run". It should say "none of the commands Handoff will use have run".
- **Jargon-first opening page, no way back, Windows-only placeholders** (Neon 3.1–3.3). Accepted.
- **Silent multi-minute waits** (Neon 3.4). Accepted, with elapsed time and stage only (see below).

### Accepted with changes
- **Turning the AI on for later work** (Neon: always on; Codex: unchecked opt-in). My call: a
  checkbox, **ticked by default**: "Use Claude Code for changes to this project". It stays a visible,
  separate choice, which is what HO-1 asked for. For a non-technical person, though, the AI that just
  worked is the obvious default. An unticked box would bring back Neon's dead end (open the project and
  land on Set up). The setting must survive `prepare_settings()`, which writes every AI as off on the
  first open.
- **Discovery latency** (Neon: 10–16 s; Codex: not reproduced). Both are partly right. The probes run at
  the same time, but the response waits for the slowest. `STATUS_TIMEOUT_SECONDS = 30`, so one stuck
  tool holds back the whole list. Fix: send each AI's result as soon as it arrives (or cache it and
  check again in the background, like `Controller._check_tools_in_background`). Neon's "Start submits
  early" is mostly wrong because `required` stops the form being sent. Disabling Start until an AI is
  ready is still the clearer behaviour.
- **Try command never runs** (Neon 3.5, Codex: out of scope). I'm moving a *minimal* Try into the
  essentials (see §3). A person who can't see their project run hasn't got a working project.

### Rejected
- **Widening what Antigravity may run** (Neon 2.4). Rejected, as Codex says. Handoff proves the checks
  itself, and the one repair covers an AI that couldn't check its own work. Labelling Antigravity
  "best for Python" would be catering to one stack, which the stack-agnostic rule forbids.
- **Fixing restarts in a plain browser tab** (Neon 1.4). Rejected for now. The desktop shell restarts on
  exit code 75, and a plain browser is the developer's path. One cheap line stays on the future list.

## 2. What both reviewers missed

1. **The first AI change can't be approved.** `_can_approve` needs a Git remote, and `publish()` refuses
   to run without one. A new project has no remote, so the first finished change stops at "Ready.
   Nothing has left this computer". The person can't approve it, merge it, or see it in their folder.
   The current plan lists this as out of scope, but it blocks the main goal.
2. **Installing an AI needs Node.js.** Every install button runs `npm install -g`. A non-technical
   Windows user has no Node, so they hit "Install Node.js first" with nothing they can do about it.
3. **The PATH is out of date after an install.** On Windows an installer changes the PATH in the
   registry, but neither the engine nor the Tauri parent sees the change. A restart through exit 75 keeps
   the parent's old PATH. So **Check again** (`shutil.which`) never finds Node, Git or the project's
   programs installed during the session, and installing an AI ends with "close Handoff and open it
   again". On Linux, `npm -g` with a user prefix (`~/.npm-global/bin`, `~/.local/bin`) is often missing
   from the PATH of apps started from the desktop.
4. **Git is checked too late.** It is looked for only after the person has typed an idea and pressed
   Start. Most Windows users don't have it.
5. **Set up writes into the home folder when no project is open.** `SetupJobs.test()` saves to
   `<root>/.factory/setup.json`. Reused before a project exists with `root = home`, it would write
   into `~/.factory`.
6. **The approval form asks questions a non-technical person can't answer.** "Test files patterns" and
   "Check settings: patterns no AI may change" mean nothing to them.
7. **Nothing guides the first change.** After **Open the project** the person lands on an empty board.
   Nothing says "describe your first change", and the factory may also need **Start**.
8. **Folder choice is unnecessary work.** Nothing fills in a sensible place for new projects, so
   everyone must find **Browse**.

## 3. Essential onboarding fixes (this ticket's scope)

Ordered so each one can be shown working before the next.

**E1 · First-run engine routes (backend).** Build `GET` views lazily so `NoProject` answers state
requests. Add a project-less `SetupJobs` (catalog AIs + `DEFAULT_LANES`, root = home, test results
under `settings_folder()`). Expose `/api/setup/*` without a project and refuse every route that needs
one, with tests for each.

**E2 · "Get ready" panel on the opening page.** One checklist, shown before the idea form:
- *Git* found, or the official download link, plus how to get it on Linux.
- *An AI you pay for*: cards, not a `<select>`. Each card shows the label, plan ("Uses your ChatGPT
  plan"), state (ready / not installed / not signed in / **couldn't confirm sign-in**) and one next
  action (Install, Sign in, Test it, Guide). Reuse `setup.js` card code and `SetupJobs`; don't copy
  them.
- *Refresh* re-checks both without clearing the idea, name or folder.
- An unverified AI can be used only after **Test it** passes (`test_lane`, already in setup.py).

**E3 · Installing without Node.** Each catalog tool can name a fixed per-OS installer: the vendor's
official native installer where one exists (Claude Code and Codex publish them; check the exact
commands at implementation time). Otherwise it falls back to npm, and if npm is missing too, to "Get
Node.js" with its official link. The commands live only in `CATALOG`, never come from a model, and
still run only on a button press.

**E4 · Fresh PATH.** One helper used by every `which`: on Windows it reads the current user and system
PATH from the registry; on Linux it adds known user bin folders. It feeds AI detection, **Check
again**, Git detection and `run_cmd`. A test with a fake registry or folder proves that a program
installed after launch is found.

**E5 · Two clear paths.** The opening page leads with **Start a new project** and **Open a folder I
already have** side by side. Start leads when there are no recent projects. Add a "Back to
<current>" link, drop the jargon from the lede, and use a neutral placeholder. Fill in a default
parent folder (`~/Handoff Projects`, created on first use) so Browse is optional.

**E6 · Plain-language approval.** Above the form, a summary: "To check it, Handoff will run: `npm
test`. To start it: `npm run dev`. It needs: Node.js (found)." Every command is still shown exactly.
Test-file and protected-file patterns move under **Advanced**, still editable. The wording is fixed
as in §1.

**E7 · Progress you can trust.** Show the stage (writing / checking on a clean copy / fixing), the
elapsed time, and "you can leave this open; Cancel keeps your files". No live AI output in this
ticket.

**E8 · Carry the AI over.** The default-ticked "Use <AI> for changes to this project" saves that lane
as on, in Handoff's own settings for the project, when the start is done. The first open must not
switch it off.

**E9 · Approving on this computer.** When there is no remote, **Approve** merges the commit that passed
the checks into `main` locally. It is a fast-forward only, and refused if `main` moved or the working
folder has uncommitted changes. The button says "Approve: add to my project". Pushing to GitHub stays
an option on Set up. This is the change the current plan defers; I propose bringing it in.

**E10 · Try it (minimal).** A **Try it** button on the project page runs the approved `try` command in
the project folder, separate from Handoff, with its output in a panel and a Stop button. It uses
words only, no shell, and only what was approved. There is no launcher per stack.

**E11 · First-change guide.** After opening a new project, the empty board shows one prompt: "What
should change first?" It uses the drafting already in the app, says whether **Start** is needed, and
points to the review step.

## 4. Future enhancements (not this ticket)
- Live stream of what the AI is doing while it writes; token/plan usage shown per start.
- Restart handling for a plain browser tab ("restarting onto X; if nothing happens, start Handoff again").
- Templates or examples for the idea box; a second repair attempt; more than one AI writing.
- Installing project programs (Node, engines) from inside Handoff instead of linking to them.
- Connecting a new project to GitHub from the app.

## 5. The whole experience, start to finish (what testers should see)
1. First launch → "Start a new project" leads. The Get ready panel shows Git ✓/✗ and AI cards with plan labels.
2. They pick the card for their subscription and click Install. A native installer runs, or there is a
   guide link. Then Sign in opens the browser, and the card turns Ready (or "couldn't confirm" → Test it → Ready).
3. They describe the idea and name it. The folder is filled in. They press Start and see the stage and timer.
4. The approval screen gives a plain summary: missing programs with links, and **Check again** finds
   them without a restart. They approve; the checks pass on a clean copy; "Use <AI> for changes" is ticked.
5. Open → the project page → **Try it** shows the project running.
6. "What should change first?" → the AI makes the change → the checks pass → **Approve: add to my
   project** → Try it again shows the change.

## 6. What stays exactly as it is
Opening an existing folder and its setup form; the busy check on switching; nothing proposed runs before
approval; settings kept outside the project; proof on a clean copy before saving; one repair; restart
recovery and cancelling that keeps files; no stack-specific code. Every current `test_new_project.py`
test stays.

## 7. Tests and manual runs
- Offline, with fake tools: every `NoProject` route; per-AI results that arrive one at a time; an
  unknown sign-in needs a passing test before use; installer choice per OS, with npm fallback and the
  no-Node message; fresh-PATH lookup; the default-ticked AI survives the first open; local approve as a
  fast-forward only (refused when `main` moved or the folder has changes); Try runs only the approved
  words.
- `python tools/gate.py all`.
- **Windows VM through the installer:** no Node, Git or AI tool. Spaces in the path, no Git identity.
  Do the whole §5 run without a terminal.
- **Linux (Studio through Vinegar):** the Roblox scenario from the current plan, plus §5 steps 5–6.

## 8. Decisions (answered 2026-12-21)
1. E9 and E10 are in this ticket, each a milestone that can be tested on its own.
2. Official vendor installers are allowed: fixed, reviewed catalog commands, started only by a button
   press, checked against current vendor docs. No silent installs, no model-written install commands,
   no automatic sudo or UAC. Manual guidance stays as the fallback.
3. The chosen AI is on by default through a visible, ticked checkbox that can be unticked. Turning it on
   never starts work.
4. This session may edit `tools/` and `tools/tests/` for this work. `e144fc7` is not merged and
   `AGENTS.md` is unchanged. Other protected files stay as they are.

## 9. Added after approval (from Codex's review)
- **E12 · Drafting for any kind of project.** `drafting.py` templates and the example ask for a
  `pandas.DataFrame` function and name `app/profiling.py`. Make every template and example neutral, and
  tell the AI to follow the project's own AGENTS.md.
- **Try it in the real folder.** The proof installs the setup in a throwaway copy, so the project folder
  has none of it. Try runs the approved setup commands in the project folder first, again only when the
  commit changed since the last Try. It uses only approved words. One run at a time; Stop ends the whole
  process tree; switching projects or closing Handoff stops it.
- **Approving locally.** It applies exactly `ready_commit`, fast-forward only. It is refused when the
  branch moved, when `main` moved, or when the folder has uncommitted changes to tracked files. Approving
  a tests ticket brings in the feature it covers and marks both done. Projects connected to GitHub keep
  their current behaviour (push and pull request).
- **Only one AI.** An end-to-end test turns on just one AI and runs: draft, implementation and tests by
  the same AI, review, then local approval.
- **Authentication tests stay contained.** AI tests run without a project in a temporary folder.
  Results go to Handoff's settings folder, never to the home folder or a project.

## 10. Milestones
M1 routes without a project, plus project-less SetupJobs · M2 fresh PATH · M3 vendor installers ·
M4 opening page (Get ready, two paths, approval summary, progress, AI checkbox) · M5 local approval ·
M6 Try it · M7 stack-neutral drafting and the first-change guide · M8 gate, end-to-end and desktop
check.
