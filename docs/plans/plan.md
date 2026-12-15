# Plan: data-factory (CS591 final project, Option 2)

Originally due 2026-12-13; improvements continue after submission. This file holds the goal, the
current state and what comes next. Detailed plans are in the other files in this folder.

## Brief

1. A complete, documented codebase with a README and setup instructions on GitHub.
2. A 3-minute narrated video: project overview and a walkthrough of working features.

## The idea

You pay for several AI coding subscriptions (Claude Code, Codex, ...). data-factory delegates coding
tickets across them, checks the results with deterministic gates that spend no AI tokens, and logs
every run as data. The data science is on that log: what each agent spends per passed ticket, and
which agent should get the next one.

**Research question:** for the same goal and the same hidden tests, does splitting work into tickets,
and spreading those tickets across vendors, change token use, cost and quality?

## Status

| Part | State | Where |
|---|---|---|
| Dispatcher, queues, worktrees, retries | Done | `tools/factory/engine.py`, `queues.py` |
| Gates and protected files | Done | `tools/gate.py`, `stack` in `factory.yaml` |
| Token and cost logging | Done | `tools/factory/usage.py` |
| Simulated demo, no subscription needed | Done | `tools/factory/demo.py`, `demo/` |
| A/B/C experiment | One pilot round | `tools/factory/bench.py`, `bench/hidden_tests/`, `data/bench/` |
| Statistics and dashboard | Done | `analytics/` |
| Learned routing | Done | `tools/factory/routing.py` |
| Handing unfinished work to another lane | Done | `tools/factory/engine.py` |
| Handoff, the local web app | Done | `tools/factory/app_ui/` |
| Docker isolation | Code and docs only; image not built or tried with a real lane | `docker/`, `docs/DOCKER.md` |

Most of the code was written with Claude Code, working from these plans.

## Design decisions

- **Checks are plain programs, not an AI judge.** They give the same answer every time and cost no
  tokens. Only the failure goes back to the agent.
- **Agents cannot change the rules they are graded by.** The protect gate rejects agent commits that
  edit the factory, its settings or, on an implementation ticket, the tests.
- **A different lane writes the tests** than the one that wrote the code.
- **Costs are compared, not tokens**, because vendors count tokens differently. Costs that a CLI does
  not report are estimated from published prices and marked `estimated`.
- **Routing allows for small samples.** Pass rates are Beta distributions and Thompson sampling picks
  the lane, so a lane with few runs still gets tried.
- **Hidden tests were written before any experiment run**, and agents never see them.

## Known limits

- The experiment has one run per condition. It is a pilot, not proof.
- Without Docker, a lane's CLI runs as the user and can read the user's files.
- With Docker, the network stays open because agents need their API.

## Resume here

1. Run the gates in CI on every pull request (`.github/workflows/gates.yml`).
2. Finish the desktop app on its own branch and pull request.
3. Build the Docker image and run one real ticket with `isolation: docker`.
4. Run more A/B/C rounds. These spend subscription usage.

## Check that the repo works

```bash
uv sync
uv run python -m unittest discover -s tools/tests -t .   # factory tests
uv run data-factory gate all                             # lint, format, test, smoke, protect
uv run data-factory demo                                 # no tokens
uv run data-factory bench C --dry-run                    # no tokens
```

## Other plans

- [app-and-handoff.md](app-and-handoff.md): the web app and handing over unfinished work.
- [installable-app.md](installable-app.md): one-file install, setup wizard, any project.
