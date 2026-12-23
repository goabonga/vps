#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Prints the tests that change a host to run for the files that changed since a commit.

They are the directories of tests/ named after a role or a component of kubernetes/, and
tests/kubernetes/.

A test runs when its own files changed, or something it uses: the roles it calls with
run_role(), the components it calls with run_components() and what they wait for, the
modules it imports, and the scripts it names. This is read in the tests and in the
development environment, so there is no list to keep. tests/kubernetes/ runs for every
change of kubernetes/. A file that this script does not know runs every test, and so does a
call without a commit.

Usage: scripts/changed-tests.py [commit]
"""

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# What no test uses.
UNUSED = re.compile(
    r"""
    .*\.md | LICENSE | SECURITY.* | multicz\.toml | \.multicz/.*
    | application/.* | infra/.* | inventories/.*
    | playbooks/.* | roles/version/.*
    | \.github/(?!workflows/ci\.yml).*
    """,
    re.VERBOSE,
)


def needs(root, names):
    """The components, and all those they wait for in the development environment."""
    found, left = set(), set(names)
    while left:
        name = left.pop()
        found.add(name)
        path = root / "kubernetes" / "environments" / "development" / f"{name}.yaml"
        waits = re.search(r"^  dependsOn:\n((?:    .*\n)+)", path.read_text(), re.MULTILINE) if path.exists() else None
        left |= set(re.findall(r"- name: (\S+)", waits[1]) if waits else ()) - found
    return {f"component/{name}" for name in found}


def suites(root):
    """What each directory of tests uses: names of roles, modules, scripts, component/<name>."""
    found = {}
    scripts = [path for path in (root / "scripts").iterdir() if path.is_file()]
    for path in sorted(root.glob("tests/*/test_*.py")):
        name = path.parent.name
        places = (root / "roles" / name, root / "kubernetes" / "components" / name)
        if name != "kubernetes" and not any(place.is_dir() for place in places):
            continue
        text = path.read_text()
        uses = found.setdefault(path.parent.name, {path.parent.name})
        uses.update(re.findall(r"""run_role\(\s*["'](\w+)["']""", text))
        uses.update(f"{name}.py" for name in re.findall(r"^(?:from|import) (\w+)", text, re.MULTILINE))
        uses.update(f"scripts/{script.name}" for script in scripts if script.stem in text)
        if "cilium_files" in text:
            uses |= {"component/cilium", "component/gateway-api"}
        if "flux_files" in text:
            uses.add("component/flux")
        for call in re.findall(r"run_components\(([^)]*)\)", text):
            uses |= needs(root, ["flux", "gateway-api", "cilium", *re.findall(r"""["']([\w-]+)["']""", call)])
            uses |= {"k3s", "cilium", "flux", "cluster.py", "served.py"}
        if "component/step-ca" in uses:
            uses |= {"authority.py", "scripts/step-ca.py"}
    return found


def used(root, path, known):
    """What a file belongs to: a name that suites() gives, None for nothing, "*" for everything."""
    if UNUSED.fullmatch(path):
        return None
    parts = path.split("/")
    if parts[0] == "roles" and len(parts) > 2:
        # A role without tests is only checked by the lint.
        return parts[1] if parts[1] in known else None
    if parts[0] == "tests" and len(parts) == 2 and any(parts[1] in uses for uses in known.values()):
        return parts[1]
    if parts[0] == "tests" and len(parts) > 2:
        return f"tests/{parts[1]}"
    if parts[:2] == ["kubernetes", "components"] and len(parts) > 3:
        return f"component/{parts[2]}"
    if parts[:2] == ["kubernetes", "environments"] and len(parts) == 4 and parts[3] != "kustomization.yaml":
        return f"component/{Path(path).stem}"
    if parts[0] == "kubernetes":
        return "kubernetes"
    if parts[0] == "scripts" and path != "scripts/changed-tests.py":
        # Every test uses the scripts that the fixtures run.
        if Path(path).name in (root / "tests" / "conftest.py").read_text():
            return "*"
        return path
    return "*"


def select(root, files):
    known = suites(root)
    changed = {used(root, path, known) for path in files}
    if "*" in changed:
        return sorted(known)
    if any(name and name.startswith("component/") for name in changed):
        changed.add("kubernetes")
    return sorted(name for name, uses in known.items() if uses & changed or f"tests/{name}" in changed)


def main():
    known = sorted(suites(ROOT))
    if len(sys.argv) > 1 and sys.argv[1]:
        command = ["git", "diff", "--name-only", "--no-renames", f"{sys.argv[1]}...HEAD"]
        files = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, text=True, check=True).stdout.splitlines()
        known = select(ROOT, files)
    print(json.dumps(known))


if __name__ == "__main__":
    main()
