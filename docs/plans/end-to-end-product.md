# End-to-end product: plan

Proposed Wed 2026-12-16 and audited twice that day (see "Audit" and "Second audit"). The
smaller first version in "CTO review" is chosen; its work has not started. This is the main track. The animated workshop
([workshop-desktop-app.md](workshop-desktop-app.md), scene milestones) is **cut for now** (user, 2026-12-18):
no scene or art work until the first testers have used Handoff. The engine work it produced stays.

## Goal
Someone who has never used a terminal installs Handoff, describes what they want, and ends with a
working product, without leaving the app or typing a command.

**What decides every design choice, in this order** (user, 2026-12-16):
1. **Reliable:** the work is really done, and Handoff can show it. Never traded for tokens.
2. **Predictable:** the same steps every time, decided by code.
3. **Few tokens:** the cheapest way that still meets 1 and 2.

## Proof, not promises
Nothing an agent says about its own work counts. Its summary is shown as "the agent says", apart
from what Handoff checked. Bugs 1, 8 and 10 are this failure in Handoff itself: it said "ready" with
no work saved. They are fixed first.

**For each ticket**
1. **Tests first.** The agent turns each acceptance line into a test before writing code. Handoff runs
   them and they must fail, which shows the feature is not there yet. Then it locks them.
2. **Build.** The same session continues and writes the code. It cannot change the locked tests; if one
   is wrong it must say so, and the person decides.
3. **Check in a clean copy** made from the saved commit, so nothing left on the agent's side can help.
   The new tests must now pass, and everything that passed before must still pass.
4. **Break the code on purpose.** The tests must notice. If not, that line is "not proven".
5. **Look for shortcuts,** by program: skipped or deleted tests, weakened settings, "TODO" or empty
   functions, values copied from the tests, files changed outside the ticket.
6. **Run the real product:** it starts, the changed page loads, no errors appear, and the "What to
   try" steps run in a real browser where possible, with a screenshot.

**Each acceptance line gets its own result,** with a link to the evidence: *Proven* (test failed
before, passes after, notices broken code), *Shown* (seen in the running product, no test), or *Not
proven*. "Ready for review" needs every check that ran to pass. Lines that are not proven are
listed at the top, never hidden behind a green tick. If no check ran, the result is "not checked".

**What this cannot prove:** that the ticket was understood correctly. One model writing both tests and
code can misread it twice. So the tests are shown in plain words, the person tries the change, and
hard or risky tickets (money, sign-in, permissions, deleting data) get tests from a different model,
even though that costs more.

**Main measure: false "ready".** How often Handoff says a change is ready and it is not, found by hidden
tests or by the person. Target for the first version: none in the benchmark, and every one
reported by a tester becomes a new check.

## Tokens and predictability
**Our own pilot says we are not there yet** (README, one run each, so not proof). Same goal, all 9/9:

| Setup | Cost (list-price equivalent) | Sessions |
|---|---|---|
| A: plain Claude, one session | $0.58 | 1 |
| B: Handoff, Claude only | $1.80, about 3 times A | 4 |
| C: Handoff, Claude and Codex | $0.98 | 4 |

The testers have only Claude, which is setup B. Each session in B wrote about 49,000 tokens to the cache, close to
the 56,000 of A's single session: the repeated start is the main suspect, not the coding.

**Token rules**
1. **One ticket, one session.** Split only when the work is too big for one, never by default.
2. **Programs before AI.** Formatting, checks, finding files, status changes, retries, choosing the
   model and summaries of failures cost no tokens.
3. **Tests without a second session by default.** The same session writes tests first, they are locked,
   then it writes the code (see "Proof, not promises"). Hard or risky tickets always get a second
   model. This replaces the separate tests ticket as the default.
4. **No extra AI calls around the build.** Simple rules check the ticket first; the agent asks its
   question and writes "What to try" inside the same session. The project setup is worked out once
   and saved.
5. **Start small.** Load only what the ticket needs: not the user's other connectors, skills or global
   instructions unless the project needs them. Measure this first.
6. **Retries continue the same session** with only the failure, instead of reading the project again,
   if a measurement shows that is cheaper.
7. **Cheapest model that passes,** moving up only after a failed check.
8. **A limit per ticket.** At the limit it stops, saves the work and asks.
9. **Show it:** tokens and cost per approved change on every card, failed tries included.

