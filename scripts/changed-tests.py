#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Prints what the ci must test for the files that changed since a commit.

`multicz changed` names the components that changed, and the ones that ship them: the web app
releases the ssr, which releases its chart. This says whether to test:

- services: the sources, the images and the stack of application/, when a component that
  publishes an image changed;
- charts: the charts of application/, when a component that publishes a chart changed;
- infra: the modules and the wiring of infra/.

multicz versions what is shipped: a file of these directories that belongs to no component
(their tests, a lock) runs all the tests of its directory, but documentation runs none.

For multicz, all the roles are one component, and so is the whole of kubernetes/. Their tests
take minutes, each on its own runner, so `hosts` is more precise. It lists directories of
tests/, named after a role or a component of kubernetes/, and tests/kubernetes/. A test runs
when its own files changed, or something it uses: the roles it calls with run_role(), the
components it calls with run_components() and what they wait for, the modules it imports, and
the scripts it names. This is read in the tests and in the development environment, so there
is no list to keep. tests/kubernetes/ runs for every change of kubernetes/.

A file that this script does not know runs everything, and so does a call without a commit.

`--released` prints the commit that the ci of main gives: the last release. The ci succeeded
before it, so what came earlier is tested. A deployment also makes a tag, but without the ci: its
tags do not count.

Usage: uv run --only-group release scripts/changed-tests.py [commit | --released]
"""

import json
import re
import subprocess
import sys
from pathlib import Path

from multicz.config import ComponentMatcher, load_config

ROOT = Path(__file__).resolve().parent.parent

# What changes no test: documentation and its site, versions.
DOCUMENTATION = re.compile(r".*\.md|docs/.*|zensical\.toml|LICENSE|(.*/)?multicz(\.component)?\.toml|\.multicz/.*")

# What neither application/ nor infra/ uses.
ELSEWHERE = re.compile(
    r"""
    (?:roles|playbooks|meta|kubernetes|inventories|tests)/.*
    | scripts/(?!changed-tests\.py).*
    | \.github/(?!workflows/ci\.yml|actions/).*
    | \.gitleaks\.toml | \.trivyignore\.yaml
    | ansible\.cfg | galaxy\.yml | requirements\.yml | pyproject\.toml | uv\.lock | \.python-version | \.gitignore
    """,
    re.VERBOSE,
)

# What a release writes, and multicz leaves out of what changed.
WRITTEN = re.compile(r"(.*/)?CHANGELOG\.md")

# The tags of the deployments, as multicz.toml names their components.
DEPLOYMENTS = ("ansible-*", "terragrunt-*", "kubernetes-*-v*")

# What the tests of a host do not use.
UNUSED = re.compile(
    r"""
    application/.* | infra/.* | inventories/.*
    | playbooks/.* | roles/version/.*
    | \.gitleaks\.toml | \.trivyignore\.yaml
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
        uses.update(f"scripts/{script.name}" for script in scripts if re.search(rf"\b{re.escape(script.stem)}\b", text))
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
    if DOCUMENTATION.fullmatch(path) or UNUSED.fullmatch(path):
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
        # What it runs is in files of their own.
        return "scripts/runbook.py" if parts[1] == "runbooks" else path
    return "*"


def select(root, files):
    known = suites(root)
    changed = {used(root, path, known) for path in files}
    if "*" in changed:
        return sorted(known)
    if any(name and name.startswith("component/") for name in changed):
        changed.add("kubernetes")
    return sorted(name for name, uses in known.items() if uses & changed or f"tests/{name}" in changed)


def publishes(config, components):
    """The types of the artifacts of these components: docker, helm."""
    return {artifact.type for name in components for artifact in config.components[name].artifacts}


def decide(root, files, changed):
    """What to test, from the files that changed and the components that multicz names."""
    config = load_config(root / "multicz.toml")
    owners = {path: ComponentMatcher(config.components).match(path) for path in files}
    # multicz reads the commits, but for the ones of a release: it must agree with the files.
    unknown = not {name for path, name in owners.items() if name and not WRITTEN.fullmatch(path)} <= set(changed)

    def shared(directory):
        """A file of the directory that no component ships, or one that everything uses."""
        for path, owner in owners.items():
            if owner or DOCUMENTATION.fullmatch(path) or ELSEWHERE.fullmatch(path):
                continue
            if path.startswith(f"{directory}/") or not path.startswith(("application/", "infra/")):
                return True
        return unknown

    published = publishes(config, changed)
    infra = any(path.startswith("infra/") for name in changed for path in config.components[name].paths)
    return {
        "hosts": sorted(suites(root)) if unknown else select(root, files),
        "services": "docker" in published or shared("application"),
        "charts": "helm" in published or shared("application"),
        "infra": infra or shared("infra"),
    }


def output(root, *command):
    return subprocess.run(command, cwd=root, stdout=subprocess.PIPE, text=True, check=True).stdout


def last_release(root):
    """The tag of the last release before this commit, nothing when there is none."""
    excluded = [f"--exclude={pattern}" for pattern in DEPLOYMENTS]
    command = ["git", "describe", "--tags", "--abbrev=0", *excluded]
    return subprocess.run(command, cwd=root, stdout=subprocess.PIPE, text=True).stdout.strip()


def main():
    base = sys.argv[1] if len(sys.argv) > 1 else ""
    if base == "--released":
        print(last_release(ROOT))
        return
    if base:
        files = output(ROOT, "git", "diff", "--name-only", "--no-renames", f"{base}...HEAD").splitlines()
        changed = json.loads(output(ROOT, "multicz", "changed", "--since", base, "--output", "json"))["changed"]
        decision = decide(ROOT, files, changed)
    else:
        decision = {"hosts": sorted(suites(ROOT)), "services": True, "charts": True, "infra": True}
    print(json.dumps(decision))


if __name__ == "__main__":
    main()
