#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Prints the objects that Flux applies in an environment, as a commit describes them.

These are the files of kubernetes/environments/<env>/, then the ones of each component
they name, with the settings of the environment. Two commits with the same output deploy
the same thing. It needs kubectl, but no cluster.

Usage: scripts/kubernetes-render.py <commit> <env>
"""

import subprocess
import sys
import tempfile
from pathlib import Path

import yaml


def kustomize(directory):
    return subprocess.run(["kubectl", "kustomize", directory], stdout=subprocess.PIPE, text=True, check=True).stdout


def render(root, environment):
    """The title and the objects of the environment, then of each of its components."""
    directory = f"kubernetes/environments/{environment}"
    wanted = kustomize(root / directory)
    yield directory, wanted
    for item in yaml.safe_load_all(wanted):
        if item["kind"] != "Kustomization" or item["spec"]["sourceRef"]["name"] != "cluster":
            continue
        path = item["spec"]["path"].removeprefix("./")
        content = kustomize(root / path)
        for name, value in item["spec"].get("postBuild", {}).get("substitute", {}).items():
            content = content.replace(f"${{{name}}}", value)
        yield path, content


def main():
    commit, environment = sys.argv[1:]
    with tempfile.TemporaryDirectory() as directory:
        archive = subprocess.run(["git", "archive", commit, "kubernetes"], stdout=subprocess.PIPE, check=True).stdout
        subprocess.run(["tar", "-x", "-C", directory], input=archive, check=True)
        for title, content in render(Path(directory), environment):
            print(f"# {title}\n{content}", end="")


if __name__ == "__main__":
    main()