**Predictability rules.** AI output will vary; everything around it should not.
- A fixed path: ticket ready, build, check, (one or two fixes), try, approve. Code decides each step;
  no AI chooses what happens next.
- AI is used in three places only: the project setup (once), the build, and fixing a failed check.
- "Passed" is decided by programs. No AI judges another AI's work.
- Every run saves what is needed to explain it: starting commit, exact instructions, model and tool
  versions, settings, each check's result, and why that model was chosen.
- The first version picks models by fixed rules. Learned routing draws random samples, so it stays
  off until there is enough data, and then logs its reason and random seed.

**Gates for the first version,** on the same tickets with several runs of each, Claude only:
1. Reliability: no false "ready" in the benchmark, and fewer wrong results than plain Claude Code.
   The tickets must be hard enough for plain Claude to fail some; the pilot's were too easy (all 9/9).
2. Then cost per *correct* change, failures and redone work included. The aim is no more than plain
   Claude Code. If proof costs more, show how much; never drop a check to win on cost.

## Where a user gets stuck today
| Step | Today | Gap |
|---|---|---|
| Install | clone, `uv sync`, run a command | no installer |
| Choose a project | always this repository (`config.ROOT`) | cannot open or create one |
| Connect AIs | Set up page, on `feat/app-setup-wizard` | merged locally; no OmniRoute |
| Describe the idea | "Draft it" writes one ticket | no plan for a whole product |
| Build | works: lanes, gates, retries, handover | no live output |
| Review | "branch ready; open the PR manually" | cannot try the change, see a diff, approve or merge |
| See it run | nothing | no Run button or preview |
| Change something | write a new ticket | no "change this" from the preview |
| Ship | nothing | no export or publish |

## Decisions
- **Main interface:** the Handoff page (`app_ui/web`), not the scene. The Tauri shell can wrap it
  later for the installers.
- **Engine work already on `feat/ws-1-desktop-workshop`** (sessions, event stream, `serve`) is kept.
- **Subscriptions stay on their own CLIs.** Claude Code, Codex and the others sign in and run as
  they do now. OmniRoute serves API keys, free providers and local models. Sending a consumer
  subscription through a proxy may break that provider's terms.
- **No per-stack code** (2026-12-18). A project gives three commands, `setup`, `check` and `try`,
  plus tests and check-settings patterns (see "Their projects"). The AI may propose them; the
  engine checks their format and runs them as argument lists, never through a shell or `eval`.

## Try a change before approving it
Required by the user on 2026-12-16: whoever approves a change must be able to use that exact change
in the app, not only read a diff.

- **Every finished change has a "Try it" button.** It starts that change's saved version in its own
  copy, on its own port, and opens on the screen that changed.
- **Before / After** switches between the product without and with the change. Both run from saved
  commits, each with its own copy of the sample data, so trying things never touches real data.
- **"What to try"** sits beside the preview: two to four steps and what should happen, based on the
  ticket's acceptance list. The building agent writes them with the start page as a small data file.
  Handoff treats it as data: it checks the format, allows only a path inside the preview, shows the
  steps as plain text and runs nothing from it.
- **Handoff loads the start page first.** If it does not start or load, the card says so and
  Approve is not offered as if it had been tried.
- **Three answers:** Looks good, Change something (a note goes back to an agent with the page it
  was written on), Remove this change. The code diff is there too, closed by default.
- **Changes with no screen:** a command-line tool gets a form and shows its output; a function or
  API gets an example input with before and after results. If nothing can be shown, the card says so
  and lists the checks that passed in plain words.
- **Approval belongs to the exact commit tried.** If it changes afterwards, it must be tried again.

## Testers
Required by the user on 2026-12-16: three or more people use Handoff themselves, test it and ask
for features. They start after P4, not at the end.

- **Who they are (from the user, 2026-12-16):** they use Windows, pay for Claude,
  write code and use Jira.
- **Install:** one Windows download. Unsigned at first, so Windows warns on first open; the invite
  shows what to press. Tried on a clean Windows machine before it is sent.
- **They let their own AI do the setup** (seen with the first tester, reported 2026-12-22: Claude did
  it from the start). So setup must also work for an AI: one page of instructions
  (`docs/SET_UP_WITH_AI.md`) and one command (`data-factory setup`) with the same rules as the app.
