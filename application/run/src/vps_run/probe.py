# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Says whether the worker is ready, or alive: the probes of Kubernetes run this file.

It only reads the age of a file that the worker touches (see beat.py), and imports nothing
of Celery: a probe costs a few milliseconds.

python3 -I -S probe.py ready|alive
"""

import os
import sys
import time

BEAT_FILE = os.path.join(os.environ.get("TMPDIR", "/tmp"), "vps-run.beat")
# The worker beats every 5 seconds.
MAX_AGE = 60


def check(question: str) -> str | None:
    """What is wrong, nothing when all is well.

    Without a connection to Redis there is no file. The worker is then not ready, but it
    is alive: it tries again by itself, and a restart would not bring Redis back. An old
    file means that the worker is stuck.
    """
    try:
        age = time.time() - os.stat(BEAT_FILE).st_mtime
    except FileNotFoundError:
        return "the worker is not connected to Redis" if question == "ready" else None
    return f"the worker is stuck for {age:.0f} s" if age > MAX_AGE else None


if __name__ == "__main__":
    if sys.argv[1:] not in (["ready"], ["alive"]):
        sys.exit("usage: probe.py ready|alive")
    sys.exit(check(sys.argv[1]))
