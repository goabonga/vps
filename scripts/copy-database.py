#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Copies the databases now, with the job of the backup, and keeps this copy as long as the daily ones.

It ends with 0 once the copy is in the storage, and prints its name, that scripts/backup.py takes.
Otherwise it ends with 1, and nothing that needs this copy may go on.

With an environment and a commit, it is the gate of a deployment: it only makes the copy when the
commit changes what migrates a database since the last deployment that was recorded. An
environment whose backup_suspended is "true" has no copies: it says so, and lets the migration run.

Usage: scripts/copy-database.py [<env> <commit>]
  KUBECTL            how to reach the cluster, "kubectl" by default
  GITHUB_STEP_SUMMARY  where to write the name of the copy too, if it is set
"""

import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

import yaml

KUBECTL = [*shlex.split(os.environ.get("KUBECTL", "kubectl")), "--namespace=postgresql"]
CRONJOB = "postgresql-backup"
# The components whose release runs migrations.
MIGRATES = ("vps-auth", "vps-bdd")
# More than the deadline of the job, which decides.
SECONDS = 300


def fail(message):
    sys.exit(f"copy-database.py: {message}")


def git(*arguments):
    return subprocess.run(["git", *arguments], capture_output=True, text=True, check=True).stdout


def warn(message):
    print(f"::warning::{message}" if os.environ.get("GITHUB_ACTIONS") else message)


def needed(environment, commit):
    """Whether the deployment of this commit may run a migration that was not run yet."""
    def last(pattern, reference):
        return next(iter(git("tag", "--list", pattern, "--merged", reference, "--sort=-version:refname").split()), "")

    recorded = last(f"kubernetes-{environment}-v*", commit)
    # What was deployed is the last release that the record holds: main may already hold more.
    deployed = last("kubernetes-v*", recorded) if recorded else ""
    changed = [
        name
        for name in MIGRATES
        if not deployed
        or git("diff", "--name-only", deployed, commit, "--", f"kubernetes/components/{name}", f"kubernetes/environments/{environment}/{name}.yaml")
    ]
    if not changed:
        print("No migration since the last deployment: no copy is needed.")
        return False
    settings = yaml.safe_load(git("show", f"{commit}:kubernetes/environments/{environment}/{CRONJOB}.yaml"))
    if settings["spec"]["postBuild"]["substitute"]["backup_suspended"] != "false":
        warn(f"{', '.join(changed)} may change the database WITHOUT A COPY: backup_suspended is not \"false\" in {environment}")
        return False
    print(f"{', '.join(changed)} may change the database: a copy comes first.")
    return True


def kubectl(what, *arguments, content=None):
    run = subprocess.run([*KUBECTL, *arguments], input=content, capture_output=True, text=True, check=False)
    if run.returncode:
        # Its messages may name the server, and the logs of a pipeline are public.
        fail(f"{what} failed. Nothing was deployed: read the state of the cluster, then run this again")
    return run.stdout


def copy():
    """Makes a copy, and gives its name once it is sent."""
    name = f"{CRONJOB}-kept-{int(time.time())}"
    made = kubectl(
        "the search of the job of the copies", "create", "job", name, f"--from=cronjob/{CRONJOB}", "--dry-run=client", "--output=json"
    )
    job = json.loads(made)
    (dump,) = job["spec"]["template"]["spec"]["initContainers"]
    dump["env"].append({"name": "KEEP", "value": "true"})
    kubectl("the start of the copy", "create", "--filename=-", content=json.dumps(job))
    deadline = time.monotonic() + SECONDS
    ended = ""
    while not ended and time.monotonic() < deadline:
        time.sleep(3)
        state = json.loads(kubectl("the state of the copy", "get", "job", name, "--output=json"))
        ended = next(
            (c["type"] for c in state["status"].get("conditions", []) if c["type"] in ("Complete", "Failed") and c["status"] == "True"), ""
        )
    if ended != "Complete":
        fail(
            f"the job {name} made no copy. Nothing was deployed, and the database is as it was. "
            "See docs/runbooks/alert-backup-failed.md, then run this again"
        )
    # A second pod only starts when the first one failed: the last copy is the one that was sent.
    logs = kubectl("the name of the copy", "logs", f"--selector=job-name={name}", "--container=dump", "--tail=-1")
    if not (kept := re.findall(r"^kept ([0-9TZ-]+)$", logs, re.MULTILINE)):
        fail(f"the job {name} does not say that its copy is kept: deploy kubernetes/components/postgresql-backup first, without a migration")
    return max(kept)


def main():
    if len(sys.argv) not in (1, 3):
        sys.exit("usage: scripts/copy-database.py [<env> <commit>]")
    if len(sys.argv) == 3 and not needed(*sys.argv[1:]):
        return
    done = f"The copy {copy()} is in the storage, for 35 days."
    print(done)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a") as file:
            file.write(f"{done} To restore it: `scripts/backup.py restore`, with `--name`.\n")


if __name__ == "__main__":
    main()
