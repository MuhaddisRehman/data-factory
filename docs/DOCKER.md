# Running lanes in Docker (full isolation)

A lane with `isolation: docker` runs its AI CLI inside a container. The agent can only see
the ticket's worktree, so it cannot read or change anything else on your computer, whatever
tool it uses. The factory still commits, runs the gates and pushes from your machine.

| | CLI flags only (e.g. `agy --sandbox`) | `isolation: docker` |
| --- | --- | --- |
| Shell commands outside the worktree | blocked (agy) | blocked |
| The CLI's own file tools outside the worktree | **not blocked** | blocked |
| Your other files, SSH keys, browser data | readable | not visible |
| Network | open | open (the CLI needs its API) |

## One-time setup

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows: with WSL 2) and start it.
2. Build the lane image from the repo folder (takes a few minutes, again to update the CLIs):
   ```
   docker build -t factory-lane -f docker/Dockerfile .
   ```
3. Log in to each CLI **inside the container**, once. Your Windows logins are never mounted;
   each CLI keeps its login in its own Docker volume (`factory-home-<cli>`):
   ```
   docker run -it --rm -v factory-home-claude:/home/node factory-lane claude
   docker run -it --rm -v factory-home-codex:/home/node factory-lane codex login --device-auth
   docker run -it --rm -v factory-home-agy:/home/node factory-lane agy
   ```
   If a login opens a browser link that redirects to `localhost`, use the CLI's device-code
   or paste-the-code option instead; the container cannot receive the redirect.
4. In `lanes.local.yaml`, add `isolation: docker` to a lane. The command stays the same:
   ```yaml
   lanes:
     antigravity:
       enabled: true
       isolation: docker
       command: ["agy", "-p", "{prompt}", "--dangerously-skip-permissions", "--model", "gemini-3.8-flash-medium"]
   ```
   Skipping the CLI's permission prompts is reasonable here: the container is the guardrail.
5. `python tools/doctor.py` shows `in docker image factory-lane` with `[ok]` for that lane.

## Optional per-lane settings

```yaml
    docker:
      image: factory-lane        # your own image, if you build one
      home_volume: factory-home-agy  # login volume; default is per CLI name
      memory: 4g
      cpus: 2
      pids_limit: 512
      extra_args: []                  # anything else for `docker run`
```

## What the container gets

- The worktree at `/work`. Its `.git` pointer file is mounted read-only, so `git` inside the
  container does not work and cannot damage the factory's repository. The factory does all git work.
- Python 3.12 with the project dependencies (ruff, pytest, pandas, streamlit), so `python tools/gate.py` works inside.
- No root user, no Linux capabilities, no privilege escalation, memory/CPU/process limits.
- The container is removed after each attempt, and killed if the lane times out.
