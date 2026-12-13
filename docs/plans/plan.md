# Plan: data-factory (CS591 final project, Option 2)

**Due:** Sunday 2026-12-13 23:59, Google Classroom. Internal target: submitted by **20:00 Sunday**.
**Brief (Options 2 & 3, "AI-Based Data Science Tool / Simulation Website Clone"):**
1. Complete, well-documented codebase with a README (setup instructions) in a **public** GitHub repo.
2. 3-minute video **narrated with ElevenLabs**: project overview + **live walkthrough of working features**.
   Name `firstname_rollnumber.mp4`. Two options share that name: the question goes in the email to
   the teacher (drafted Sun 2026-12-13; no earlier message was sent). Working names:
   `muhaddis_mscs26002_option2.mp4` / `..._option3.mp4`.
3. Submit: repo URL via Add > Link, upload the `.mp4`.

**Fit check:** the same email asks whether this framing fits Option 2, with a link to the overview
page (`docs/showcase/site/`, deployed from GitHub to Vercel; app shown as **Handoff**). If the answer is no, fall back
to the benchmark's CSV tool (below) as the deliverable: stages A-C are needed either way.

## The idea

You pay for several AI coding subscriptions (Claude Code, Codex, ...). **data-factory delegates
coding work across all of them automatically**, checks the results with **deterministic gates that
spend no AI tokens**, runs each agent in a **Docker sandbox**, and **logs every run as data**. The data
science is on that data: how many tokens, how much cost and how much quota each agent spends per
passed ticket, and whether **one agent or several** is cheaper for the same work, judged by the same
hidden tests. A dashboard shows it and recommends a lane per kind of task.

**Research question:** for the same goal and the same hidden test suite, does splitting work into
tickets, and spreading those tickets across vendors, change token use, cost and quality?

## Status

- **Stage A, done** (commit `d6be9a6`): factory ported from game-factory and made stack-neutral
  (stack profile in `factory.yaml`, `docs/stacks/godot.yaml`).
- **Plan reframed** (commit `9245e24`): token measurement, A/B/C experiment, sandbox, README sections.
- **Stage B, done** (Fri 2026-12-11, commits `197abde`, `ccc428d`). 59 factory tests + gate pass.
  - One real run each of claude 2.1.345 and codex-cli 0.174.0 (same one-line bug fix), raw output
    saved in `tools/tests/fixtures/`. Claude: 6 fresh in / 95,863 cache read / 38,440 cache write /
    253 out, **$0.33 reported**. Codex (`gpt-6-luna`): 41,074 in **including** 34,688 cached, 185 out,
    **no cost and no model name printed**.
  - `tools/factory/usage.py` normalises both; every `runs.jsonl` row now has input / cached /
    cache_write / output / reasoning tokens, `cost_usd`, `cost_source` (reported | estimated | null),
    `model`, `gate_failures`. Lane key `usage_format` (claude-json | codex-jsonl), optional `prices`.
  - Gate leak fixed: agents run only `gate.py test`; the factory runs the stack's `fix` commands and
    the full gate itself (0 tokens).
  - Limit patterns on JSON lanes now match only stderr and error events (no false cooldowns).
- **Packaging, done** (Sat 2026-12-12, commit `d11ada9`): `data-factory` console command, a
  no-subscription demo (`data-factory demo`, simulated lanes in a throwaway copy, shows a gate
  catching a typo and the retry fixing it), proprietary `LICENSE` (Muhaddis Rehman), README rewrite.
- **Stage C, done (reduced)** (commits `7f14b4e`, `fda698b`): `tools/factory/bench.py`, goal taken
  from `demo/tickets.yaml` (no separate `bench/target/`), 9 hidden tests in `bench/hidden_tests/`
  written before any run. Models pinned (`claude-opus-5-5`, `gpt-6-luna`). Codex prices verified
  2026-12-12 (input $0.10, cached $0.01, output $0.50 per 1M).