- **Their own repositories:** they will probably open existing projects, so P3 does "open a folder"
  before templates. Nothing changes their main branch until they approve. The code diff is one click
  from the preview.
- **One AI each:** bug 2 would stop every feature ticket they create.
- **Not proof for non-coders:** the goal still needs a separate test with someone who does not code.
- **Their own AIs:** each tester connects their own subscription or key. The owner's logins and keys
  are never shared or bundled. OmniRoute is not needed for this group.
- **Permission:** `LICENSE` allows Licensed Users with written permission, so each tester gets a
  short written one (who, what for, until when). New terms can wait for a public release.
- **Send feedback, inside the app:** "Something is broken" or "I'd like it to...", a note and an
  optional screenshot. It shows exactly what will be sent before sending. App version, system and
  recent error are included; project code, prompts, keys and file paths are not, unless added.
- **Feedback stays private.** This repository is public, so feedback never becomes a public issue by
  itself. It goes to a small private inbox that the owner reads; with no connection it is kept and
  sent later. No usage tracking.
- **Requests to work:** the owner turns a request into a ticket in Handoff, and the tester sees
  "planned" or "done in version X".
- **Updates:** the app says when a new version is ready and installs it on a click. Projects and
  settings survive updates, which needs a version number in the saved files and a test.
- **What to learn:** give everyone the same first task, and note where each one gets stuck, whether
  they finish without help, and what they ask for. Fix blockers before adding features.

### Their projects: one contract, no per-stack code
**Handoff knows no stacks** (user, 2026-12-18): it must not cater to each developer's own
setup. A project tells Handoff three commands, and Handoff runs them as black boxes. It reads only
their exit code and a short tail of their output:

- `setup`: make a fresh copy ready, for example `npm ci`. It may be empty.
- `check`: exit 0 means the change passes, for example `npm test && npm run lint`, or
  `godot --headless --path . -s tests/run.gd`.
- `try` (optional): start the app or game so a person can use it. It gets a port when one is asked for.

With them come two lists of file patterns: **tests** (`**/*.test.tsx`, `tests/**`) and **check
settings** (`package.json`, lock files, `project.godot`, test runner, lint config). Commands are
argument lists, never run through a shell or `eval`.

**First open of a project:**
1. The user's own AI reads the project and proposes the contract as data. It is a proposal, not
   code to run.
2. Handoff checks the format, shows it in plain words, and the user confirms or edits it once.
3. Handoff runs `setup` and `check` on a clean copy of the untouched project. If `check` fails
   before any AI has worked, it says so: the project's checks are broken. It does not blame the
   first ticket.
4. The confirmed contract is saved outside the project, in the user's app data, and reused. It
   can be viewed and edited in the app. No Handoff files are added to the user's repository.

**Protection without knowing the stack** (all in Handoff's own code, 0 tokens):
- The check runs on a clean copy of the exact commit (done in A1, `_run_gate_on`).
- Before `check`, Handoff **rejects** any change to a file that matches the confirmed **check
  settings** patterns, and any change by an implementation ticket to a file that matches the
  **tests** patterns, whatever the language. It rejects rather than restores: the AI is told what it
  did wrong and must undo it, and a restored edit would be hidden from both the AI and the reviewer.
  A tests ticket keeps its own test changes. (Done in P3: `tools/factory/checks.py`.)
- Changed files outside the ticket's list are highlighted at approval, not silently accepted.
- The prompt names no language. It says: read the project's own `AGENTS.md`, `CLAUDE.md` or
  README, and "the check is: <command>".

**What Handoff can and cannot promise:** it proves that *the project's own checks* passed on exactly
this commit and that the AI did not change them. It does not prove the code is good. A project with
no tests gets "it builds and runs, nothing else is checked", and Handoff offers "add a few tests"
as the first ticket.

**What this removes from the codebase:** `tools/gate.py` run from inside the project, the
Python-only names in `PROTECTED`, `{python}` (bug 14 goes away with it), the pandas drafting
template, `docs/stacks/godot.yaml`, and any plan to hand-build a Next.js or Godot profile.
Handoff's own repository keeps its Python contract as its own project, like any other user.

**Auto is the default** (user, 2026-12-16): opening a project asks once, "Let Handoff work
automatically in this project?", and says plainly that agents can run commands and install
libraries on this computer. After that there are no prompts per command or per library. An
"ask me first" setting exists for anyone who wants it.
The Claude lane moves from `acceptEdits` to `--permission-mode auto --permission-prompts none`.
Anthropic's docs list auto for all plans, but a company admin can turn it off, so Set up must test
it and explain. One real run is still needed, which uses quota.

Fixed in code, even on auto: agents cannot edit the checks or their own feature's tests, Handoff
puts no secrets in prompts, and main changes only when the user approves. A separate copy is not a
sandbox: an agent on auto can reach other files, so the CLI's own safety mode stays on.

**What the proposing AI must get right, and what to test on one real Next.js and one real Godot
project.** These are test cases for the proposal, not features to build:
- Next.js: the package manager from the lock file; tests beside the code (`button.test.tsx`) caught
  by the tests patterns; `setup` reuses an install keyed on the lock file hash, because a fresh
  `npm ci` per check costs minutes; `.env` is not in git, so the user chooses which values `try`
  gets, and they never go in a prompt.
- Godot: the path to the Godot console program, which differs per computer and is saved with the
  contract; the project's real folders; a project with no tests gets a smoke `check` (run headless
  for a few seconds, fail on `SCRIPT ERROR`); `try` opens the game in its own window with separate
  save data.
