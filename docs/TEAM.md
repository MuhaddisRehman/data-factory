# Working as a team

Each person runs the dispatcher on their own computer with their **own** subscriptions.
Never share logins: consumer plans are per person, and sharing one account breaks its terms.
What is shared is the repo, the gates and the ticket board.

```
            Jira board (shared queue, claims visible to all)
             /                                   \
  your PC: dispatcher                       friend's PC: dispatcher
  lanes: claude, gemini, local              lanes: codex, gemini
             \                                   /
             GitHub repo: same gates in CI, branch protection on main
```

## One-time project setup (owner)

1. **GitHub repo.** Push this repo. Add your friend under Settings > Collaborators.
2. **Protect `main`.** Settings > Branches > add rule for `main`:
   - Require a pull request before merging, with 1 approval.
   - Require status checks: `gates`.
   - Block force pushes.
3. **Jira.** Jira Cloud's free plan covers small teams. Create a Scrum or Kanban project (key e.g. `DF`)
   with statuses **To Do**, **In Progress**, **In Review**, **Done**. Names must match `jira:` in `lanes.example.yaml`.
4. In `lanes.example.yaml`, set `jira.base_url` and `jira.project`, and commit.

## One-time setup (each person)

1. Follow the README setup.
2. In `lanes.local.yaml` set a unique `worker` name and `queue: jira`.
   Also set `push_before_approval: true`. By default nothing leaves your computer until you approve it,
   but then a friend's lane cannot write tests for your work or continue it after a usage limit.
3. Create a Jira API token (id.atlassian.com > Security > API tokens) and set env vars
   `JIRA_EMAIL` and `JIRA_API_TOKEN` (Windows: System Properties > Environment Variables).
4. `python tools/doctor.py` until clean, then `python -m tools.factory plan`.

## Writing tickets in Jira

Only issues with the label `factory` are picked up. Everything else on the board is ignored.

| Field | Where | Example |
| --- | --- | --- |
| Difficulty | label | `difficulty:easy`, `difficulty:medium`, `difficulty:hard` |
| Kind | label | `kind:impl` or `kind:tests` |
| Force a lane | label | `lane:claude` |
| Tests for an impl ticket | label | `covers:DF-12` |
| Must merge first | label | `depends:DF-9` |
| Files touched | description line | `Files: app/profiling.py, app/charts.py` |
| Acceptance | description section | `Acceptance:` then one bullet per check |

Priority is board order (rank): drag tickets up to have them picked first.

## How two people avoid colliding

- **Claims are public.** Claiming moves the issue to In Progress and adds a `[factory] worker=... lane=...` comment.
- **Same ticket at the same moment:** the earliest claim comment wins; the other dispatcher walks away.
- **Different tickets touching the same files:** never run together. If two are claimed at the same moment,
  the earlier claim keeps going and the later one goes back to To Do.
- **Team PR cap:** `max_open_agent_prs` counts open agent PRs across everyone, plus finished
  tickets waiting for approval, so the team cannot outrun review.

## Pairing across people

A `kind:tests` ticket with `covers:DF-12` waits until GAME-12 is built, then must run on a different lane
than the one that built it. That lane may be on your friend's machine. The tests branch starts from the
implementation branch, and the combined branch becomes one PR.

## Local model on an AMD RX 6700 XT (12 GB)

- On Windows, Ollama's ROCm build does not list the 6700 XT. Use Ollama's Vulkan backend instead
  (experimental at the time of writing; see Ollama's GPU docs for the switch).
- 12 GB fits 7B–14B models at 4-bit. `qwen3.5:9b` is a good default for easy tickets.
  27B+ models will not fit and fall back to the CPU.
- Give the `local` lane only `easy` tickets. Its pass rate shows up in `python -m tools.factory stats`.

## Not verified yet

- Lane CLI flags in `lanes.example.yaml` follow each tool's docs; check with `claude --help`, `gemini --help`, `codex exec --help`.
- The Jira adapter is unit-tested against Jira's data format but has not run against a live Jira site.
