#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Waits until Flux runs in a cluster exactly what a commit describes.

Flux is asked to read its repository at once, which is the only thing written in the
cluster. Being ready is not enough, it may be about the previous commit: each object must
also have applied the revision that its source gives now.

Usage: scripts/kubernetes-wait.py <commit> [seconds]
  KUBECTL  how to reach the cluster, "kubectl" by default. Its arguments hold nothing that
           a shell changes, so that they can go through ssh.
"""

import json
import os
import shlex
import subprocess
import sys
import time

KUBECTL = [*shlex.split(os.environ.get("KUBECTL", "kubectl")), "--namespace=flux-system"]
KINDS = "gitrepositories,ocirepositories,kustomizations,helmreleases"


def kubectl(*arguments):
    """The output of a command, or None when the cluster does not answer."""
    try:
        run = subprocess.run([*KUBECTL, *arguments], check=False, stdout=subprocess.PIPE, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return None
    return run.stdout if run.returncode == 0 else None


def missing(item, sources, commit):
    """What an object still has to do, or None."""
    spec, status = item["spec"], item.get("status", {})
    ready = next((c for c in status.get("conditions", []) if c["type"] == "Ready"), None)
    if ready is None or status.get("observedGeneration") != item["metadata"]["generation"]:
        return "not looked at by Flux yet"
    if ready["status"] != "True":
        return ready["message"]
    if "sourceRef" in spec or "chartRef" in spec:
        reference = spec.get("sourceRef") or spec["chartRef"]
        wanted = sources.get((reference["kind"], reference["name"]))
        applied = status.get("lastAppliedRevision") or status.get("lastAttemptedRevisionDigest")
    else:
        reference = spec.get("ref", {})
        wanted = commit if item["metadata"]["name"] == "cluster" else reference.get("digest") or reference.get("commit")
        applied = status["artifact"]["revision"].split("sha1:")[-1]
    if wanted and applied != wanted:
        return f"at {applied}, not yet at {wanted}"
    return None


def pending(items, commit):
    """What is left to do, by object. Nothing when the cluster runs the commit."""
    sources = {
        (item["kind"], item["metadata"]["name"]): item.get("status", {}).get("artifact", {}).get("revision")
        for item in items
    }
    if ("GitRepository", "cluster") not in sources:
        return {"GitRepository/cluster": "Flux does not follow a repository"}
    found = {f"{item['kind']}/{item['metadata']['name']}": missing(item, sources, commit) for item in items}
    return {name: message for name, message in found.items() if message}


def main():
    commit = sys.argv[1]
    deadline = time.monotonic() + int(sys.argv[2] if len(sys.argv) > 2 else 900)
    asked = False
    shown = None
    while True:
        if not asked:
            now = f"reconcile.fluxcd.io/requestedAt={int(time.time())}"
            asked = kubectl("annotate", "--overwrite", "gitrepository/cluster", now) is not None
        state = kubectl("get", KINDS, "--output=json")
        left = {"cluster": "no answer"} if state is None else pending(json.loads(state)["items"], commit)
        if not left:
            print(f"The cluster runs {commit}.")
            return 0
        if left != shown:
            print("Waiting for:", *(f"  {name}: {message}" for name, message in left.items()), sep="\n", flush=True)
            shown = left
        if time.monotonic() > deadline:
            print("The cluster does not run it: too long.")
            return 1
        time.sleep(5)


if __name__ == "__main__":
    sys.exit(main())