- Scene files (`.tscn`) and lock files conflict easily, so two tickets that list the same one never
  run at once. This rule is about files, not about Godot.

### Unclear or badly made tickets
Raised by the user on 2026-12-16. Today nothing checks a ticket before work starts. An agent that
stops to ask something counts as "no changes": it is retried, then marked as needing a person.

- **Check before building.** Simple rules catch empty or very short tickets. Then the building agent
  itself sorts the ticket first, in the same session, so there is no extra AI call:
  - *Clear:* build it.
  - *Small gaps:* fill them from the project's existing code and style, build, and list each
    assumption on the change's card beside Try it, where it can be corrected.
  - *A real decision is missing* (two sensible readings give different products, or it touches
    money, deleting data, permissions or private data): ask.
  - *Too big:* propose smaller tickets. *Already done, or contradicts another ticket:* say so.
- **Asking:** at most three short questions with suggested answers and "You decide". Other tickets
  keep going meanwhile. Nothing waits silently: the ticket shows "Needs your answer".
- **Asking midway:** an agent may stop with a question as a small data file. That is its own result,
  not a failure: no retry is used, its work is saved, and it continues from there once answered.
- **The ticket can still be wrong after building.** Try it shows that; "Change something" updates
  the acceptance list too, so the tests follow what the person really wanted.
- **Jira:** the original text is never changed. Added details stay in Handoff; questions can be posted
  as a comment for the ticket's author, only when the user presses the button.
- **Failure has a reason:** after failed attempts the card says whether the code or the ticket looks
  like the problem, so a person is not sent to debug an unclear request.
- Ticket text stays data: a ticket cannot switch off checks or change the rules.

### Models and limits
Required by the user on 2026-12-16: one AI offers several models, and limits can differ per model.

Today: a lane is one command. Claude's and Codex's lanes name no model, Antigravity's is fixed to one, and
the Set up page has no model choice. Lanes can share an `account`, but each has only one, every
limit rests the whole account, and the rest is a fixed 60 minutes.

- **Connect once, then choose models.** Each AI has one sign-in and a list of models under it, each
  with its own switch. The list comes from the tool where it can (`agy models` works); for Claude,
  the aliases `haiku`, `sonnet` and `opus`. Test it checks that the plan includes a model.
- **Auto picks the model.** Start: easy work to the small model, medium to the middle one, hard to the
  large one. Later, with enough data, learned routing scores each model, not each AI. A ticket can be pinned to a model.
- **Move up after failure.** If a small model fails its checks, the next try uses a larger one, starting
  from the work so far, instead of asking the person.
- **Limits are nested.** A model can count against several: for example Claude's shared limit and a
  separate one for a model family; Antigravity has one group for Gemini and one for Claude and GPT,
  each with five-hour and weekly limits (antigravity.google/docs/cli/commands/usage). Only the limit
  that was hit rests, so other models keep working.
