#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Writes in kubernetes/ that the tables of a database go back to the ones of an earlier release.

scripts/go-back.sh calls it for vps-bdd and vps-auth-tables. It says which migrations are undone, and which data go away
with them: LOSE_DATA must then be "true". It refuses a migration that cannot be undone, and a service
that still runs with the newer tables: the services go back first, since they work with both.

Only the image of the last migrations knows how to undo them. Flux cannot migrate forward again,
since Git names the revision to stay at.

  bdd   its last image stays, and the value goBack of its chart tells it. The next version of the
        chart ignores it.
  auth  its image is already the earlier one: its pod first runs the last one, once more at each
        start. The next version must remove these lines: they refuse to be applied to it.

Usage: scripts/database-back.py bdd|auth <env> <release>, from an up-to-date main with its tags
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

# The services whose image holds the migrations of each database.
SERVICES = {"bdd": ("api", "run"), "auth": ("auth",)}
START = "          # The tables go back: written by scripts/database-back.py, to remove with the next version.\n"
END = "          # The end of what scripts/database-back.py wrote.\n"
# A copy of the container of the migrations, before it, with the last image. Upgrading first makes the
# tables of an empty database, and does nothing to another one.
PATCH = """\
          - target:
              kind: Deployment
              name: auth
            patch: |
              - op: test
                path: /spec/template/spec/initContainers/0/image
                value: ghcr.io/goabonga/vps-auth:{image}
              - op: copy
                from: /spec/template/spec/initContainers/0
                path: /spec/template/spec/initContainers/0
              - op: replace
                path: /spec/template/spec/initContainers/0/name
                value: tables-back
              - op: replace
                path: /spec/template/spec/initContainers/0/image
                value: ghcr.io/goabonga/vps-auth:{last}
              - op: add
                path: /spec/template/spec/initContainers/0/command
                value: [/usr/bin/python3, -c]
              - op: replace
                path: /spec/template/spec/initContainers/0/args
                value:
                  - |
                    from alembic.config import main
                    main(["upgrade", "{revision}"])
                    main(["downgrade", "{revision}"])
"""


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


def image(service, reference):
    """The version of the image that this commit of kubernetes/ runs."""
    path = f"application/{service}/charts/vps-{service}/Chart.yaml"
    return str(yaml.safe_load(git("show", f"chart-{service}-v{chart(service, reference)}:{path}"))["appVersion"])


def migrations(database, service, reference):
    """What the image that this commit runs knows of a database: {revision: its variables}."""
    version = image(service, reference)
    known = {}
    folder = f"application/{database}/src/vps_{database}/migrations/versions/"
    for name in git("ls-tree", "--name-only", f"{service}-v{version}", folder).split():
        if name.endswith(".py"):
            found = {"file": Path(name).name, "breaks": {}, "loses": [], "irreversible": ""}
            # Read, never run.
            for node in ast.parse(git("show", f"{service}-v{version}:{name}")).body:
                target = node.targets[0] if isinstance(node, ast.Assign) else getattr(node, "target", None)
                if isinstance(target, ast.Name) and target.id in (*found, "revision", "down_revision") and node.value:
                    found[target.id] = ast.literal_eval(node.value)
            known[found["revision"]] = found
    return known


def head(known):
    (last,) = known.keys() - {found["down_revision"] for found in known.values()}
    return last


def last(database, release):
    """The commit whose image knows the most migrations since this release: a service that went back runs an older one."""
    if database == "bdd":
        return "HEAD"
    source = f"kubernetes/components/vps-{database}/source.yaml"
    commits = ["HEAD", *git("log", "--format=%H", f"{release}..HEAD", "--", source).split()]
    return max(commits, key=lambda commit: len(migrations(database, database, commit)))


def write_value(text, revision):
    """The value of the chart of bdd."""
    text = re.sub(r"^    goBack:\n(?:      .*\n)+", "", text, flags=re.MULTILINE)
    block = f'  values:\n    goBack:\n      revision: "{revision}"\n      from: "{chart("bdd", "HEAD")}"\n'
    return re.subn(r"^  values:\n", lambda _: block, text, flags=re.MULTILINE)


def write_patch(text, revision, commit):
    """The last patch of the release of auth: another one after it could change the order of the containers."""
    text = re.sub(f"{re.escape(START)}.*?{re.escape(END)}", "", text, flags=re.DOTALL)
    patch = PATCH.format(image=image("auth", "HEAD"), last=image("auth", commit), revision=revision)
    return re.subn(r"^  values:\n", lambda found: f"{START}{patch}{END}{found[0]}", text, flags=re.MULTILINE)


def main():
    if len(sys.argv) != 4 or sys.argv[1] not in SERVICES:
        sys.exit("usage: scripts/database-back.py bdd|auth <env> <release>")
    database, environment, release = sys.argv[1:]
    commit = last(database, release)
    known, wanted = migrations(database, database, commit), head(migrations(database, database, release))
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
    for service in SERVICES[database]:
        if newer & migrations(database, service, f"refs/remotes/origin/kubernetes/{environment}").keys():
            fail(f"vps-{service} still runs with the newer tables: go back with it first, and deploy it")
    if database == "auth" and head(migrations("auth", "auth", "HEAD")) != wanted:
        # Each start would undo the migrations, then run them again.
        fail("main does not run the vps-auth of this release: go back with it first, and deploy it")
    version = chart("bdd", "HEAD")
    if database == "bdd" and "\ngoBack:" not in git("show", f"chart-bdd-v{version}:application/bdd/charts/vps-bdd/values.yaml"):
        fail(f"the version {version} of the chart cannot go back")
    if lost and os.environ.get("LOSE_DATA") != "true":
        message = 'say that you accept it, with lose_data set to "true"'
        if os.environ.get("DRY_RUN") == "false":
            fail(message)
        print(f"To go on, {message}.")
    if os.environ.get("DRY_RUN") != "false":
        return
    file = Path(f"kubernetes/components/vps-{database}/release.yaml")
    before = file.read_text()
    text, count = write_value(before, wanted) if database == "bdd" else write_patch(before, wanted, commit)
    if count != 1:
        fail(f"{file} has no place for it")
    if text == before:
        fail("kubernetes/ already goes back to these tables: deploy it")
    file.write_text(text)


if __name__ == "__main__":
    main()
