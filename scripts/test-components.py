#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Writes multicz.tests.toml: a component of multicz for each thing that the ci tests.

They have no version. `multicz changed` names the ones whose files, or the files of what they depend
on, are not the ones that last passed on main.

A test uses more than the directory that has its name, and this is read in the tests, so there is
no list to keep:

- a directory of tests/ named after a role or a component of kubernetes/: the roles it calls with
  run_role(), the components it calls with run_components() and what they wait for in the
  development environment, the modules it imports, and the scripts it names;
- tests/kubernetes/: the same, and the whole of kubernetes/;
- a service of application/: its files, and the services that it imports or copies in its image;
- a chart of application/, a module of infra/: its files.

What several of them share is a component too, on which they depend. What the jobs that always run
look at is `test-checks`. Documentation belongs to none.

After a change of a test, or a new role, component, service, chart or module, run it again. A test
of tests/ci runs --check, which prints the lines that are missing, and the files that no test
component holds.

Usage: uv run --only-group release scripts/test-components.py [--check]
"""

import difflib
import re
import subprocess
import sys
from pathlib import Path

import pathspec
import tomlkit

ROOT = Path(__file__).resolve().parent.parent
FILE = "multicz.tests.toml"

HEADER = """\
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

# Written by scripts/test-components.py: do not edit it, run the script again.
#
# What the ci tests, one component for each. They have no version: `multicz changed` compares their
# files with the ones that last passed on main.
#
# They are here, and not next to their files, because a test uses files of several directories.
"""

# What changes no test.
DOCUMENTATION = ["*.md", "/docs/**", "/zensical.toml", "/LICENSE", "/.multicz/**"]
# What multicz reads: only its own job looks at it.
CONFIGURATION = ["multicz.component.toml"]

# What every test of a host uses, with the scripts that the fixtures run.
HOSTS = [
    "/tests/conftest.py",
    "/tests/role.yml",
    "/.github/workflows/host.yml",
    "/ansible.cfg",
    "/galaxy.yml",
    "/meta/**",
    "/requirements.yml",
    "/pyproject.toml",
    "/uv.lock",
    "/.python-version",
    "/.gitignore",
]

# What the jobs that always run look at, with the roles that have no test.
CHECKS = [
    "/.github/**",
    "/scripts/**",
    "/playbooks/**",
    "/inventories/**",
    "/tests/ci/**",
    "/tests/collection/**",
    "/tests/environments/**",
    "/.gitleaks.toml",
    "/.trivyignore.yaml",
    "/multicz.toml",
    f"/{FILE}",
    *CONFIGURATION,
]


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


def paths_of(root, name, uses):
    """The files of what a directory of tests uses."""
    found = {f"/tests/{name}/**"}
    for use in uses:
        kind, _, rest = use.rpartition("/")
        if kind == "component" and (root / "kubernetes" / "components" / rest).is_dir():
            found |= {f"/kubernetes/components/{rest}/**", f"/kubernetes/environments/*/{rest}.yaml"}
            if (root / "kubernetes" / "components" / "sign-in" / rest).is_dir():
                # The same component, as the environments with the sign-in apply it.
                found.add(f"/kubernetes/components/sign-in/{rest}/**")
        elif kind == "scripts":
            found.add(f"/{use}")
        elif not kind and (root / "roles" / use).is_dir():
            found.add(f"/roles/{use}/**")
        elif not kind and (root / "tests" / use).is_file():
            found.add(f"/tests/{use}")
    if "scripts/runbook.py" in uses:
        # What it runs is in files of their own.
        found.add("/scripts/runbooks/**")
    if name == "kubernetes":
        found = {path for path in found if not path.startswith("/kubernetes/")} | {"/kubernetes/**"}
    return sorted(found)


def services(root):
    """The services of application/, and the other ones that each needs."""
    folders = {path.parent for file in ("pyproject.toml", "package.json") for path in root.glob(f"application/*/{file}")}
    names = sorted(folder.name for folder in folders)
    found = {}
    for name in names:
        folder = root / "application" / name
        texts = [path.read_text() for part in ("src", "tests") for path in sorted((folder / part).rglob("*.py"))]
        used = {other for text in texts for other in re.findall(r"^\s*(?:from|import) vps_(\w+)", text, re.MULTILINE)}
        if (folder / "Dockerfile").exists():
            used |= set(re.findall(r"^COPY (\w+)/", (folder / "Dockerfile").read_text(), re.MULTILINE))
        found[name] = sorted((used & set(names)) - {name})
    return found


def components(root):
    """The test components: paths, exclude_paths, depends_on."""
    found = {}

    def add(name, paths, depends_on=(), exclude=()):
        found[f"test-{name}"] = {
            "paths": paths,
            "exclude_paths": ["*.md", *CONFIGURATION, *exclude],
            "depends_on": [f"test-{other}" for other in depends_on],
        }

    known = suites(root)
    fixtures = (root / "tests" / "conftest.py").read_text()
    shared = [f"/scripts/{path.name}" for path in sorted((root / "scripts").iterdir()) if path.name in fixtures]
    untested = [f"/roles/{path.name}/**" for path in sorted((root / "roles").iterdir()) if path.name not in known]
    add("workflow", ["/.github/workflows/ci.yml", "/scripts/changed-tests.py"])
    # Its own job checks the configuration of multicz.
    found["test-checks"] = {"paths": [*CHECKS, *untested], "exclude_paths": ["*.md"], "depends_on": []}

    add("hosts", [*HOSTS, *shared], ["workflow"])
    for name, uses in known.items():
        workflow = "ansible" if (root / "roles" / name).is_dir() else "kubernetes"
        add(name, [*paths_of(root, name, uses), f"/.github/workflows/{workflow}.yml"], ["hosts"])

    needed = services(root)
    folders = [f"/application/{name}/**" for name in needed]
    whole = ["/application/**", "/.github/actions/**", *(f"/.github/workflows/{name}.yml" for name in ("application", "service"))]
    add("application", whole, ["workflow"], folders)
    for name, others in needed.items():
        charts = f"/application/{name}/charts/**"
        own = f".github/workflows/{name}.yml"
        workflow = [f"/{own}"] if (root / own).is_file() else []
        add(name, [f"/application/{name}/**", *workflow], ["application", *others], [charts])
        if (root / "application" / name / "charts").is_dir():
            add(f"chart-{name}", [charts], ["application"])

    add("infra", ["/infra/**", "/.github/actions/**", "/.github/workflows/terraform.yml"], ["workflow"], ["/infra/modules/**"])
    for path in sorted((root / "infra" / "modules").iterdir()):
        module = f"/infra/modules/{path.name}"
        add(f"module-{path.name}", [f"{module}/**"], ["infra"])
        # The table of its README is compared with its code.
        found[f"test-module-{path.name}"]["exclude_paths"] = [f"{module}/CHANGELOG.md"]
    return found


def written(root):
    """The content of the file."""

    def lines(key, values):
        return f"{key} = [\n" + "".join(f'    "{value}",\n' for value in values) + "]\n" if values else ""

    parts = [HEADER]
    for name, component in components(root).items():
        parts.append(f"\n[components.{name}]\nversioned = false\n" + "".join(lines(*item) for item in component.items()))
    return "".join(parts)


def unknown(root, files):
    """The files that no test component holds, and that are not documentation."""

    def spec(patterns):
        return pathspec.PathSpec.from_lines("gitignore", patterns)

    declared = tomlkit.parse((root / FILE).read_text()).unwrap()["components"].values()
    held = [(spec(one["paths"]), spec(one["exclude_paths"])) for one in declared]
    left = [path for path in files if not spec(DOCUMENTATION).match_file(path)]
    return [path for path in left if not any(paths.match_file(path) and not out.match_file(path) for paths, out in held)]


def check(root):
    """What is wrong, one line for each."""
    path = root / FILE
    before = path.read_text() if path.exists() else ""
    found = list(difflib.unified_diff(before.splitlines(), written(root).splitlines(), FILE, "what the tests use", lineterm=""))
    if found:
        return [*found, f"{FILE} is not up to date: run scripts/test-components.py"]
    # As multicz does: a file that git does not track, such as the output of a job, does not count.
    files = subprocess.run(["git", "ls-files"], cwd=root, stdout=subprocess.PIPE, text=True, check=True).stdout.splitlines()
    return [f"{path} belongs to no test component: say in scripts/test-components.py what tests it" for path in unknown(root, files)]


def main():
    if sys.argv[1:] == ["--check"]:
        sys.exit("\n".join(check(ROOT)) or None)
    if sys.argv[1:]:
        sys.exit(__doc__)
    (ROOT / FILE).write_text(written(ROOT))


if __name__ == "__main__":
    main()