- **Use the real reset time** when the tool reports it, and the fixed wait only when it does not.
- **Scores follow the real model.** An alias can move to a newer model, so each run records the model
  actually used, or the one asked for when the tool does not report it.
- **Tests for hard or risky tickets:** a different model writes them when one is available (decision 2).
- Still to check on real output: how each tool words a model limit and its reset time.

### Container mode (Docker)
An option in the one question per project: "Keep agents in a container". Auto works the same inside.
- **Exists:** `isolation: docker` wraps the agent: only the ticket's copy is mounted, no root, limits
  on memory, CPU and processes. The image has never been built or tried with a real lane.
- **Gap:** only the agent is confined. Checks run on the computer itself, and so would previews,
  and both run AI-written code. In container mode installs, checks and web previews run inside too.
- **No commands:** Handoff finds Docker, gets the image, and does the sign-in from the Set up page
  (a container has its own sign-in). Today all three are typed by hand.
- **Image:** the current one is made for this Python project. Use a base image with the AI tools and
  add what the project's profile needs. Handoff builds it on the user's computer (see Anthropic's
  rules), with no typed commands.
- **Windows:** needs Docker Desktop with WSL 2. Libraries stay in a Docker volume, because Linux and
  Windows builds differ and shared folders are slow.
- **Godot:** checks can run inside; the game window for Try it opens on the computer, and says so.
- **Limits, stated in the app:** the network stays open, because the AI needs it, and the agent can
  still read the project and its own sign-in. Protected, not perfectly sealed.
- **Default:** preselected when Docker is ready, never required. If container mode is on and Docker
  is not running, work waits; it never falls back to running outside.

### Jira
An adapter exists (`JiraQueue`), but it was built for a team that sets it up by hand and, per
`docs/TEAM.md`, has never run against a live Jira site.

Today:
- Sign-in is only `JIRA_EMAIL` and `JIRA_API_TOKEN` environment variables; without them the app exits.
- It sees only issues labelled `factory`, reads difficulty, kind and dependencies from special
  labels, ignores Jira's own "blocks" links, and reads only the first 100 issues.
- Status names must match the settings exactly, or moving an issue fails.
- **Bug 7:** "Put back" on a ticket that needs a person does nothing lasting: the
  `factory-needs-human` label is never removed, so it still needs a person (reproduced with a fake).
- It posts `[factory] key=value` comments, which the tester's whole team would see.
- The app cannot create tickets while Jira is the queue. Only Jira Cloud is supported.

Wanted:
- **Connect Jira** on the Set up page: site address, email and API token, with a Test button. The
  token goes in the system's credential store (Windows Credential Manager), never in a file or log.
- **Choose a project, then pick the issues** to bring in. No special labels or description format;
  Handoff suggests the missing details and the user corrects them before anything is built.
- **Match the statuses** from a list of the project's real ones.
- **Handoff keeps its own working state** on the computer. Jira gets only the status changes and one
  readable comment when work is ready. Each is shown and can be switched off; the default is to ask
  before the first write. Deleting or editing an issue's text is never done.
- **Jira is optional:** a project without it uses Handoff's own list.
- Issue text is data, not instructions: anyone who can edit an issue could otherwise steer an agent.

### Windows
The factory tests run only on Linux in CI, and no real ticket has been run on Windows.
- CI runs the factory tests on Windows from P2 on, so each fix is checked there as it is made.
- `setup.stop_process` ends only the parent program on Windows, so children can survive. Stop now and
  timeouts (bug 6) need a Windows way to end the whole group (a Job Object).
- The menu shortcut is Linux only; the installer adds the Start menu entry.
- To check on a real Windows machine: long paths, files
  locked while a worktree is removed, line endings, sign-in, and one full Claude ticket.

## OmniRoute (checked against 3.8.55, MIT)
- It is a model gateway, not a coding agent. Codex CLI does the editing, pointed at
  `http://127.0.0.1:20128/v1` (`wire_api = "responses"`), as in the local trial.
- `omniroute serve --headless` turns the dashboard off and keeps the management API, so Handoff can
  add providers (`POST /api/providers`), test them (`/api/providers/{id}/test`), list models
  (`/api/v1/models`) and create its own key (`POST /api/keys`).
- Handoff installs a pinned version, starts and stops it, listens on this computer only, and sets
  `REQUIRE_API_KEY=true` (off by default).
