# Plan: data-factory (CS591 final project, Option 2)

**Due:** Sunday 2026-12-13 23:59, Google Classroom. Internal target: submitted by **20:00 Sunday**.
**Deliverable (Option 2):** public GitHub repo with a README, plus a 3-min demo `.mp4` narrated with ElevenLabs.
**Video name:** `muhaddis_mscs26002_option2.mp4` until the teacher settles the naming clash with Option 3.

## The idea in one paragraph

An AI data-science tool (upload a CSV, get a profile, charts and plain-English answers) that was
**built by a multi-agent software factory**. The factory is the `game-factory` dispatcher, generalised
so it is no longer tied to Godot: several AI coding agents (Claude Code, Codex) take tickets from one
queue in parallel, each in its own git worktree. Deterministic gates (lint, tests, smoke) decide what
may merge, and one vendor writes the code while a *different* vendor writes the tests. The tool is
the on-brief deliverable; the factory is how it was made, and the main thing the video shows.

## Repo layout

```
data-factory/
├── app/                    # the data-science tool (what agents build)
│   ├── profiling.py        # load CSV, column types, missing values, summary stats
│   ├── charts.py           # pick and build charts per column type
│   ├── ask.py              # plain-English question -> query spec -> pandas result
│   ├── smoke.py            # runs the whole pipeline on a sample CSV, no UI, no network
│   └── streamlit_app.py    # UI
├── tests/                  # app tests (only tests tickets may edit)
├── data/sample.csv         # small public dataset for the smoke test and the demo
├── tools/                  # the factory (protected: agents may not edit)
│   ├── gate.py             # runs the checks listed in the stack profile
│   ├── doctor.py
│   ├── factory/            # dispatcher, model, queues, config (ported)
│   └── tests/              # factory self-tests (ported + new)
├── factory.yaml            # shared config + stack profile (protected), was lanes.example.yaml
├── tickets.yaml            # the queue
├── AGENTS.md               # rules for every lane, rewritten for Python
├── README.md
└── docs/plans/plan.md      # this file
# video project (HyperFrames) lives next to this repo in 05FinalProject/, not inside it
```

## Phase A: port and generalise the factory (Fri 11 Dec, evening): DONE 2026-12-11, uncommitted

Source: `~/code/gamedev/tools/game-factory`, branch `wip/pre-wipe-20261105` (commit `4a7ebb9`).
Copy `tools/`, `tests/` (to `tools/tests/`), `docs/TEAM.md`, `docs/DOCKER.md`, `docker/`. Leave out
`game/`, the nested `game-factory/` clone, `.env.local`, `lanes.local.yaml` and `.factory/runs.jsonl`.
Copy files, not git history, so nothing from the old repo's history becomes public.

1. **Stack profile.** New block in `factory.yaml`:
   ```yaml
   stack:
     name: python
     source_dir: app/
     tests_dir: tests/
     error_markers: ["Traceback (most recent call last)"]
     checks:
       - {name: lint,   run: ["ruff", "check", "app", "tests"]}
       - {name: format, run: ["ruff", "format", "--check", "app", "tests"]}
       - {name: test,   run: ["pytest", "-q", "tests"]}
       - {name: smoke,  run: ["python", "-m", "app.smoke"]}
   ```
   A `godot` profile with the old gdtoolkit/Godot commands goes in `docs/` as an example, so the
   generalisation is visible and still covers the original use.
2. **`tools/gate.py`** runs the profile's checks in order, then `protect`. `TESTS_DIR` comes from
   `stack.tests_dir`. `PROTECTED` gains `factory.yaml`. The output stays short (failing lines + tail).
3. **`tools/factory/model.py:115-119`.** The prompt reads `tests_dir` from config instead of `game/tests/`.
4. **`tools/doctor.py`.** Drop the Godot check; check that each check's executable exists
   (`ruff`, `pytest`, `python`) and that each enabled lane's CLI is on PATH.
5. **`docker/Dockerfile`.** Swap Godot + gdtoolkit for Python + ruff + pytest. Optional for the
   deadline: lanes run without Docker.
