#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Prints what the ci must test, from the test components that `multicz changed` names.

Everything that is tested is a component of multicz.tests.toml. It is named when its files, or the
ones of what it depends on, are not as they last passed on main: the ref refs/multicz/verified
records these, whatever the commits in between. Without the record, everything is named.

- roles: the directories of tests/ that need a host each, named after a role or a component of
  kubernetes/;
- kubernetes: whether to run tests/kubernetes/;
- services, charts, infra: the parts of application/ and of infra/.

--all names everything, whatever the record.

Usage: uv run --only-group release scripts/changed-tests.py [--all]
  After git fetch origin '+refs/multicz/verified:refs/multicz/verified'
"""

import json
import subprocess
import sys
from pathlib import Path

from multicz.config import ComponentMatcher, load_config

ROOT = Path(__file__).resolve().parent.parent
PREFIX = "test-"


def output(root, *command):
    return subprocess.run(command, cwd=root, stdout=subprocess.PIPE, text=True, check=True).stdout


def sort(root, names):
    """The jobs of the ci that test these components. What only others share has none."""
    names = [name.removeprefix(PREFIX) for name in names if name.startswith(PREFIX)]
    return {
        "roles": [name for name in names if name != "kubernetes" and any(root.glob(f"tests/{name}/test_*.py"))],
        "kubernetes": "kubernetes" in names,
        "services": [name for name in names if (root / "application" / name / "src").is_dir()],
        "charts": [name for name in names if name.startswith("chart-")],
        "infra": [name for name in names if name == "infra" or name.startswith("module-")],
    }


def select(root, files):
    """The components that a change of these files names, without any commit."""
    components = load_config(root / "multicz.toml").checked
    matcher = ComponentMatcher(components)
    found, left = set(), {name for path in files for name in matcher.match_all(path)}
    while left:
        found |= left
        left = {name for name, one in components.items() if found & set(one.depends_on)} - found
    return [name for name in components if name in found]


def main():
    if sys.argv[1:] not in ([], ["--all"]):
        sys.exit(__doc__)
    if sys.argv[1:]:
        names = list(load_config(ROOT / "multicz.toml").checked)
    else:
        names = json.loads(output(ROOT, "multicz", "changed", "--output", "json"))["changed"]
    print(json.dumps(sort(ROOT, names)))


if __name__ == "__main__":
    main()