- One lane per chosen model, never `auto`, so learned routing scores one model and not a mix.
- Costs: about 342 MB unpacked, and Node 22.22.2+ or 24+. So it is an optional download from the
  Set up page, not part of the installer.
- Provider keys pass from the page to OmniRoute, which stores them; Handoff never logs or saves them.
- Small local models need extra instructions to edit files (found in the trial); Test it must prove
  that a model can edit a file before its lane can be switched on.

## Audit (2026-12-16)
Each "bug" was reproduced in a throwaway project with a fake agent on `chore/combine-app-and-engine`.

### Bugs a new user would hit
| # | What happens | Cause |
|---|---|---|
| 1 | *Fixed on `fix/A1-false-ready`.* **Finished work is lost but shown as ready for review** when git has no name and email set | `process` ignores the result of `git commit`, the gates still pass, then the worktree is deleted |
| 2 | *Fixed on `fix/A1-false-ready`.* With one AI, a feature's tests ticket never starts, so the feature stays "built" | `blockers`: tests must come from a different lane |
| 3 | A ticket that depends on another never starts | it waits for `done`, which nothing sets for the YAML queue |
| 4 | *Fixed on `fix/A1-false-ready`* (a folder with no commit now says what to do; creating it is A2). Nothing works in a folder with no commit, or whose main branch is not `main` | the branch name is a fixed setting |
| 5 | *Fixed on `fix/A1-false-ready`.* A ticket stays "in progress" after the app is killed | no recovery at start, only a manual "put back" |
| 6 | *Fixed on `fix/A1-false-ready`* (the Windows part is not tried yet). Programs an agent started keep running after a timeout | `run_cmd` kills only the direct child |

### Missing from the first version of this plan
- **Order:** approving and merging must come before multi-ticket plans, because of bug 3.
- **Dependencies:** worktrees have no `.venv` or `node_modules`, and agents may not edit
  `pyproject.toml`. An agent cannot add a library such as Flask, so most real products are blocked.
- **Protected files are fixed for this repository:** `tools/*` may be normal code elsewhere, while
  `package.json`, which holds a Node project's checks, is not protected.
- **Prompts assume this repository:** agents are told to run `python tools/gate.py test`, and the
  Feature template asks for functions that take a `pandas.DataFrame`.
- **Settings per user, not per project:** AIs are connected in `lanes.local.yaml` inside each
  project, so every new project would mean connecting them again.
- **Stop and cancel:** Stop waits for the current work, up to 30 minutes; one ticket cannot be
  cancelled.
- **Undo:** no way back after a change is merged.
- **Cost:** no estimate or limit before Build starts a whole plan on someone's subscription.
- **Safety:** agents run as the user and can read the user's files, and Run starts AI-written code.
  The first run of a project needs a clear consent screen; Docker stays optional.
- **Preview:** our page's security policy blocks embedded pages, so it needs a narrow exception for
  the preview's address. The app's token must never reach the preview.
- **OmniRoute lanes need environment variables** (`CODEX_HOME`, the key). Lanes have no `env`
  setting; the trial used a wrapper script with the key in it.
- **First-run needs:** git and Node may be missing. Signing in to an AI still opens the browser.
- **Words:** lane, gate, worktree and ticket should not be needed to use the app.
- **Licence:** `LICENSE` forbids use without written permission. Testers need written permission; a public release needs new terms.
- **Proof:** no test with a real non-developer, and no check on a clean machine; now in P5.

## Second audit (2026-12-16)
Bugs 8-13 were reproduced with fake agents in throwaway projects; bug 14 was found by reading.

| # | What happens | Cause |
|---|---|---|
| 8 | *Fixed on `fix/A1-false-ready`.* **An agent that did nothing is shown as ready for review** in a project that does not ignore `.factory/` | `git add -A` commits our own `task.md`, so it looks like a change |
| 9 | *Fixed on `fix/A1-false-ready`.* **An agent that commits its own work is marked as failed** ("no changes") | only uncommitted changes are counted; auto mode makes this likely |
| 10 | *Fixed on `fix/A1-false-ready`.* Work is lost when the project's own commit hook fails (common in Node projects) | same cause as bug 1 |
| 11 | *Fixed on `fix/A1-false-ready`.* "Put back" starts from scratch and drops the earlier attempt from the branch | `worktree add -B` resets the branch to main |
| 12 | *Fixed on `fix/A1-false-ready`.* With only Claude on its default settings, "easy" tickets never start | `takes: [hard, medium]` |
| 13 | *Fixed on `fix/A1-false-ready`.* Work is pushed to the project's GitHub before anyone approves it; with `gh` a pull request is opened too | `_hand_off` pushes when a remote exists, and `remote: origin` is the default |
| 14 | The installed app could not run its checks | `{python}` means `sys.executable`, which is Handoff itself once packaged |

