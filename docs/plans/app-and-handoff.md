# App and handoff: plan and progress

Started Sun 2026-12-13. Approved plan below; tick the Progress list as each step finishes.

## Progress

- [x] Step 0: plan saved here and linked from `plan.md`
- [x] Step 1: carry-over handoff (engine, model, queue, demo part 2, tests): done, commit `b0207d3` (routing: `482fcfa`).
  111 tests + gate pass. Demo: codex hits the limit at 09:53:39, claude claims DEMO-5 and continues
  the same second, codex returns after its 3 s rest and writes DEMO-6.
- [x] Step 2: app port, reduced (`tools/factory/app_ui/`: server, web, drafting, controller;
  `data-factory app`, `demo --app`; 13 tests, 124 in all): done, commit `a40b9a6`. Tabs: Live, Tickets
  (New ticket, Draft it, Create + tests ticket, Put back), History (scorecard, per AI, every run).
  Lanes on/off on the Live cards. Left out: Settings (name), Setup (doctor). Checked in Chrome and
  over HTTP: draft -> create DEMO-5/6 -> Start -> codex limit, claude continues the same second.
- [x] Step 3: script v3 in plain language (`docs/video/option-2-script.md`): approved by the user
- [ ] Step 4: video. Antigravity built a silent draft 3 from `docs/video/antigravity-video-prompt.md`;
  drafts 4–6 (in `video-option2/`, outside this repo) use real screen recordings, ElevenLabs
  narration and spotlights/callouts on every beat. Left: final cut with subtitles, then submit


## Context
The video has three problems:
- **It speaks to engineers.** Words like worktree, lint and Beta distribution lose most of the real
  users: people who hand work to AI agents because they can't do it themselves.
- **It misses the moments that make people get it.**
  1. One assistant runs out and another takes over at once.
  2. You write rough words and an AI turns them into a proper ticket.
  3. You see it all in an app, not a terminal.
- **data-factory can't show two of those moments yet.**
  - On a usage limit, the next lane restarts from scratch. The worktree is force-removed
    (`engine.py:252-257, 279`) and the ticket goes back with only its text (`_hand_off`, `:288`).
  - The app (Live, Tickets, New ticket, **Draft it** with any AI, History, Settings) exists only in
    Game Factory (`~/code/gamedev/tools/game-factory-app`, 8.3k lines, Godot-specific). data-factory
    was ported from the command-line engine only.

The user chose two things:
- **Carry-over:** the next lane continues the unfinished files.
- **Port the full app.**

