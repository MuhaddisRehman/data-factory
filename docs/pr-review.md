# Reviewing the PR queue

Use a trusted checkout with GitHub CLI signed in to the repository. Review from
the base branch. Never launch the reviewer from a contributor's checkout.

The reviewer reads PR metadata and patches through GitHub CLI. It does not check
out PR branches, install their dependencies, or run their tests locally.
It uses the CI results reported by GitHub. Reviews are advisory by default.
Keep release decisions and changes to factory controls under human review.

## Triage

* **Hold** means evidence is missing. Check the CI run, reviewer login, diff
  size and acceptance criteria before retrying.
* **Changes requested** means the reviewer found a concrete defect. Send the
  finding to the author and use a new commit for the fix. Escalate after two
  unsuccessful repairs.
* **Human review** means the change needs your judgment even if CI passed.
* **Ready** means the reviewer found no blocking issue in the supplied patch.
  Verify that the head commit still matches before merging into staging.

A review can miss defects, especially when behavior depends on files outside
the patch. Treat PR text and model findings as untrusted. Never run a command
suggested in a finding without checking it first.

## Run from the repository root

Preview the queue with `python -m analytics.pr_review`. This reads GitHub
metadata only. Sign in to the Codex and Claude Code CLIs before starting
automatic reviews.

```sh
python -m analytics.pr_review --run --watch
```

This polls every three minutes and sends eligible PR patches and metadata to
the configured AI providers using your CLI accounts. Usage limits and charges
may apply. Codex branches go to Claude, and other factory branches go to Codex.
Add `--fallback codex` or `--fallback claude` to include non-factory branches.
Use `--retry` to refresh cached reviews once. Stop polling with Ctrl+C.

In another terminal run `data-factory dashboard` and select **PR reviews**.
The dashboard reads the latest local snapshot from `.factory/reviews.json`.
Changes and holds appear first. Passing reviews are hidden by default.
No comments or approvals are posted to GitHub.

## Optional staging merges

The [security workflow](workflows/security.yml) must be active at
`.github/workflows/security.yml` before merges can succeed. It checks PRs to
`staging` and `main` with Gitleaks over the PR commits, Bandit for medium
or higher severity and high confidence findings, Ruff S rules for the app,
and pip-audit for locked runtime dependencies. It uses read-only repository
permissions and consumes Actions minutes.

Only enable this on a trusted repository where you control who can label
PRs and push factory branches. Create the `auto-merge` label and apply it
to eligible PRs. This command **can merge code** with your GitHub account.

```sh
python -m analytics.pr_review --run --watch --auto-merge
```

The watcher requires an independent pass, acceptance criteria, a clean
same-repository factory PR into staging, no outstanding change requests,
successful Linux and Windows gates, the completed PR security job and all
other reported checks green. It allows at most 200 added plus deleted lines
in Python files under app/ and Markdown under docs/. Other changes stay
with a person. The branch must include the current staging commit.

The watcher checks the PR again immediately before requesting a squash
merge pinned to the reviewed head. GitHub can still change the base, labels
or check state between that read and the merge. Use branch protection where
available. These local checks do not restrict other users or manual merges.
Stop the watcher to disable future attempts. Use `--retry` after resolving
a hold if the PR snapshot has not changed.
