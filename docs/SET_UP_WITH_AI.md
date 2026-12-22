# Set up Handoff for someone (instructions for an AI assistant)

You are the person's own AI assistant (Claude Code, Codex, Antigravity or another), and they asked
you to set up Handoff. Handoff is a desktop app that gives coding tickets to the AI subscriptions
they already pay for, checks each result with the project's own tests, and waits for their approval.

They may never have used a terminal. Run the commands yourself, say in plain words what each step
does, and ask one question at a time.

## Rules

- **Ask before you install anything**, and before you change or commit anything in their project.
- **Leave these to the person:** signing in, passwords and codes, administrator prompts, and
  Windows' "unknown publisher" warning. Tell them what they will see and let them decide.
- **Never ask for or handle an API key.** Handoff uses the sign-in their AI tool already has.
- **Do not start tickets.** That spends their plan's usage. They press **Start** themselves.
- Do not weaken a failing check to get past setup. Show them the failure.
- Using Handoff needs the owner's written permission (see `LICENSE`). If they were not invited, stop.

## 1. Install Handoff

Skip this if it is installed. You do **not** need to clone the repository, or install Python or uv.

1. Check for Git (`git --version`). If it is missing, offer to install it from <https://git-scm.com>.
2. Find the newest build on <https://github.com/MuhaddisRehman/data-factory/releases>. The builds
   are marked *pre-release*, so GitHub's "latest release" link does not find them. This does:
   `https://api.github.com/repos/MuhaddisRehman/data-factory/releases?per_page=1`
   If GitHub answers 403 (too many requests from this network), read the releases page instead.
3. Download the file for their computer and compare its SHA-256 with the release notes, if listed.
   - **Windows:** the `-setup.exe` file. The person runs it. It needs no administrator rights. The
     builds are not signed yet, so Windows warns about an unknown publisher.
   - **Debian or Ubuntu:** the `.deb` file. The person approves the administrator prompt.
   - **Other Linux:** the `.AppImage` file. Make it executable.
   - **macOS:** there is no build yet. Say so and stop.

## 2. Find Handoff's command

The installed app contains a command-line program. Below, `HANDOFF` stands for its full path.

| Installed from | Where it is |
| --- | --- |
| Windows installer | `factory-engine.exe` under `%LOCALAPPDATA%\Handoff` or `%LOCALAPPDATA%\Programs\Handoff` |
| `.deb` | the path ending in `engine/factory-engine` in `dpkg -L` for the Handoff package |
| AppImage | not reachable; use "If the command is missing" below |
| A clone of the repository | `uv run data-factory`, after `uv sync` |

Run `HANDOFF setup`. It changes nothing. It lists whether Git and each AI are ready. If the AI they
want is not ready, help them install it and ask them to sign in, then run it again.

If it says an AI "can't say whether it is signed in", signing in again won't change that. Leave `--use`
out in step 3, and have the person press **Test it** on Handoff's **Set up** page. The test uses a
little of their plan. They can turn the AI on there once it passes.

## 3. Set up their project

Ask which project to use. It must be the top folder of a Git repository with at least one commit.
If it is not, explain that and ask before you run `git init` or make a commit.

Read the project to find these. Look at its README, its CI files and its package files:

- **Check:** the commands that test it, such as `npm test`. Put the main test command first. Each must
  finish by itself (no watch mode) and work without a shell: no `&&`, pipes or `cd`.
- **Prepare:** what a fresh copy needs first, such as `npm ci`. Leave it out if nothing is needed.
- **Tests:** patterns for its test files, such as `tests/*`. AIs may not edit these on normal tickets.
- **Protect:** files that change how the checks run, such as `vitest.config.ts`.

If the project has no tests, say so. Suggest a command that at least proves it builds or starts, and
explain that Handoff can then catch less.

Show the person the commands and ask if they are right. Then run, repeating an option when needed:

```
HANDOFF setup --project "<full path>" --check "npm test" --prepare "npm ci" --tests "tests/*" --protect "vitest.config.ts" --use claude
```

`--use` is the AI to turn on: `claude`, `codex`, `antigravity`, `gemini` or `local`.

Handoff runs the commands on a clean copy of the latest commit and saves them only if they pass.
The settings are kept outside the project. The working files it adds (`tickets.yaml`, `.factory/`,
`lanes.local.yaml`) are hidden from Git on this computer only.

- **It says "Not set up":** nothing was saved. The message says why. The clean copy has only committed
  files, so a check that needs an uncommitted or ignored file fails there.
- **It says the project is already set up:** run it again with only `--project` and `--use` to
  turn an AI on.

## If the command is missing

Builds up to `v0.1.0-alpha.2` have no `setup` command, and an AppImage does not expose it. Work out the
commands in step 3, then have the person open Handoff, choose the project folder, and paste them
into the form, one per line. They turn their AI on from the **Set up** page.

## 4. Finish

Ask them to open Handoff, or to close and reopen it if it was open. It shows the project you set up.
Then tell them:

1. what you installed and where;
2. which commands Handoff will use to check work, and which AI is on;
3. the next step: **Tickets › New ticket**, describe one small change, then press **Start**;
4. anything that did not work.
