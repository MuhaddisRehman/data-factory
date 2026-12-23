---
name: pickup
description: Resume work on Handoff (the data-factory repo) in a fresh session, or save progress at the end of one. Use when the user says "pickup", "resume", "where was I", asks what is next, or says they are stopping for the day. Not for factory tickets.
---

# Pickup: resume Handoff work

Handoff is the product; `data-factory` is the repo. The coursework was submitted on 2026-12-20, so
there is no course deadline. If you were started with a `.factory/task.md` ticket, stop here and
follow `AGENTS.md` instead.

## 1. Find the real state (read only)

Plans can lag behind the work. Git and GitHub show what happened; plans show what was intended.

```
git status --short --branch
git log --oneline -10
git branch -vv --sort=-committerdate
gh pr list --state open
```

Then read:
1. `docs/plans/plan.md`: **Status** and **Resume here**.
2. `docs/plans/end-to-end-product.md`: the main track. Read **Goal**, **Milestones** and **Open**.
3. The plan for the current branch or its open PR. Match the ticket or topic in the branch name to a
   file in `docs/plans/`. Read the PR body too: it lists what was not verified.

If `gh` is missing or offline, say so and carry on with git.

## 2. Report

Keep it short:
- The current branch, uncommitted work, and open PRs, with any that overlap or conflict.
- What is done, and the one next step you recommend.
- Where the plan disagrees with git or GitHub. Name both sides; do not silently pick one.
- What is waiting on the user.

Do not claim the checks pass unless you ran them: use the `verify` skill if the user wants that.
Then ask which step to start. Do not start work before they say so.

## 3. While working

- Ask before anything that spends AI quota: a real `claude`, `codex` or `agy` run, a factory run with
  lanes enabled, or a benchmark round without `--dry-run`.
- Commit, push or open a PR only when asked. Never add AI attribution to commits or PRs.
- `AGENTS.md` lists protected paths. Editing them needs the user's permission for this piece of work.
- Never delete or overwrite `lanes.local.yaml`: it holds the user's own settings.
- Another AI may be working in this repo. Leave changes you did not make alone, and mention them.

## 4. Save progress

When the user is stopping:
1. Update **Status** and **Resume here** in `docs/plans/plan.md`: today's date, what got done (with
   commit hashes or PR numbers), the exact next step, and anything waiting on the user. Replace
   finished entries instead of adding below them.
2. Say what was checked and what was not.
3. Offer to commit it as `docs(plan): record progress on <topic>`.