- **First real A/B/C round** (Sat 14:03): all 9/9 hidden tests; A $0.58 / 35 s, B $1.80 / 51 s,
  C $0.98 / 67 s; 0 gate failures. Splitting cost 3.1x (A vs B); Codex cut B's cost ~46%.
- **Stage D, done** (commit `c130d26`): `analytics/stats.py` (condition summary, Beta(1,1) lane
  recommendation) and `analytics/dashboard.py` (`data-factory dashboard`, light theme, small
  multiples, tables). 84 tests + gate pass.
- **README results section** written (pilot caveat, list-price note).
- **Learned routing, done** (Sun 2026-12-13, uncommitted at time of writing): after he judged the
  project "an experiment with no long-term use", the factory now *acts* on its run log.
  `tools/factory/routing.py`: per (kind, difficulty), each lane's pass rate is Beta(1 + passes,
  1 + failures); Thompson sampling draws one rate per lane, score = mean cost / draw, lowest wins.
  Busy, resting (usage limit) and rule-excluded lanes are skipped; `takes`, a ticket's `lane:` and
  "tests by another lane" always win. `routing: learned` in `factory.yaml`; `plan` shows the numbers.
  Demo has a part 2 (DEMO-5/6, `demo/tickets-learned.yaml`) routed from part 1's runs, seed 591,
  sim-codex gets simulated prices. 105 tests + gate pass.
- **Next, approved: [installable-app.md](installable-app.md)**: one-file install, setup
  wizard, any project. Phase 0 only before the deadline; the rest after submission.
- **Now: [app-and-handoff.md](app-and-handoff.md)** (approved Sun 2026-12-13): carry-over when a lane
  hits its limit, port of Game Factory's app (tickets, Draft it), then script v3, then video. Its
  Progress list says where to resume.
- **Video reframed** around the product ("one team from the subscriptions you already pay for"),
  routing as the data science; script v2 in `docs/video/option-2-script.md`, project in
  `05FinalProject/video-option2/` (silent drafts in `renders/`). Narration (Julian, eleven_v4) waits
  for his approval.
- Not done: Docker sandbox (stage E), second A/B/C round. `data-factory plan` crashes when the repo
  root has no `tickets.yaml` (pre-existing).

### Resume here (next session)

0. **Follow [app-and-handoff.md](app-and-handoff.md)**: resume at the first unticked Progress step.
1. ~~Secret scan~~ **done** (Sat 2026-12-12): no keys, `.env` or `lanes.local.yaml` in tree or history;
   commit emails rewritten to the GitHub no-reply address (hashes changed).
2. ~~Public repo~~ **done**: https://github.com/MuhaddisRehman/data-factory, `main` pushed.
   `.claude/` (pickup skill) stays untracked on purpose.
