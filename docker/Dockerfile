# Image for lanes with `isolation: docker`. The agent runs here and only sees the ticket's worktree.
# Build once (and again to update the CLIs):  docker build -t factory-lane -f docker/Dockerfile .
FROM node:22-bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends bash ca-certificates curl git python3 python3-venv \
    && rm -rf /var/lib/apt/lists/*

# Python 3.12 + the project's dependencies, so the agent can run `python tools/gate.py all` itself.
# The factory still re-runs the gates outside the container.
COPY pyproject.toml uv.lock /opt/project/
RUN curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh \
    && cd /opt/project && UV_PYTHON_INSTALL_DIR=/opt/uv-python UV_PROJECT_ENVIRONMENT=/opt/py uv sync --frozen --python 3.12 --no-install-project
ENV PATH=/opt/py/bin:$PATH

# Lane CLIs. Installed outside /home/node because that folder is replaced by the login volume.
RUN npm install -g @openai/codex @anthropic-ai/claude-code && npm cache clean --force
RUN curl -fsSL https://antigravity.google/cli/install.sh | bash -s -- --dir /opt/agy
ENV PATH=/opt/agy:$PATH

# Not root. The node image's user is uid 1000 with home /home/node.
USER node
WORKDIR /work
