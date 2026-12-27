# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Runs scripts/runbook.py on the cluster of a test, as the workflow does on the server."""

import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "runbook.py"


def runbook(shell, name, **asked):
    """`shell` is the fixture: "sudo" on a runner, and ssh for the VM."""
    if shell == "sudo":
        reach = {"KUBECTL": "sudo /usr/local/bin/k3s kubectl"}
    else:
        reach = {"RUNBOOK_SSH": shell.removesuffix(" sudo")}
    environment = {
        **os.environ,
        "GITHUB_REPOSITORY_OWNER": "owner",
        "GITHUB_ACTOR": "owner",
        "GITHUB_TRIGGERING_ACTOR": "owner",
        "GITHUB_REF": "refs/heads/main",
        "ENVIRONMENT": "production",
        "DRY_RUN": "true",
        **reach,
        "RUNBOOK": name,
        **asked,
    }
    return subprocess.run([sys.executable, SCRIPT, "run"], env=environment, capture_output=True, text=True, check=False)
