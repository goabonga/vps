#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Writes in the pages of docs/ what the sources already say.

A page asks for a block with two comments, "BEGIN" with the name of the block and "END", and
this script writes what is between them:

  role <name>       the variables of a role, from its argument_specs
  component <name>  the versions, the settings and the files of a component
  components        the table of the components, with the first words of their page
  environments      the GitHub environments
  workflows         what starts each workflow
  actions           the local actions, and the workflows that use them
  versions          the components of multicz: when each is released, and what it publishes
  scripts           the header of each script

Usage: scripts/docs-reference.py [--check]
  --check  only say which pages are not up to date; exits with 1 when there are some
"""

import ast
import json
import re
import sys
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
SOURCES = "https://github.com/goabonga/vps/blob/main"
BLOCK = re.compile(r"(<!-- BEGIN ([a-z-]+)(?: ([a-z0-9-]+))? -->\n).*?(<!-- END -->)", re.DOTALL)
IMAGE = re.compile(r"image: (?:&\w+ )?(\S+?):([^\s:@]+)@sha256:")
CLUSTERS = ("development", "production")


def link(path):
    path = path.relative_to(ROOT)
    return f"[`{path}`]({SOURCES}/{path})"


def cell(text):
    return " ".join(str(text).split()).replace("|", "\\|")


def table(header, rows):
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(cell(value) for value in line) + " |" for line in lines)


def role(name):
    """The variables of a role."""
    specs = yaml.safe_load((ROOT / "roles" / name / "meta" / "argument_specs.yml").read_text())
    parts = []
    for variable, option in specs["argument_specs"]["main"]["options"].items():
        kind = option["type"] + (f" of {option['elements']}" if "elements" in option else "")
        default = json.dumps(option["default"]) if option["default"] != "" else '""'
        parts.append(f"### `{variable}`\n\n{kind}, `{default}` by default.\n")
        parts += [f"- {re.sub(r'C[(](.*?)[)]', r'`\1`', ' '.join(line.split()))}" for line in option["description"]]
        parts.append("")
    return "\n".join(parts)


def documents(directory):
    """The objects of the files of a component."""
    for path in sorted(directory.glob("*.yaml")):
        text = re.sub(r"\$\{\w+\}", "variable", path.read_text())
        yield from (item for item in yaml.safe_load_all(text) if item and "kind" in item)


def versions(name):
    """What a component runs: the sources that Flux downloads, and the images it names."""
    directory = ROOT / "kubernetes" / "components" / name
    found = {}
    for item in documents(directory):
        if item["kind"] in ("OCIRepository", "GitRepository"):
            found[item["spec"]["url"].rsplit("/", 1)[-1]] = item["spec"]["ref"]["tag"]
        elif item["kind"] == "Cluster":
            image, tag = item["spec"]["imageName"].split("@")[0].rsplit(":", 1)
            found[image.rsplit("/", 1)[-1]] = tag
    for path in sorted(directory.glob("*.yaml")):
        for image, tag in IMAGE.findall(path.read_text()):
            found[image.rsplit("/", 1)[-1]] = tag
    return ", ".join(f"{program} `{tag}`" for program, tag in found.items()) or "none of its own"


def deployed(name, environment):
    """How an environment runs a component, or None."""
    path = ROOT / "kubernetes" / "environments" / environment / f"{name}.yaml"
    return yaml.safe_load(path.read_text())["spec"] if path.exists() else None


def described(name):
    """How production runs a component, or development when production does not have it."""
    return deployed(name, "production") or deployed(name, "development")


def waits(name):
    needs = [need["name"] for need in described(name).get("dependsOn", [])]
    return ", ".join(f"[`{need}`]({need}.md)" for need in needs) or "nothing"


def value(text):
    if not text:
        return "empty"
    return f"`{text}`" if len(text) < 70 else "set"


def setting(built, key):
    if key not in built.get("substitute", {}) and "substituteFrom" in built:
        return "read in the cluster"
    return value(built.get("substitute", {}).get(key))


def component(name):
    directory = ROOT / "kubernetes" / "components" / name
    files = [path for path in sorted(directory.rglob("*")) if path.is_file() and path.name != "kustomization.yaml"]
    rows = [
        ["Runs", versions(name)],
        ["Waits for", waits(name)],
        ["When its files go away", "it is removed" if described(name)["prune"] else "it stays in the cluster"],
        [
            "Files",
            ", ".join(f"[`{path.relative_to(directory)}`]({SOURCES}/{path.relative_to(ROOT)})" for path in files),
        ],
    ]
    if not deployed(name, "production"):
        rows.insert(0, ["Runs in", "development only"])
    text = table(["", ""], rows)
    built = {env: (deployed(name, env) or {}).get("postBuild", {}) for env in CLUSTERS}
    names = sorted(set().union(*(found.get("substitute", {}) for found in built.values())))
    if names:
        rows = [[f"`{key}`", *(setting(built[env], key) for env in CLUSTERS)] for key in names]
        text += "\n\n" + table(["Setting", *CLUSTERS], rows)
    return text


def components():
    listed = {}
    for environment in reversed(CLUSTERS):
        path = ROOT / "kubernetes" / "environments" / environment / "kustomization.yaml"
        # In the order of production, then the ones that only development has.
        listed |= dict.fromkeys(file.removesuffix(".yaml") for file in yaml.safe_load(path.read_text())["resources"])
    rows = []
    for name in listed:
        page = (DOCS / "reference" / "components" / f"{name}.md").read_text()
        # The first paragraph after the title.
        text = page.split("\n\n")[1] + ("" if deployed(name, "production") else " Development only.")
        rows.append([f"[`{name}`]({name}.md)", text, versions(name)])
    return table(["Component", "What it does", "Runs"], rows)


def environments():
    rows = []
    for path in sorted((ROOT / ".github" / "environments").glob("*.json")):
        found = json.loads(path.read_text())
        branches = ", ".join(f"`{branch}`" for branch in found["branches"])
        rows.append([f"`{found['name']}`", branches, "the owner" if found["reviewers"] else "nobody"])
    return table(["GitHub environment", "Branches that may use it", "Who approves its jobs"], rows)


def callers(used):
    """The workflows that use a local workflow or action."""
    found = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
    names = [path.stem for path in found if re.search(rf"uses: \./{re.escape(used)}(\s|$)", path.read_text())]
    return ", ".join(f"`{name}`" for name in names)


def workflows():
    rows = []
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        # YAML reads the key "on" as true.
        events = yaml.safe_load(path.read_text())[True]
        starts = []
        for event, options in events.items():
            options = options or {}
            if event == "workflow_call":
                starts.append(f"called by {callers(f'.github/workflows/{path.name}')}")
            elif event == "schedule":
                starts.append("every day" if options[0]["cron"].endswith("* * *") else "every week")
            elif event == "workflow_dispatch":
                starts.append("on demand")
            else:
                branches = ", ".join(f"`{branch}`" for branch in options["branches"])
                kind = "a push to" if event == "push" else "a pull request to"
                label = " that gets a label" if options.get("types") == ["labeled"] else ""
                starts.append(f"{kind} {branches}{label}")
        rows.append([link(path), "; ".join(starts)])
    return table(["Workflow", "Starts on"], rows)


def actions():
    rows = []
    for path in sorted((ROOT / ".github" / "actions").glob("*/action.yml")):
        description = yaml.safe_load(path.read_text())["description"]
        rows.append([link(path.parent), description, callers(f".github/actions/{path.parent.name}")])
    return table(["Action", "What it does", "Used by"], rows)


def versions_of_multicz():
    """The components, in the order of multicz.toml and of the files that it names."""
    root = ROOT / "multicz.toml"
    files = [root]
    for entry in tomllib.loads(root.read_text())["component"]["path"]:
        files += sorted(ROOT.glob(f"{entry['path']}/multicz.component.toml"))
    found = {}
    for path in files:
        for name, options in tomllib.loads(path.read_text()).get("components", {}).items():
            found[name] = (path, options)
    # A mirror writes the version of a component in a file of another one, which it releases too.
    written = {path.parent / file["file"]: name for name, (path, one) in found.items() for file in one.get("bump_files", [])}
    follows = {name: list(options.get("depends_on", [])) for name, (_, options) in found.items()}
    for name, (path, options) in found.items():
        for mirror in options.get("mirrors", []):
            follower = written.get(path.parent / mirror["file"])
            if follower and name not in follows[follower]:
                follows[follower].append(name)
    rows = []
    for name, (path, options) in found.items():
        deployed = re.match("(ansible|kubernetes|terragrunt)-", name)
        published = [f"`{artifact['ref'].replace('{version}', '<version>')}`" for artifact in options.get("artifacts", [])]
        rows.append(
            [
                f"`{name}`",
                link(path),
                "after an apply that worked" if deployed else "on `main`",
                ", ".join(f"`{other}`" for other in follows[name]) or "nothing",
                ", ".join(published) or "nothing",
            ]
        )
    return table(["Component", "Described in", "Released", "Follows", "Publishes"], rows)


def header(path):
    """The docstring of a Python script, or the first comment of a shell one."""
    if path.suffix == ".py":
        return ast.get_docstring(ast.parse(path.read_text()))
    lines = []
    for line in path.read_text().splitlines():
        if not line.startswith("#"):
            break
        lines.append(line.removeprefix("#").removeprefix(" "))
    return "\n".join(line for line in lines if not line.startswith(("!", "SPDX", "Copyright", "shellcheck"))).strip()


def scripts():
    parts = []
    for folder in ("scripts", "infra/scripts"):
        for path in sorted(path for path in (ROOT / folder).rglob("*") if path.suffix in (".sh", ".py")):
            parts.append(f"### {path.name}\n\n{link(path)}\n\n```text\n{header(path)}\n```\n")
    return "\n".join(parts)


WRITERS = {
    "role": role,
    "component": component,
    "components": components,
    "environments": environments,
    "workflows": workflows,
    "actions": actions,
    "versions": versions_of_multicz,
    "scripts": scripts,
}


def main():
    check = sys.argv[1:] == ["--check"]
    if sys.argv[1:] and not check:
        sys.exit(__doc__)
    outdated = []
    for path in sorted(DOCS.rglob("*.md")):
        text = path.read_text()
        wanted = BLOCK.sub(
            lambda found: found[1] + "\n" + WRITERS[found[2]](*filter(None, [found[3]])).strip() + "\n\n" + found[4],
            text,
        )
        if wanted != text:
            outdated.append(str(path.relative_to(ROOT)))
            if not check:
                path.write_text(wanted)
    for path in outdated:
        print(f"{path} {'is not up to date' if check else 'is written'}")
    sys.exit(bool(outdated) and check)


if __name__ == "__main__":
    main()
