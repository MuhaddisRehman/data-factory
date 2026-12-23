# data-factory

**Hand coding tickets to the AI coding subscriptions you already pay for, check every result with
tests that cost no tokens, and measure what each subscription really costs per finished ticket.**

> **Proprietary software.** Copyright (c) 2026 Muhaddis Rehman. All rights reserved.
> You may use it only with the owner's written permission. Seeing this repository does not give
> you a license. See [LICENSE](LICENSE).

## What it does

You write tickets: small, testable pieces of work. data-factory gives each ticket to one of your
AI coding tools (Claude Code, Codex, and others: these are called **lanes**). Each lane works in
its own git worktree. When it finishes, the factory runs the project's own checks: lint, format,
tests, a smoke run, and a rule that agents may not change the tests they are graded by. These
checks are plain programs, so they cost **no AI tokens**. If a check fails, only the failure goes
back to the agent for one retry. A ticket that passes becomes a branch ready for review.

Every run is logged as data: lane, ticket, attempts, gate failures, tokens by kind (fresh input,
cache reads, cache writes, output) and cost. **The factory learns from that log**: when several
lanes could take a ticket, it gives it to the one that has finished that kind of ticket most
cheaply so far (see [Learned routing](#learned-routing)). When a lane hits its plan's usage limit,
the ticket goes back in the queue and the other lanes keep working. The more you use it, the better
it routes.

```
tickets.yaml ──> lanes (your claude, your codex, ...) ──> one git worktree per ticket
                                                              │
                         retry with the failure  <── fail ── gates (0 tokens)
                                                              │ pass
                                    review branch  <──────────┘    + one row in .factory/runs.jsonl
```

![Handoff's control room during the demo: sim-codex hit its usage limit on DEMO-5, and sim-claude picked up its unfinished work](docs/images/handoff-control-room.png)

*Handoff, the data-factory app, during `data-factory demo --app`: one lane ran out of usage halfway
through DEMO-5 and the other continued its unfinished work. The Insights tab below shows the
learned routing table that decides who gets the next ticket.*

![Handoff's Insights tab: runs, pass rate, cost, usage limits and handoffs, and the "Who gets the next ticket" table](docs/images/handoff-insights.png)

**Your subscriptions, your logins.** data-factory never holds an API key or a shared account.
Each lane runs the official CLI on your computer, logged in as you, and uses your plan's limits.

## Requirements

- Linux, macOS or Windows (WSL 2 recommended on Windows)
- [Git](https://git-scm.com)
- [uv](https://docs.astral.sh/uv/getting-started/installation/). It installs Python 3.12 for you.
- To run real lanes: at least one AI coding CLI, logged in with your own account, such as
  [Claude Code](https://docs.anthropic.com/en/docs/claude-code) (`claude`) or
  [Codex CLI](https://github.com/openai/codex) (`codex`). The demo needs neither.

## Let your AI set it up

If you already use Claude Code, Codex or another AI that can run commands on your computer, paste
this into it:

```
Set up Handoff for me. Read https://raw.githubusercontent.com/MuhaddisRehman/data-factory/main/docs/SET_UP_WITH_AI.md
and follow it. Ask me before you install or change anything.
```

It installs the app, works out how to check your project, and turns on the AI you pay for. You sign
in yourself, and no ticket starts until you press **Start**. The steps are in
[docs/SET_UP_WITH_AI.md](docs/SET_UP_WITH_AI.md).

## Quick start: try it in two minutes, no subscription needed

With access granted by the owner:

```bash
git clone https://github.com/MuhaddisRehman/data-factory.git
cd data-factory
uv sync
uv run data-factory demo
```

The demo copies the project to a temporary folder and runs the **real** factory there with two
**simulated** lanes, `sim-claude` and `sim-codex`. They build a small CSV profiler from six
tickets, in two parts. You will see:

- both lanes claim tickets at the same time;
- the lint gate catch a bug (an undefined name) in `sim-codex`'s first attempt, and the retry fix it;
- each tests ticket written by the *other* lane than the code it tests;
- in part 2, a new ticket with no lane **routed** by what part 1's runs cost, with the reason logged;
- a board and a per-lane table with runs, pass rate, gate failures, tokens and cost.

The simulated lanes do no AI work and their token counts and costs are made up (sim-codex's cost
comes from simulated prices, like a real Codex lane's); everything else is real.
The demo never changes your clone. It prints the folder it built, so you can look around:
`git -C <folder> log --all --oneline --graph` shows one branch per ticket.

### The same demo in the app

```bash
uv run data-factory demo --app
```

This runs part 1, then opens **Handoff**, the data-factory app, in your browser at
`http://127.0.0.1:8591/`:

- **Tickets › New ticket:** type what you want in plain words (try "count the distinct values in
  each column"), pick an AI and press **Draft it**. The AI reads the project in a throwaway copy
  and fills in the form: summary, files, checkable "done when" lines and a test file. Check it and
  press **Create**; a tests ticket for a different AI comes with it.
- **Start**, then watch **Live:** one lane runs out of usage halfway through, rests, and the other
  lane continues its unfinished file at once; the rested lane comes back to write the tests.
- **History:** every run, what each AI cost, and the scorecard learned routing uses to pick
  who gets the next ticket.

`data-factory app` opens the same app on your own project and lanes. It listens on 127.0.0.1
only, and every API call needs a token that is written into the page when it is served, so other
websites cannot drive the factory through your browser.

### The Windows app (test build)

Every pull request builds a Windows installer, `handoff-windows-installer`, in the **desktop**
workflow's artifacts. It installs Handoff for your user only, with no admin rights, and puts the
engine inside it, so you need Git and your AI tools but no Python, uv or terminal. The installer
is not signed yet, so Windows SmartScreen warns on first open: choose **More info › Run anyway**.

On first launch Handoff asks for a project folder, a Git repository: press **Browse…** or paste
its full path. A project with no `factory.yaml` is set up in the app: you give the commands that
check it, one per line (and optionally what a fresh copy needs first, such as `npm ci`), Handoff
runs them on a clean copy of the project and saves them only if they pass. Those settings and the
list of recent projects live in `%APPDATA%\Handoff`, not in your project; Handoff's working files
in the project (`tickets.yaml`, `.factory/`) go in the repository's local Git exclude list. It
reopens the last project next time; to change it, click the project name in the top bar.

The same workflow builds Linux packages, `handoff-linux` (an AppImage and a .deb), with the
engine inside. Pushing a version tag such as `v0.1.0-alpha.2` publishes the Windows installer and
the Linux packages together as a GitHub release, with the notes in `docs/releases/<tag>.md`.

## Use it with your own subscriptions

**In the app (recommended).** Run `uv run data-factory app` once. The **Set up** page opens and
guides you: install and sign in to your AIs, test each one, turn it on, choose where finished work
goes, then write the first ticket. On Linux it can also add Handoff to your applications menu, so
you do not need the terminal again.

**Or in the terminal:**

1. **Log in to your CLIs** once, as you normally would: `claude` and/or `codex login`.
2. **Run the setup check:**
   ```bash
   uv run data-factory doctor
   ```
   The first run creates `lanes.local.yaml`. It holds your personal settings, stays on your
   computer and is never committed.
3. **Turn on your lanes** in `lanes.local.yaml`:
   ```yaml
   lanes:
     claude:
       enabled: true
     codex:
       enabled: true
   ```
   Run `doctor` again until it prints `All set`.
4. **Write tickets** in `tickets.yaml` (format below), then:
   ```bash
   uv run data-factory plan         # who would take what, and why a ticket is blocked
   uv run data-factory run --once   # work until every lane is idle
   uv run data-factory status       # the ticket board
   uv run data-factory stats        # runs, pass rate, gate failures, tokens and cost per lane
   ```

Real lanes spend your plan's usage. When a lane hits its limit, the factory rests that lane
(`cooldown_minutes`) and puts the ticket back in the queue. If the lane had already written
something, that unfinished work is committed on its branch (`resume_branch` on the
ticket), and the next lane starts from it, told to continue rather than start over. The gates
still check every commit against the ticket's original base, the unfinished one included.

### Approving a finished ticket

A finished ticket's card shows what was checked: the exact commit, where main was, and one line from
each check. Acceptance lines are listed as not checked automatically, so you read those yourself.
This record is saved in `.factory/verifications/`, so it survives a restart.

- **Approve and merge into main** moves main on your computer to exactly that commit (a fast-forward),
  so main gets the very tree whose checks passed. Nothing is uploaded.
- Approval is refused once anything it covers has changed: the ticket's branch, the checks in
  `factory.yaml`, or main itself. The card then offers **Check again**, which re-checks the work on
  the newest main; work that still passes needs no AI.
- **Reject** keeps the work on its branch; **Put back in the queue** has an AI continue from it.
- With a GitHub remote, **Send to GitHub instead** pushes the same checked commit and opens a pull
  request if `gh` is installed.

Nothing leaves your computer before you press one of these. Teams whose computers hand work to each
other can turn this off: see `push_before_approval` in `docs/TEAM.md`.

### Tickets

```yaml
tickets:
  - key: CSV-1
    summary: Count missing values per column
    difficulty: medium          # lanes take the difficulties listed in their `takes`
    kind: impl                  # impl tickets may not edit tests/
    files: [app/profiling.py]
    acceptance: ["count_missing(frame) returns {column: missing count}"]
    status: todo
  - key: CSV-2
    summary: Tests for missing-value counts
    kind: tests                 # tests tickets may only edit tests/
    covers: CSV-1               # written by a different lane than the one that built CSV-1
    files: [tests/test_profiling.py]
    status: todo
```

`demo/tickets.yaml` is a complete example.

## Commands

| Command | What it does |
|---|---|
| `data-factory demo [--dir DIR]` | Simulated lanes on a throwaway copy; no subscription, no tokens |
| `data-factory doctor` | Setup check; creates your `lanes.local.yaml` |
| `data-factory setup [--project DIR --check CMD --use AI]` | What this computer has; with a project, sets it up (for your own AI to run) |
| `data-factory plan` | What each lane would pick now, and why other tickets are blocked |
| `data-factory run [--once] [--lanes claude,codex]` | Run the enabled lanes |
| `data-factory status` | Ticket board |
| `data-factory stats` | Per lane: runs, passed, pass rate, tries, gate failures, limit hits, tokens, cost |
| `data-factory gate [all\|lint\|format\|test\|smoke\|protect]` | The deterministic checks, 0 tokens |
| `data-factory bench A\|B\|C [--dry-run]` | One experiment run, judged by the hidden tests (see Results) |
| `data-factory dashboard` | Opens the results dashboard in your browser |
| `data-factory app [--port N] [--no-browser]` | The app: live lanes, tickets with Draft it, history |
| `data-factory demo --app` | Demo part 1, then the app over the simulated lanes |

Run each command as `uv run data-factory ...`, or activate `.venv` first.

## Configuration

- `factory.yaml` holds the shared settings: the project's **contract** (its checks as plain commands,
  which files are tests, and which files are check settings no agent may edit), the lanes and their
  commands, attempts and timeouts. The factory runs the checks itself, in its own process, on a clean
  copy of the agent's exact commit, so nothing the agent writes can change how it is judged. Swap the
  `contract` block to use the factory on another kind of project; `docs/stacks/godot.yaml` is an
  example.
- `lanes.local.yaml` holds personal overrides: which lanes you enable, your worker name.
- Lane keys: `usage_format` (`claude-json` or `codex-jsonl`) makes runs log tokens and cost.
  `prices` (USD per million tokens) estimates the cost when a CLI reports none, as Codex does;
  those rows are marked `cost_source: estimated`.

## Learned routing

With `routing: learned` (the default in `factory.yaml`), a ticket that several free lanes could
take goes to the lane with the lowest **expected cost per finished ticket** of the same kind
(`impl` or `tests`) and difficulty, from `.factory/runs.jsonl`:

1. Each lane's pass rate is uncertain, so it is a **Beta(1 + passes, 1 + failures)** distribution.
   A lane with no runs yet is Beta(1, 1): any rate is equally likely. Usage-limit stops do not
   count as failures.
2. **Thompson sampling**: draw one pass rate per lane, score each lane by mean cost / drawn rate,
   and pick the lowest. A lane with many good, cheap runs wins most tickets; a lane with few runs
   draws widely, so it still gets tried now and then and its estimate improves.
3. A lane without a known cost is scored at the typical cost of the others, so it is judged on
   its pass rate alone.

Rules win over routing: a ticket's own `lane:` always, and `takes` and "tests by a different lane" whenever
another lane can do it. With only one AI on, it does everything, and the review note says who wrote the tests.
Busy lanes and lanes resting after a usage limit are left out, so a ticket never waits for a lane
that is not free. `data-factory plan` shows the numbers behind each choice, and the run log shows
each decision, for example:

```
[sim-codex] routed DEMO-5 (impl, medium) here: sim-codex $0.004/success (1 run), sim-claude $0.009/success (1 run)
```

Set `routing: first-free` to let whichever lane asks first take the ticket.

## Safety

Lanes run AI agents that edit files and run commands. By default each lane works only inside its
own git worktree, but the CLI itself runs as you. For stronger isolation, run lanes in Docker
(`isolation: docker`; see [docs/DOCKER.md](docs/DOCKER.md)). Then the agent sees only the
ticket's worktree, without your home folder or SSH keys. The network stays open because the
agent needs its API.

## Development

```bash
uv run python -m unittest discover -s tools/tests -t .   # factory tests
uv run data-factory gate all                             # lint, format, tests, smoke, protect
uv run pre-commit install                                # gates on commit, factory tests on push
```

Where each kind of test goes, and why app tests may not import `tools`: [docs/TESTING.md](docs/TESTING.md).

## Results: a first A/B/C pilot

The same goal (two library functions and their tests, from `demo/tickets.yaml`) was built three
ways, and each result was judged by the same 9 hidden tests in `bench/hidden_tests/`. The agents
never see those tests: they were written before any run and are copied in only after the work ends.

| Condition | Setup | Hidden tests | Wall time | Cost |
|---|---|---|---|---|
| **A** | one Claude session, whole goal as one prompt, no factory | 9/9 | 35 s | $0.58 |
| **B** | factory, 4 tickets, two Claude lanes | 9/9 | 51 s | $1.80 |
| **C** | factory, 4 tickets, Claude + Codex (tests written by the other vendor) | 9/9 | 67 s | $0.98 |

Models: `claude-opus-5-5` and `gpt-6-luna`, pinned for every condition. Gate failures: 0 in all three.

What this pilot suggests:

- **Splitting the goal into tickets cost about 3x more** (A vs B) with no gain on this goal. Each
  ticket is a fresh agent session that reads the project again: 237K cached Claude tokens in A,
  711K in B.
- **Giving half the tickets to a second vendor cut that cost by about 46%** (B vs C).
- **The gates caught nothing here**, because the goal is small and precisely specified. The demo
  (`data-factory demo`) shows a gate catching a bug and the retry fixing it.

Read these numbers with care:

- **n = 1 per condition.** This is a pilot, not proof; one more run could change the order.
- **Cost is a list-price equivalent, not a bill.** On a subscription a run uses part of your plan.
  Claude reports its cost; Codex prints none, so its cost is estimated from OpenAI's published API
  prices (in `factory.yaml`) and marked `estimated` in the data.
- **Tokens are not added across vendors**: they count tokens differently. Compare cost instead.

The raw rows are in `data/bench/`. `data-factory dashboard` shows them with a per-lane table and a
recommendation: each lane's pass rate as a Beta(1,1) posterior, (passes + 1) / (runs + 2), and
the expected cost per success, mean cost / posterior pass rate.

To repeat the experiment on your own subscriptions: `uv run data-factory bench A` (then `B`, `C`).
Add `--dry-run` to check the pipeline with simulated agents first; it spends no tokens.

## License

Proprietary. Copyright (c) 2026 Muhaddis Rehman. All rights reserved. Use requires the owner's
written permission; see [LICENSE](LICENSE). Third-party libraries keep their own licenses.