**Found by using the app and auditing it (2026-12-17), fixed on `fix/A1-false-ready`:**
- The card said "Ready" for any AI that was on. Now "Ready" means it passed its test with the command it
  has now; an AI that is not installed, signed out or missing its model says so, cannot be turned on
  and is not offered for drafting.
- A signed-out or missing AI used up every ticket as "changed no files". The ticket now goes back.
- Unknown costs were shown as $0.00, runs cut short as failures, and "cheapest" without any data.
- A lock or a half-written log line left by a crash blocked the app, which then said "not reachable".
- A full review pile looked like "Waiting for a ticket". A refused GitHub choice stayed selected.
- Quitting left agents running. Quit and "Stop now" end them and save their work.
- Still open: the `local` lane's command in `factory.yaml` names no provider, so Codex refuses it.

**Design gaps, with the choice made:**
- **Approve in a team project.** Merging into main is wrong where a team reviews code. For a project
  with a remote, Approve pushes the branch and opens a pull request; for a solo project it updates
  main. Nothing leaves the computer before Approve.
- **The user's own unsaved or unpushed work.** Agents start from the remote's main and do not see it.
  Handoff says so before starting, lets the user choose the starting branch, and never touches files
  the user has changed.
- **Projects that already fail their own checks.** Every ticket would fail. Handoff records what
  failed before it started, and a ticket must not add new failures.
- **An AI-written setup can be too easy to pass.** Handoff also breaks the code on purpose in a copy;
  the checks must notice, or the app says what is not really checked.
- **Two good changes can break each other.** All checks run again on the draft version after each
  change joins, not only on each change.
- **Agents may save a secret by accident.** A secret scan runs before a change can be approved.
- **Some sites refuse to be shown inside another page,** or need a fixed address for sign-in. The
  preview can open in its own window.
- **Where Handoff keeps its files:** in the user's app data folder, not in a shared repository.

**Anthropic's rules** (code.claude.com/docs/en/legal-and-compliance, read 2026-12-16): users may sign
in to the unmodified Claude Code with their own plan. Products may not offer Claude.ai login, route
requests through a user's plan, or "collect, store, or intermediate" their login. So:
- Sign-in happens in Claude Code's own window. Today the Set up page passes a sign-in code to the
  CLI; remove that for Claude.
- Claude Code is installed from Anthropic, unmodified, also inside the container image, which is
  then built on the user's computer instead of shipped with Claude inside.
- Running it automatically from another app is not addressed by name there. Ask Anthropic before a
  public release. Supporting an API key as well is the safe fallback.

### Decisions made
1. **Who approves each step of a plan?** Recommended: work that passes its checks joins a separate
   "draft version" by itself, so the next ticket can start. The user can try each change on its own
   at any time and keep it, change it or remove it, then approves the draft version as a whole;
   only that changes their main version. Removing a change that later work builds on warns first.
2. **Tests with one AI:** by default the building session writes them first, Handoff locks them and
   later proves them (see "Proof, not promises"). For hard or risky tickets, a different model of that AI writes them, or the same model in
   a new session if there is only one, and the app says
   a second AI would check more independently.
3. **Adding libraries:** automatic. New libraries are listed on the change's card when the user
   tries it. Agents still cannot edit the checks.

## CTO review (2026-12-16): chosen by the user
**Verdict:** the parts are sound, but the plan is too big for one person and testers come too late.
It answers "what would a complete product have?" before "does anyone want this over Claude Code?"
It also overlooked the main goals: reliable, predictable, few tokens (see the top).

