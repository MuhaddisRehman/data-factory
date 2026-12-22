"""Checks a built engine the way the installed app uses it, with no repository to fall back on.

    python desktop/engine/smoke_engine.py PATH_TO_ENGINE

1. With no project remembered, the engine serves the "Open a project" page.
2. Opening a project there ends the engine with the restart code.
3. Started again, the engine reopens that project and serves the control room.
4. Closing its stdin, as the app does on quit, stops it.
5. A Git project with no factory.yaml asks to be set up; setting it up proves its check on a clean
   copy, keeps the settings outside the project and restarts onto it.
6. `setup` does the same from the command line, for a person's own AI, and Handoff then opens it.

Uses a throwaway settings folder and project, and needs only Git and Python's standard library.
"""

from __future__ import annotations

import http.client
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

HANDSHAKE_PREFIX = "WORKSHOP-ENGINE "
RESTART_EXIT_CODE = 75
EXIT_SECONDS = 30
REQUEST_SECONDS = 60
FACTORY_YAML = """\
queue: yaml
yaml_queue_path: tickets.yaml
contract:
  checks:
    - name: test
      run: ["python", "-c", "print('ok')"]
lanes: {}
"""
GIT_IDENTITY = {
    "GIT_AUTHOR_NAME": "smoke",
    "GIT_AUTHOR_EMAIL": "smoke@localhost",
    "GIT_COMMITTER_NAME": "smoke",
    "GIT_COMMITTER_EMAIL": "smoke@localhost",
}


def make_project(parent: Path, name: str = "smoke-project", has_settings: bool = True) -> Path:
    project = parent / name
    project.mkdir()
    if has_settings:
        (project / "factory.yaml").write_text(FACTORY_YAML, encoding="utf-8")
    else:
        (project / "README.md").write_text("plain\n", encoding="utf-8")
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "start"]):
        subprocess.run(["git", *args], cwd=project, check=True, env=os.environ | GIT_IDENTITY)
    return project


def start(engine: str, environment: dict[str, str]) -> tuple[subprocess.Popen[str], dict[str, Any]]:
    process = subprocess.Popen(
        [engine, "serve"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        env=environment,
    )
    line = process.stdout.readline() if process.stdout else ""
    if not line.startswith(HANDSHAKE_PREFIX):
        process.kill()
        raise SystemExit(f"no handshake: {line!r}")
    return process, json.loads(line[len(HANDSHAKE_PREFIX) :])


def call(address: dict[str, Any], method: str, path: str, body: Any = None) -> tuple[int, bytes]:
    connection = http.client.HTTPConnection("127.0.0.1", address["port"], timeout=REQUEST_SECONDS)
    headers = {"X-DF-Token": address["token"], "Content-Type": "application/json"}
    connection.request(method, path, json.dumps(body) if body is not None else None, headers)
    response = connection.getresponse()
    data = response.read()
    connection.close()
    return response.status, data


def expect(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"FAILED: {message}")
    print(f"ok: {message}")


def main() -> None:
    engine = str(Path(sys.argv[1]).resolve())
    scratch = Path(tempfile.mkdtemp(prefix="handoff-smoke-"))
    project = make_project(scratch)
    environment = os.environ | {"HANDOFF_HOME": str(scratch / "home"), "PYTHONUNBUFFERED": "1"}

    process, address = start(engine, environment)
    status, page = call(address, "GET", "/")
    expect(status == 200 and b"Open a project" in page, "with no project it asks for one")
    status, data = call(address, "POST", "/api/projects/open", {"path": str(project)})
    expect(status == 200, f"it accepts the project ({data[:200]!r})")
    expect(process.wait(EXIT_SECONDS) == RESTART_EXIT_CODE, "it restarts onto the project")

    process, address = start(engine, environment)
    status, data = call(address, "GET", "/api/state")
    expect(json.loads(data).get("project") == project.name, "started again, it reopens the project")
    status, page = call(address, "GET", "/")
    expect(status == 200 and b"Control room" in page, "it serves the control room")
    if process.stdin:
        process.stdin.close()
    expect(process.wait(EXIT_SECONDS) == 0, "it stops when the app closes its input")

    plain = make_project(scratch, "plain-project", has_settings=False)
    process, address = start(engine, environment)
    status, data = call(address, "POST", "/api/projects/open", {"path": str(plain)})
    expect(
        status == 400 and json.loads(data).get("needs_setup") is True, "a plain repo asks for setup"
    )
    form = {"path": str(plain), "checks": "git --version"}
    status, data = call(address, "POST", "/api/projects/setup", form)
    expect(status == 200, f"it sets up the plain repo ({data[:300]!r})")
    expect(process.wait(EXIT_SECONDS) == RESTART_EXIT_CODE, "it restarts onto the set-up repo")
    expect(not (plain / "factory.yaml").exists(), "it adds no settings file to the project")

    process, address = start(engine, environment)
    status, data = call(address, "GET", "/api/state")
    expect(json.loads(data).get("project") == plain.name, "it opens the set-up repo")
    if process.stdin:
        process.stdin.close()
    expect(process.wait(EXIT_SECONDS) == 0, "it stops again")

    # `setup`: the command a person's own AI runs, from the same program the installer put on disk.
    described = subprocess.run([engine, "setup"], env=environment, capture_output=True, text=True)
    expect(described.returncode == 0 and "Git: ready" in described.stdout, "setup describes the PC")
    other = make_project(scratch, "ai project", has_settings=False)
    command = [engine, "setup", "--project", str(other), "--check", "git --version"]
    result = subprocess.run(command, env=environment, capture_output=True, text=True)
    expect(result.returncode == 0, f"setup sets a project up ({result.stdout[-300:]!r})")
    process, address = start(engine, environment)
    status, data = call(address, "GET", "/api/state")
    expect(json.loads(data).get("project") == other.name, "Handoff opens the project it set up")
    if process.stdin:
        process.stdin.close()
    expect(process.wait(EXIT_SECONDS) == 0, "it stops again")


if __name__ == "__main__":
    main()