3. **Video (3 min):** demo run, a real bench run, the dashboard. ElevenLabs narration with a ready-made
   professional voice, **Julian - Warm, Articulate and Engaging**, voice_id `9IzcwKmvwJcw58h3KnlH`
   (a different voice from the Option 3 video; own cloned voice only if time is left),
   HyperFrames in `05FinalProject/video-option2/`, reusing the pipeline of `05FinalProject/algo-steps-video/`
   (`scripts/build.mjs`, `mix.mjs`, `capture.mjs`). Name `firstname_rollnumber.mp4` (wait for teacher's reply).
4. Optional if quota and time allow: second A/B/C round (ask first: it spends quota).
5. Submit the repo link and the mp4 on Classroom by Sun 20:00.

**How to check the repo still works:**

```
uv sync
uv run python -m unittest discover -s tools/tests -t .   # 84 tests
uv run data-factory gate all                             # lint, format, test, smoke
uv run data-factory demo                                 # no tokens
uv run data-factory bench C --dry-run                    # no tokens
```

**Gotchas found so far:** run everything through `uv run` (system python lacks PyYAML); `doctor`
creates `lanes.local.yaml` (delete it after); Docker image `factory-lane` is not built; `gemini` and
`ollama` are not installed; all lanes are `enabled: false` in `factory.yaml` (bench sets its own);
**codex-cli 0.174 removed `--full-auto`** (lanes use `--sandbox workspace-write`); `codex exec` waits
on an open stdin, so `run_cmd` closes it; the dashboard is forced to light theme (dark text was
unreadable); stop Streamlit with `pkill -f '[s]treamlit run'`.

**Outside this repo:** Option 3 (algo-steps, github.com/MuhaddisRehman/algo-steps) is pushed and its
video is rendered: `05FinalProject/algo-steps-video/renders/muhaddis_mscs26002.mp4` (3:00). Video tooling: HyperFrames (local) + ElevenLabs plugin.

## Repo layout (target)

```
data-factory/
├── tools/                  # the factory (protected: agents may not edit)
│   ├── gate.py             # deterministic gates from the stack profile, 0 tokens
│   ├── doctor.py
│   ├── factory/            # dispatcher, queues, model, config, usage.py (new)
│   └── tests/
├── analytics/              # the data-science part (new)
│   ├── runs.py             # load runs.jsonl + bench results into a DataFrame
│   ├── stats.py            # per lane x difficulty: pass rate, tokens/cost per pass, retries
│   ├── recommend.py        # Beta-Binomial pass rate -> expected cost per success -> lane
│   └── dashboard.py        # Streamlit
├── bench/                  # the experiment (new)
│   ├── target/             # starter project agents build: a small CSV profiler
│   │   ├── AGENTS.md       # rules for agents inside the target
│   │   ├── app/ tests/ data/sample.csv
│   │   ├── tickets.yaml    # the goal split into tickets (conditions B and C)
│   │   └── goal.md         # the same goal as one prompt (condition A)
│   ├── hidden_tests/       # judge for every condition; never copied into the target
│   └── run.py              # fresh copy -> run condition -> hidden tests -> results.jsonl
├── data/bench/results.jsonl
├── docker/Dockerfile
├── factory.yaml  AGENTS.md  README.md  pyproject.toml
└── docs/plans/plan.md
```

## Stage B: measure (Fri night + Sat morning)

1. **Usage capture** (`tools/factory/usage.py`). Lanes run with machine-readable output:
   `claude -p ... --output-format json`, `codex exec --json`. First: one real run each to confirm
   which fields hold input / output / cached tokens and cost (not yet verified). Parse them into
   every `runs.jsonl` row: `input_tokens`, `output_tokens`, `cached_tokens`, `cost_usd`
   (reported, or estimated from public API prices and marked `estimated`), `gate_failures`.
2. **Gate leak fix.** `AGENTS.md` currently tells agents to run `gate.py all`, whose output costs
   tokens and which the factory re-runs anyway. Change: agents run at most `gate.py test`; the
   factory runs the full gate outside (0 tokens) and feeds back only the failure tail.
3. **Tests** for the parser (sample CLI outputs saved as fixtures) and the new log fields.

## Stage C: the experiment (Sat)

| Condition | Setup | Isolates |
|---|---|---|
| **A** single agent, one session | Claude gets `goal.md` as one prompt in a fresh copy, no factory | baseline |
| **B** factory, one lane | `tickets.yaml`, Claude lane only | splitting the work (A vs B) |
| **C** factory, two vendors | same tickets, Claude + Codex, tests by the other vendor | mixing agents (B vs C) |

- **Same everywhere:** goal, starting commit, models (pinned in lane commands), time limit.
- **Judge:** `bench/hidden_tests/` written *before* any run, run after each one. Score = tests passed.
- **Measures:** tokens by type, cost (USD, reported or estimated), share of each subscription's
  quota, wall time, gate failures caught, retries, hidden-test score.
- **Tokens are not compared raw across vendors** (different tokenisers, cheap cache reads): compare
  cost and quota share; show tokens per vendor separately.
- **Repeats:** 2 per condition (quota-limited). Reported as a **pilot study, n = 2**, not proof.
- **Order:** A, B, C once each first (any result beats none), then the second round.
- **Record the screen** during one condition-C run: core footage for the video.

## Stage D: analytics + dashboard (Sat, while runs go)

- `stats.py`: per lane x difficulty and per condition: pass rate, tokens/cost per passed ticket,
  retry rate, gate failures, limit hits.
- `recommend.py`: pass rate as Beta(1,1) prior updated per run (honest with small samples);
  expected cost per success = mean cost / posterior mean pass rate; recommend the lowest, with the
  number of runs behind it. **Cut first if time runs out** (show stats only).
- `dashboard.py`: experiment comparison A/B/C, per-lane table, gate-catch chart, recommendation.
  Follow the dataviz skill for chart choice and colours.
- Tests for `stats.py` and `recommend.py` on small hand-made DataFrames.

## Stage E: security (Sat)

- Build `docker/Dockerfile` (edited in stage A, **not built yet**), log the CLIs in inside the
  container once, run one ticket with `isolation: docker`.
- Experiment conditions run all with Docker or all without: same setup for every condition. If the
  image is not solid by Saturday noon, run without and show the sandbox separately.
- README **Security model**: what the sandbox stops (only the worktree visible, `.git` read-only,
  no capabilities, no privilege escalation, non-root, memory/CPU/process limits, removed after each
  try); what it does **not** stop (network is open because agents need their API: exfiltration
  possible; the agent can read its own CLI login in the mounted volume); future fix (egress
  allowlist proxy).

## Stage F: README, video, submit (Sun)

- **README:** problem, how it works (diagram: queue -> lanes -> worktrees -> gates -> PR),
  setup (`uv sync`, `doctor`, lane logins), usage, **results of the experiment** with the pilot
  caveat, security model, **why not LangGraph / LangSmith** (CLI agents on subscriptions, not API
  calls; deterministic tests instead of an LLM judge; Langfuse/OpenTelemetry export as future
  work), limitations, credits (game-factory origin).
- **Docs:** docstrings on every public function in `tools/` and `analytics/`.
- **Video (3 min):** 0:00-0:20 problem; 0:20-1:20 live factory run (tickets claimed, a gate
  failing and the retry fixing it, the sandbox); 1:20-2:30 dashboard with the A/B/C results;
  2:30-3:00 takeaway and limits. Narration with ElevenLabs. Assembly with **HyperFrames** (Apache
  2.0) rendered locally, project in `05FinalProject/video-option2/`, outside this repo. Needs
  Node >= 22.19 (have 26.13) and FFmpeg (have 9.0.2).
- **Before going public:** secret scan, ask before creating the GitHub repo.
- **Option 3 video** (algo-steps) shares Sunday: script once the clone is accepted.

## Timeline

| When | Work |
|---|---|
| Fri night | This plan (done); stage B usage capture (done), gate leak fix (done) |
| Sat 09-12 | bench + hidden tests (done); packaging + demo (done); Docker build (skipped) |
| Sat 12-20 | first A/B/C round (done); analytics + dashboard (done); README results (done) |
| Sun 09-13 | README; Option 3 script + video |
| Sun 13-19 | Option 2 video (record, narrate, render) |
| Sun 19-20 | secret scan, push public, submit both |

## Risks

| Risk | Mitigation |
|---|---|
| Teacher says it does not fit Option 2 | Fallback: the bench CSV tool is the deliverable |
| Lane usage limits mid-experiment | Small target, one round first, cooldown handling exists |
| CLI JSON lacks token fields | Confirmed both have tokens; Codex has no cost: estimate from verified prices, labelled |
| n = 2 proves nothing | Say "pilot"; show the spread, not just means |
| Docker image breaks | All conditions without Docker; sandbox shown separately |
| CS573 A4 due 16 Dec | Hard stop Sunday 20:00 |
| Viva: "did you build this?" | He explains the gate, protect rules, sandbox flags, experiment design, Beta prior |

## Open

- Teacher's answers: fit + video names (email drafted Sun 2026-12-13; he sends it).
- Claude wrote stages A-D: he must be able to explain the gates, the bench design (hidden
  tests, same goal, pinned models) and the Beta prior in a viva.
- Option 3 (algo-steps) is also due Sun 2026-12-13 23:59 (confirmed 2026-12-12): both videos share Sunday.