6. **Factory self-tests.** Update the `game/...` paths in `tools/tests/`, add one test that a
   custom `tests_dir` drives both the prompt and the protect rules.
7. **`AGENTS.md`.** Rewritten for Python: style rules, `tests/` layout, the same hard rules.

**Done when:** `python tools/gate.py all` passes on the empty app skeleton and
`python -m pytest tools/tests` passes.

## Phase B: tickets for the tool (Sat 12 Dec, morning)

Pairing rule: every `impl` ticket has a `tests` ticket that runs on the *other* vendor.

| Key | Kind | Summary | Lane | Depends on |
|---|---|---|---|---|
| DF-1 | impl | `profiling.py`: load CSV, infer types, missing values, summary stats | codex | |
| DF-2 | tests | tests for DF-1 | claude | covers DF-1 |
| DF-3 | impl | `charts.py`: choose a chart per column type (histogram, bar, time series, correlation) | claude | DF-1 |
| DF-4 | tests | tests for DF-3 | codex | covers DF-3 |
| DF-5 | impl | `ask.py`: question -> JSON query spec via Groq -> pandas | claude (hard) | DF-1 |
| DF-6 | tests | tests for DF-5, LLM mocked | codex | covers DF-5 |
| DF-7 | impl | `smoke.py` + `streamlit_app.py` wiring | codex | DF-3, DF-5 |

**Design call for DF-5 (security):** the LLM returns a *query spec* (filter / group by / aggregate /
sort / limit), validated with a schema, which the app turns into pandas calls. It never returns code
that gets `exec`'d. This closes off prompt-injection-to-code-execution through a malicious CSV and is a
good viva point. With no `GROQ_API_KEY` set, the ask panel says so and the rest of the app still works.

## Phase C: run the factory (Sat 12 Dec)

- Lanes: `claude` and `codex` (both installed). `gemini` and `ollama` are not installed: leave off.
- `python -m tools.factory plan` → `run` → `status` → `stats`. **Record the screen** during `run`:
  this is the core footage for the video.
- Tickets that end in `needs_human`: fix by hand on a human branch and note it in the README
  (honest pass rate per lane goes in the README from `stats`).

## Phase D: README, video, submit (Sun 13 Dec)

- README: what the tool does, setup (`uv` + Python 3.12), run steps, how it was built (factory
  diagram, lanes, gates, pairing, per-lane pass rate), credits (game-factory origin), limitations.
- Video (3 min): 0:00–0:20 problem, 0:20–1:30 factory run (tickets claimed, a gate failing and
  the retry fixing it, pairing), 1:30–2:40 tool demo, 2:40–3:00 what it shows. Narration via ElevenLabs.
  Assembly: **HyperFrames** (Apache 2.0) rendered locally with its CLI, in a separate `video/` folder
  outside this repo. No HeyGen account or connector needed. Needs Node ≥ 22.19 (have 26.13) and
  FFmpeg (have 9.0.2). Skills: `pnpm dlx hyperframes skills update` (core set matching the CLI).
- Push to a new **public** GitHub repo (ask first), scan for secrets before pushing, add the
  link + video on Classroom.

## Risks

| Risk | Mitigation |
|---|---|
| Lane usage limits hit mid-run | Cooldown handling already exists; tickets are small; worst case finish by hand |
| Option 3 video due in the same window | Option 3 video script after the clone is accepted; record both Sunday morning |
| CS573 A4 due 16 Dec | Hard stop on Option 2 polish Sunday 20:00 |
| Viva: "did you build this?" | He must be able to explain the dispatcher, gates, protect rules and DF-5 design |
| Python 3.14 on this machine | Pin 3.12 with `uv` for app dependencies |
| Groq key in the repo | `.env` gitignored; secret scan before the first push |

## Open questions

- Who writes Phase A: him (viva value) or Claude (time)?
- Video naming for two options: ask the teacher.
- Dataset for `data/sample.csv`: pick a small public one with numbers, categories and a date column.
