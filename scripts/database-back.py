#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Writes in kubernetes/ that the tables of the application go back to the ones of an earlier release.

scripts/go-back.sh calls it for vps-bdd. It says which migrations are undone, and which data go away
with them: LOSE_DATA must then be "true". It refuses a migration that cannot be undone, and a service
that still runs with the newer tables: the services go back first, since they work with both.

The image of the last migrations stays, as no other knows how to undo them. Flux cannot migrate
forward again, since Git names the revision to stay at. The next version of the chart ignores it.

Usage: scripts/database-back.py <env> <release>, from an up-to-date main with its tags
  DRY_RUN    "true" only shows what would change
  LOSE_DATA  "true" accepts the loss of the data that it lists
"""

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

RELEASE = Path("kubernetes/components/vps-bdd/release.yaml")
VERSIONS = "application/bdd/src/vps_bdd/migrations/versions/"
# The services whose image holds the models.
SERVICES = ("api", "run")


def fail(message):
    sys.exit(f"database-back.py: {message}")


def git(*arguments):
    done = subprocess.run(["git", *arguments], capture_output=True, text=True, check=False)
    if done.returncode:
        fail(f"git {arguments[0]} {arguments[-1]} failed")
    return done.stdout


def chart(service, reference):
    """The version of the chart that this commit of kubernetes/ installs."""
    text = git("show", f"{reference}:kubernetes/components/vps-{service}/source.yaml")
    return str(yaml.safe_load(text)["spec"]["ref"]["tag"])


def migrations(service, reference):
    """What the image that this commit installs knows: {revision: its variables}."""
    path = f"application/{service}/charts/vps-{service}/Chart.yaml"
    image = yaml.safe_load(git("show", f"chart-{service}-v{chart(service, reference)}:{path}"))["appVersion"]
    known = {}
    for name in git("ls-tree", "--name-only", f"{service}-v{image}", VERSIONS).split():
        if name.endswith(".py"):
            found = {"file": Path(name).name, "breaks": {}, "loses": [], "irreversible": ""}
            # Read, never run.
            for node in ast.parse(git("show", f"{service}-v{image}:{name}")).body:
                target = node.targets[0] if isinstance(node, ast.Assign) else getattr(node, "target", None)
                if isinstance(target, ast.Name) and target.id in (*found, "revision", "down_revision") and node.value:
                    found[target.id] = ast.literal_eval(node.value)
            known[found["revision"]] = found
    return known


def head(known):
    (last,) = known.keys() - {found["down_revision"] for found in known.values()}
    return last


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: scripts/database-back.py <env> <release>")
    environment, release = sys.argv[1:]
    known, wanted = migrations("bdd", "HEAD"), head(migrations("bdd", release))
    undone = []
    revision = head(known)
    while revision != wanted:
        if revision not in known:
            fail("this release has tables that the ones of today do not come from")
        undone.append(known[revision])
        revision = known[revision]["down_revision"]
    if not undone:
        fail("the tables did not change since this release: another component is the cause")

    print("Migrations to undo, the last one first:", *(f"  {found['file']}" for found in undone), sep="\n")
    for found in undone:
        if found["irreversible"]:
            fail(f"{found['file']} cannot be undone: {found['irreversible']}. Only a copy brings the data back")
    gone = [item.removeprefix("remove ") for found in undone for item in found["breaks"] if item.startswith("remove ")]
    if gone:
        print("They removed this. It comes back EMPTY, and its data are only in a copy:", *(f"  {item}" for item in gone), sep="\n")
    lost = [item for found in undone for item in found["loses"]]
    if lost:
        print("The data of these are LOST:", *(f"  {item}" for item in lost), sep="\n")
    newer = {found["revision"] for found in undone}
    for service in SERVICES:
        if newer & migrations(service, f"refs/remotes/origin/kubernetes/{environment}").keys():
            fail(f"vps-{service} still runs with the newer tables: go back with it first, and deploy it")
    version = chart("bdd", "HEAD")
    if "\ngoBack:" not in git("show", f"chart-bdd-v{version}:application/bdd/charts/vps-bdd/values.yaml"):
        fail(f"the version {version} of the chart cannot go back")
    if lost and os.environ.get("LOSE_DATA") != "true":
        message = 'say that you accept it, with lose_data set to "true"'
        if os.environ.get("DRY_RUN") == "false":
            fail(message)
        print(f"To go on, {message}.")
    if os.environ.get("DRY_RUN") != "false":
        return
    before = RELEASE.read_text()
    text = re.sub(r"^    goBack:\n(?:      .*\n)+", "", before, flags=re.MULTILINE)
    block = f'  values:\n    goBack:\n      revision: "{wanted}"\n      from: "{version}"\n'
    text, count = re.subn(r"^  values:\n", block, text, flags=re.MULTILINE)
    if count != 1:
        fail(f"{RELEASE} has no values")
    if text == before:
        fail("kubernetes/ already goes back to these tables: deploy it")
    RELEASE.write_text(text)


if __name__ == "__main__":
    main()
