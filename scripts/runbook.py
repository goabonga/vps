#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Runs a runbook of scripts/runbooks/ from the workflow `runbook`.

Everything that somebody typed comes from the environment, and must be one of the values that the
files allow. No command does: they are all in the files, and docs/runbooks/ shows the same ones.
What is printed is public.

  check  says whether this person may run this runbook, and what it needs. It needs no secret.
  run    checks again, since GitHub can start one job again without the others, then runs it.
         With DRY_RUN, it only reads, and prints what it would change.

A file of scripts/runbooks/ holds the `page` of docs/runbooks/ that it automates, the values
allowed for `component` with what they replace in the commands, `release: true` when it needs one,
and either `steps` or a `script` that changes the repository. A step is a command to `read`, to
`change`, or to `wait` for what was changed.

Usage: scripts/runbook.py check|run
  RUNBOOK, ENVIRONMENT, COMPONENT, RELEASE, DRY_RUN  what was asked for
  RUNBOOK_OPERATORS  who may ask, besides the owner: logins, separated by commas
  RUNBOOK_SSH        how to reach the server, such as "ssh ubuntu@<server>"
  KUBECTL            instead of RUNBOOK_SSH: how to reach a cluster from here
"""

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
RUNBOOKS = {path.stem: path for path in sorted((ROOT / "scripts" / "runbooks").glob("*.yaml"))}
# The development environment is a VM that GitHub does not reach.
ENVIRONMENTS = {path.name for path in (ROOT / "kubernetes" / "environments").iterdir()} - {"development"}
RELEASE = r"kubernetes-v[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}"
ADDRESS = re.compile(r"\b[0-9]{1,3}(?:\.[0-9]{1,3}){3}\b|(?<![\w:])(?:[0-9a-fA-F]{0,4}:){3,7}[0-9a-fA-F]{0,4}(?![\w:])")
TIMEOUT = 360


class Refused(Exception):
    """A request that must not run. Its message never repeats what was typed."""


def asked(name):
    return os.environ.get(name, "")


def check_operator():
    """The person who started the run, and the one who started it again, must both be known."""
    owner = asked("GITHUB_REPOSITORY_OWNER").lower()
    if not owner:
        raise Refused("the owner of the repository is not known")
    allowed = {owner, *(login.strip().lower() for login in asked("RUNBOOK_OPERATORS").split(","))} - {""}
    for name in ("GITHUB_ACTOR", "GITHUB_TRIGGERING_ACTOR"):
        if asked(name).lower() not in allowed:
            raise Refused("only the owner and the logins of RUNBOOK_OPERATORS may run a runbook")
    if asked("GITHUB_REF") != "refs/heads/main":
        raise Refused("a runbook only runs from main")


def choose():
    """The runbook that was asked for, and what replaces the names of its commands."""
    if asked("RUNBOOK") not in RUNBOOKS:
        raise Refused(f"unknown runbook, not one of: {', '.join(RUNBOOKS)}")
    runbook = yaml.safe_load(RUNBOOKS[asked("RUNBOOK")].read_text())
    if asked("ENVIRONMENT") not in ENVIRONMENTS:
        raise Refused(f"unknown environment, not one of: {', '.join(sorted(ENVIRONMENTS))}")
    if asked("DRY_RUN") not in ("true", "false"):
        raise Refused("DRY_RUN must be true or false")
    components = runbook.get("component", {"": {}})
    if asked("COMPONENT") not in components:
        known = ", ".join(components)
        raise Refused(f"the component must be one of: {known}" if known else "this runbook takes no component")
    if not runbook.get("release") and asked("RELEASE"):
        raise Refused("this runbook takes no release")
    if runbook.get("release") and not re.fullmatch(RELEASE, asked("RELEASE"), re.ASCII):
        raise Refused("the release must look like kubernetes-v1.2.3")
    return runbook, components[asked("COMPONENT")]


def changes(runbook):
    """Whether this run may change the cluster, and so must wait for the deployments."""
    return asked("DRY_RUN") == "false" and any("change" in step for step in runbook.get("steps", []))


def show(text):
    """Prints what a command answered. The mark keeps GitHub from reading a line as an order."""
    for line in text.splitlines()[-200:]:
        print("|", ADDRESS.sub("<address>", "".join(c for c in line if c.isprintable()))[:300])
    sys.stdout.flush()


def call(command):
    words = shlex.split(command)
    if asked("RUNBOOK_SSH"):
        if words[0] == "kubectl":
            words[:1] = ["sudo", "/usr/local/bin/k3s", "kubectl"]
        # ssh gives one line to a shell.
        words = [*shlex.split(asked("RUNBOOK_SSH")), shlex.join(words)]
    elif words[0] == "kubectl":
        words[:1] = shlex.split(asked("KUBECTL") or "kubectl")
    try:
        run = subprocess.run(words, capture_output=True, text=True, check=False, timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        run = None
    if run is not None:
        show(run.stdout)
    if run is None or run.returncode:
        # Its messages may name the server.
        print("It failed. The messages of the command are not shown here, since this page is public.")
        return False
    return True


def run_steps(runbook, values):
    """Every step to read runs, whatever the others say. Nothing changes after a failure."""
    passed = True
    for step in runbook["steps"]:
        ((kind, command),) = step.items()
        for name, value in values.items():
            command = command.replace(f"<{name}>", value)
        if kind != "read" and asked("DRY_RUN") == "true":
            print(f"$ {command}\nNot done: this is a dry run.", flush=True)
        elif kind != "read" and not passed:
            print(f"$ {command}\nNot done: a step before it failed.", flush=True)
        else:
            print(f"$ {command}", flush=True)
            passed = call(command) and passed
    return passed


def main():
    if sys.argv[1:] not in (["check"], ["run"]):
        sys.exit("usage: scripts/runbook.py check|run")
    try:
        check_operator()
        runbook, values = choose()
    except Refused as error:
        sys.exit(f"Refused: {error}.")
    if sys.argv[1] == "check":
        print(f"changes={str(changes(runbook)).lower()}")
        print(f"needs={'repository' if 'script' in runbook else 'cluster'}")
        return
    if "script" in runbook:
        command = [ROOT / runbook["script"], asked("COMPONENT"), asked("RELEASE")]
        passed = subprocess.run(command, check=False, cwd=ROOT).returncode == 0
    else:
        passed = run_steps(runbook, values)
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