**Order (user's call): build the features first (steps 1–2). Then the script (step 3), describing
what really works. The video comes last (step 4).** Deadline is tonight (target 20:00, hard 23:59).

## Step 0. Save the plan in the repo with progress
- Write this plan to `docs/plans/app-and-handoff.md`, with a **Progress** checklist. Each step gets
  ticked with "done, uncommitted" or its commit hash as it finishes.
- Link it from **Status / Resume here** in `docs/plans/plan.md`, so the pickup skill finds it.
- Update both after each step.

## Step 1. Carry-over handoff (~45 min)
- `tools/factory/engine.py` `process()`, in the limit branch:
  - `git add -A`. If anything changed, commit `"{key}: unfinished, {lane} hit its usage limit"` and
    push if there is a remote.
  - `_hand_off` releases the ticket to `todo` with `resume_branch` and the lane it came from.
- When a ticket has `resume_branch`, the next run uses it as its base instead of
  `main`/`covered.branch`.
- `tools/factory/model.py`:
  - `Ticket.resume_branch`.
  - `build_prompt(..., resumed_from="")` adds "Another lane started this and hit its usage limit;
    its unfinished work is in your files: continue it, don't start over."
  - Clear `resume_branch` when the ticket leaves `todo`.
- `queues.py`: YamlQueue `release` stores `resume_branch`. For the Jira queue, keep the branch in the
  note, and document that limitation.
- `cooldown_minutes` accepts a float.
- Demo:
  - `demo/sim_agent.py` hits a limit when `demo/solutions/<KEY>.cut-off/` exists and the task has no
    resume note: it copies those partial files, prints `usage limit reached` on stderr and exits 1.
  - Add `demo/solutions/DEMO-5.cut-off/` (a half-written `uniques.py`).
  - Demo cooldown 0.05 min.
  - Part-2 heading mentions the handoff.
- Tests:
  - end-to-end: partial edits leave `resume_branch`; the second lane's worktree has the partial file
    and the resume note; a limit hit with no edits behaves as today.
  - `test_demo`: the limit line, DEMO-5 built by sim-claude, DEMO-6 by sim-codex.

## Step 2. Port the Game Factory app (~4–6 h)
- **Copy and adapt into a new package `app_ui/`:**
  - `gamefactory/server.py`: local 127.0.0.1 server, session token, Host check.
  - `web/index.html`, `app.js`, `style.css`.
  - `drafting.py`: templates plus the draft prompt and the `.factory/ticket.json` parse.
  - A trimmed `Controller` from `app.py`.
- **Back it with data-factory's own code:**
  - `Dispatcher` and `routing` (Start/Stop run lanes in a thread).
  - `YamlQueue` (with its `add`).
  - `.factory/runs.jsonl` and `analytics/stats.py` (History).
  - `tools/doctor.py` (the Setup checklist).
- **Tabs kept:**
  - **Live:** lanes, current ticket, resting until, the log.
  - **Tickets:** the board, New ticket with templates, **Draft it** with any configured lane (a
    throwaway worktree; edits discarded), Create (plus a tests ticket), Retry.
  - **History:** runs, cost per success, the routing scorecard.
  - **Settings:** your name, lanes on/off.
  - **Setup:** the doctor checklist.
- **Left out, because data-factory's engine has no such parts:**
  - Godot checks, judges, several projects.
  - Jira rough tickets / Write it up, attachments.
  - keyring, the Docker image builder, pywebview (it opens in the browser instead).
- **Command:** `data-factory app` opens it. `data-factory demo --app` runs the simulated lanes with
  the app attached, which provides free footage. Drafting in the demo goes through `sim_agent.py`
  (`draft` mode writes a prepared `ticket.json`), so filming costs no quota.
- **Rules:**
  - No new packages; stdlib `http.server` only.
  - Model output is parsed as JSON and validated, never eval'd.
  - Tests never call the network.
- **Tests:** port the relevant parts of `tests/test_app.py`:
  - token and Host checks
  - the draft JSON parse and validation
  - add_ticket plus its tests ticket
  - board and state views
  - Start/Stop with sim lanes
- **Viva note:** the Game Factory commits are authored by Claude. Be ready to explain the server's
  token/Host check, the draft flow and how the app drives the Dispatcher.

## Step 3. Script v3 (`docs/video/option-2-script.md`), after steps 1–2 work; the user approves it
- **Audience:** someone who uses AI assistants but doesn't code.
  - The narration uses everyday words: assistant, job, automatic checks, scorecard.
  - Technical names appear only as small on-screen labels for the teacher: worktree, gates,
    Thompson sampling.
- **Footage:** mostly **the app**, with a terminal only where it helps.
- Every claim in the script is checked against the built features and their real runs.

| # | Scene | ~s | Beat (in-app unless noted) |
|---|---|---|---|
| 1 | Hook | 10 | Your AI assistant stops mid-job: limit reached. The other one you pay for sits idle. |
| 2 | The idea | 15 | One app that turns the assistants you already pay for into a team. |
| 3 | **Rough words → ticket** | 30 | Tickets › New ticket: type "count the distinct values in each column", pick any AI, **Draft it**. The AI reads the project and fills in the files and the checkable acceptance lines. You check it and click Create; a tests ticket for a *different* AI comes with it. |
| 4 | Start, free checks | 30 | Press Start; Live shows both assistants working. A mistake is caught by an automatic check that costs nothing; only the error goes back; it's fixed. Nobody marks their own homework. |
| 5 | **Runs out → taken over** | 30 | Codex runs out mid-job; Live shows it resting; Claude takes the job at once and **continues the half-written file**; checks pass; Codex comes back and writes the tests. |
| 6 | It learns | 25 | A scorecard: who finished, what it cost. The next job goes to the best value, and newcomers still get a chance (label: Beta curves / Thompson sampling). |
| 7 | Proof | 25 | The same project done three ways all passed 9 hidden checks. Two subscriptions sharing the work cost 46% less than one alone ($0.98 vs $1.80). One run each, so it's a pilot. |
| 8 | End | 15 | Who it's for; repo + QR. |

About 330 words. Every timing claim ("at once") must be taken from a real recording.

## Step 4. Then the video (only when the user says so)
- Record the app with puppeteer over `data-factory demo --app`.
- Rebuild the scenes in `video-option2/scripts/build.mjs` to match script v3.
- Narration with Julian on eleven_v4, after asking (credits).

## Verification
- `uv run python -m unittest discover -s tools/tests -t .` and `uv run python tools/gate.py all` pass.
- `uv run data-factory demo`: the limit, then the takeover that continues the partial file, then
  DEMO-6 by the rested lane. Read the timestamps for the script.
- `data-factory app` in a browser: draft a ticket with a sim lane, create it, Start, and watch Live,
  then History.
- No commit, push, render or ElevenLabs call without asking. Real-lane drafting or runs only after
  asking, because they spend quota.

## Notes for the next session

- **Step 1 done** (`b0207d3`). Choices to defend in a viva:
  - The worktree starts from `resume_branch`, but `{base}` for the gates stays main / the impl
    branch, so the protect gate also checks the unfinished commit (it carries Agent-Kind trailers).
  - The lane is read back from the branch name (`resume_lane`), so the ticket needs one new field.
  - `resume_branch` is cleared on every hand-off except `todo`; a second limit hit with no edits
    keeps the earlier one. Jira clears it with a `resume_branch=-` comment.
  - `runs.jsonl` rows gain `resumed_from`.
  - Demo: `_run_until_done` waits for a resting lane only after a round that did nothing, otherwise
    the resting lane takes its own ticket back.
- Earlier uncommitted work:
  - learned routing, the routing tests and demo part 2 (105 tests pass)
  - script v2 in `docs/video/`
  - the `plan.md` edits
- **`.factory/` is gitignored.** So `git add -A` in a worktree after a limit hit won't commit
  `task.md`.
- **Jira:** `JiraQueue.update` skips empty values, so it can't clear `resume_branch`.
  - Write `resume_branch=-` to clear it, and read `-` as empty in `ticket_from_issue`.
  - Factory state lives in the `[factory] key=value` comments (`parse_factory_comments`, latest
    wins).
- **Demo stall:** DEMO-6's tests must be written by a lane other than the one that built DEMO-5.
  That lane is the one that hit the limit, so the demo needs a short cooldown (float minutes),
  otherwise it waits a full minute.
- **App source:** `~/code/gamedev/tools/game-factory-app/gamefactory/`.
  - `server.py` (178 lines), `app.py` (875; `Controller`), `drafting.py` (202),
    `web/{index.html, app.js (1114), style.css}`, `tests/test_app.py` (651).
- **Script v2** (`docs/video/option-2-script.md`) and video draft 2
  (`05FinalProject/video-option2/renders/draft-02.mp4`) are superseded by steps 3–4.
