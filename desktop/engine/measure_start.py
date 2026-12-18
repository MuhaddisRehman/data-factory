"""Packaging spike: how long a built engine takes to print its handshake.

    python desktop/engine/measure_start.py PATH_TO_ENGINE PROJECT_FOLDER [RUNS]

Prints the time of each run and the median. The first run counts as a cold start.
"""

from __future__ import annotations

import statistics
import subprocess
import sys
import time

HANDSHAKE_PREFIX = "WORKSHOP-ENGINE "
DEFAULT_RUNS = 5


def time_one_start(engine: str, project: str) -> float:
    started = time.perf_counter()
    process = subprocess.Popen(
        [engine, "serve", "--project", project],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    try:
        line = process.stdout.readline() if process.stdout else ""
        if not line.startswith(HANDSHAKE_PREFIX):
            raise SystemExit(f"no handshake: {line!r}")
        return time.perf_counter() - started
    finally:
        if process.stdin:
            process.stdin.close()  # the engine exits when its stdin closes
        process.wait(30)


def main() -> None:
    engine, project = sys.argv[1], sys.argv[2]
    runs = int(sys.argv[3]) if len(sys.argv) > 3 else DEFAULT_RUNS
    seconds = [time_one_start(engine, project) for _ in range(runs)]
    for index, value in enumerate(seconds, start=1):
        print(f"run {index}: {value:.2f} s")
    print(f"median: {statistics.median(seconds):.2f} s")


if __name__ == "__main__":
    main()