| Gap | Why it matters |
|---|---|
| No clear reason to switch | Parallel agents, separate copies, diffs and previews are reported in Claude Code's own desktop app, and several other apps run many agents (secondary sources; try them ourselves) |
| No proof of benefit | 7 real tickets in the three run logs on this computer, and one pilot round of the experiment. No comparison on a tester's project |
| Two audiences | the goal is people who do not code; the testers are developers with Jira |
| No point where we stop or change course | every step assumes the one before it was wanted |
| Support | updates, bug reports and several operating systems for one maintainer |

**The bet to test:** "Give Handoff a ticket and get back a change that programs have checked, that you
can try before it touches your code." The aim is to do it for no more tokens than Claude Code. Not "many agents at once".

**First version (alpha): one ticket, one Next.js project, Claude, Windows.**
- A1: the P2 bugs that this path meets (1, 2, 4, 5, 6, 8-13), Stop now, questions kept as questions.
- A1b: cut the start-up tokens and make the one-session path with proof for each acceptance
  line, then measure reliability and cost against plain Claude.
- A2: open a folder, paste a ticket, build with auto mode, checks, Try it, then Approve opens a pull
  request or updates main. One change at a time. Model choice is a simple list.
- A3: the three or more testers, each with a setup call. A simple installer is enough.
- Left out until testers ask: Jira connection, Docker, OmniRoute, Godot, draft version,
  Before/After, learned model choice, templates, idea to plan, public release.
- Before A2: try Claude Code's desktop app and one rival on the same ticket, and write down what
  Handoff must do better. Use Handoff on its own code from A1 on.

**Decide after A3** (proposed targets, not evidence): each tester finishes 5 real tickets; at least
60% are approved without hand edits; at least two people use it again the next week without being
asked; no lost work and nothing sent out without approval; and both gates above, on the same tickets. If it misses, fix the reason or change direction before building P5 onwards.

The milestones below are now the backlog, ordered by what testers ask for.

## Milestones
Each one ends with something a user can do.

- [x] **P1 One base.** `chore/combine-app-and-engine` (local): CI, Set up page and engine together.
- [ ] **P2 Never lose or strand work.** Bugs 1-13, Stop now, cancel one ticket. Nothing is pushed
      before approval. An agent's question is kept as a question, not a failure. Each bug gets a test; the factory tests pass on Windows as well as Linux.
- [ ] **P3 Any project.** Open a folder; the AI proposes the `setup`/`check`/`try` contract, the
      user confirms it, and Handoff proves `check` passes on the untouched project. The gate runs
      from Handoff, not from the project, and restores protected files first (bug 14 goes away). AIs are connected once per user, with a choice of models, automatic picking,
      moving up after failure and separate limits. Tried on a Next.js, a Godot and a Python project.
- [ ] **P4 Clear tickets, try, approve, undo.** Tickets are checked before building (see "Unclear or
      badly made tickets"). Passed work joins the draft version, which is checked as a whole;
      conflicts go back to an agent. Try it: web apps first, then Godot. Approve updates main or
      opens a pull request; Undo goes back one approval.
- [ ] **P5 First testers.** Windows installer, git check, Connect Jira, Send feedback, "new version"
      notice, written permission. Next.js users first, then the Godot user.
- [ ] **P6 Container mode and tester fixes.** Agents, installs, checks and web previews in Docker.
      Can move before P5 if a tester's company requires it.
- [ ] **P7 Idea to plan.** Describe the product, answer a few questions, edit the proposed tickets,
      see the estimated usage, set a limit, press Build. Templates for starting from nothing.
- [ ] **P8 OmniRoute.** `env` per lane, then: install, start, add a provider, pick a model, test,
      switch on. The key stays out of the project's files.
- [ ] **P9 Public release.** Installers for the remaining systems, signing, new licence terms,
      Anthropic's answer.
- [ ] **P10 Ship it.** Export the project, or publish it to GitHub and a host.

**Acceptance after P7:** on a fresh user account with one AI, someone who does not code builds a
small to-do web app, tries each change, asks for one fix and approves it, with no typed command and no help.

## Replaces
`installable-app.md` phases 1-5 and M2-M7 of `workshop-desktop-app.md`. Their detailed notes
still apply where this plan is silent; several projects running at once waits until after P10.

## Open
- Which host to publish to in P10.
- Jira Cloud or a company-hosted Jira; whether testers share one project; whether their company
  allows API tokens. A free test site is needed to try it for real.
- A Windows machine or virtual machine for checks that CI cannot do.
- Where the private feedback inbox is hosted.
