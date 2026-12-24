#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Looks for new versions of the providers of infra/, tests them, and proposes them.

A unit is a directory with a .terraform.lock.hcl. The modules that it uses say which versions
they accept. Both are read in the files: a new module, unit or provider needs no change here.

An update takes the units of a provider to one version. A version that may break (a new major
one) is an update of its own, next to the one that may not.

Usage: scripts/provider-updates.py find <days>
         Prints, in JSON, the updates to the versions that are at least <days> days old, and the
         ones that wait. Exits with 1 when a provider could not be read: "problems" says why.
           GH_TOKEN   optional, a token for the releases of the providers on GitHub
       scripts/provider-updates.py test <update>
         Writes the update in the files, runs the checks of infra/ with the new provider,
         compares its schema with the old one, and prints a report in JSON. It changes the
         directory, and runs a program made by others: only in a copy, without any secret.
       scripts/provider-updates.py publish <found> <directory> [--dry-run] [--author <login>]
         Opens or updates the issue and the pull request of each update that find printed. The
         directory holds the reports, in <name of the update>.json. They only say what
         happened: the files are made again from the registry, and must be the tested ones.
           GH_TOKEN   a token that may write the contents, the issues and the pull requests
           ASSIGNEE   who both are assigned to, the owner of the token by default
           RUN_URL    the address of the run
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import updates
from updates import breaking, version

ROOT = Path(__file__).resolve().parent.parent
KIND = "provider"
LOCK = ".terraform.lock.hcl"
# What an update may change.
FILES = re.compile(rf"infra/[\w./-]+/(?P<name>{re.escape(LOCK)}|[\w-]+\.tf|README\.md)", re.ASCII)
HASH = re.compile(r"(h1:[A-Za-z0-9+/]{43}=|zh:[0-9a-f]{64})")
# The checks of a test, in this order. The first one decides whether there is anything to commit.
SIGNED = "The provider is signed, and the lock holds its checksums"
CHECKS = (
    SIGNED,
    "Each unit installs exactly what its lock names (`tofu init`)",
    "The modules are valid (`tofu validate`)",
    "The schema can be compared",
    "The tests of the modules pass (`tofu test`)",
    "The files are formatted (`tofu fmt`, `terragrunt hcl format`)",
    "The tables of the modules are up to date (`terraform-docs`)",
)
# What changed in a schema. True for what may stop a plan, or change more than it says.
CHANGES = {
    "gone": (True, "does not exist anymore"),
    "required": (True, "is now required"),
    "read-only": (True, "cannot be set anymore"),
    "type": (True, "has another type"),
    "replaces": (True, "says now that a change replaces the resource"),
    "deprecated": (False, "is now deprecated"),
    "state": (False, "has a new state format: the old provider cannot read the state after the apply"),
}


class Problem(Exception):
    """Why a provider cannot be updated."""


# --- What infra/ says -------------------------------------------------------


def tracked(root, *patterns):
    command = ["git", "ls-files", "--", *(f":(glob)infra/**/{pattern}" for pattern in patterns)]
    listed = subprocess.run(command, cwd=root, stdout=subprocess.PIPE, text=True, check=True).stdout
    return sorted(root / name for name in listed.splitlines())


def blocks(text, start):
    """What is between the braces of each block whose first line matches, with its position."""
    for found in re.finditer(start, text, re.MULTILINE):
        depth, end = 1, found.end()
        while depth and end < len(text):
            depth += {"{": 1, "}": -1}.get(text[end], 0)
            end += 1
        yield found, found.end(), text[found.end() : end - 1]


def address(source):
    """The whole address of a provider: registry/namespace/name."""
    parts = source.split("/")
    return "/".join(["registry.opentofu.org", "hashicorp"][: 3 - len(parts)] + parts)


def requirements(module):
    """The providers that a module asks for: address, name, constraint, and where it is written."""
    for path in sorted(module.glob("*.tf")):
        text = path.read_text()
        for _, start, inside in blocks(text, r"^\s*required_providers\s*\{"):
            for found, position, entry in blocks(inside, r"^\s*([\w-]+)\s*=\s*\{"):
                source = re.search(r'^\s*source\s*=\s*"([^"]+)"', entry, re.MULTILINE)
                constraint = re.search(r'^\s*version\s*=\s*"([^"]+)"', entry, re.MULTILINE)
                if constraint:
                    place = start + position + constraint.start(1)
                    provider = address(source[1] if source else found[1])
                    yield {"provider": provider, "name": found[1], "constraint": constraint[1], "path": path, "at": place}


def modules(directory):
    """The modules of a unit: the one that Terragrunt names, and the local ones that they call."""
    left, wiring = [directory], directory / "terragrunt.hcl"
    if wiring.exists():
        found = [re.search(r'^\s*source\s*=\s*"([^"]+)"', inside, re.MULTILINE) for _, _, inside in blocks(wiring.read_text(), r"^terraform\s*\{")]
        if not found or not found[0] or not found[0][1].startswith("."):
            raise Problem(f"cannot tell which module {wiring} uses")
        left = [(directory / found[0][1]).resolve()]
    seen = []
    while left:
        module = left.pop()
        if module in seen:
            continue
        if not list(module.glob("*.tf")):
            raise Problem(f"no module in {module}")
        seen.append(module)
        for path in sorted(module.glob("*.tf")):
            for _, _, inside in blocks(path.read_text(), r'^module\s+"[^"]+"\s*\{'):
                source = re.search(r'^\s*source\s*=\s*"(\.[^"]+)"', inside, re.MULTILINE)
                if source:
                    left.append((module / source[1]).resolve())
    return seen


def locked(text):
    """The providers of a lock file: address, version and whole block."""
    return {
        found[1]: {"version": re.search(r'^\s*version\s*=\s*"([^"]+)"', inside, re.MULTILINE)[1], "inside": inside, "at": at}
        for found, at, inside in blocks(text, r'^provider\s+"([^"]+)"\s*\{')
    }


def units(root):
    """Each unit, the versions that it locks, and its modules."""
    return {
        str(path.parent.relative_to(root)): {name: one["version"] for name, one in locked(path.read_text()).items()}
        for path in tracked(root, LOCK)
    }


# --- Versions and constraints -----------------------------------------------


def accepts(constraint, wanted):
    """Whether a constraint of Terraform accepts a version."""
    wanted = version(wanted)
    for part in constraint.split(","):
        found = re.fullmatch(r"\s*(~>|>=|<=|!=|=|>|<)?\s*(\d+(?:\.\d+){0,2})\s*", part)
        if not found:
            raise Problem(f"cannot read the constraint {constraint!r}")
        numbers = [int(number) for number in found[2].split(".")]
        limit = tuple(numbers + [0] * (3 - len(numbers)))
        fixed = max(len(numbers) - 1, 1)
        if not {
            "~>": wanted >= limit and wanted[:fixed] == limit[:fixed],
            ">=": wanted >= limit,
            "<=": wanted <= limit,
            "!=": wanted != limit,
            ">": wanted > limit,
            "<": wanted < limit,
        }.get(found[1], wanted == limit):
            return False
    return True


def widen(constraint, to):
    """The same kind of constraint, for a version that it refuses."""
    numbers = [str(number) for number in version(to)]
    simple = re.fullmatch(r"\s*(~>|=)?\s*(\d+(?:\.\d+){0,2})\s*", constraint)
    if simple and simple[1] != "~>":
        return (simple[1] + " " if simple[1] else "") + to
    return "~> " + ".".join(numbers[: simple[2].count(".") + 1] if simple else numbers[:2])


# --- The registry -----------------------------------------------------------


class Registry:
    """What the registry that the locks name says of a provider."""

    def __init__(self, provider):
        host, self.name = provider.split("/", 1)
        self.base = f"https://{host}"
        path = updates.fetch(f"{self.base}/.well-known/terraform.json").get("providers.v1")
        if not path:
            raise Problem(f"{host} has no provider")
        self.base = path if path.startswith("https://") else self.base + path
        self.packages, self.releases = {}, {}

    def versions(self):
        return [one["version"] for one in updates.fetch(f"{self.base}{self.name}/versions")["versions"]]

    def package(self, one):
        if one not in self.packages:
            self.packages[one] = updates.fetch(f"{self.base}{self.name}/{one}/download/linux/amd64")
        return self.packages[one]

    def release(self, one):
        """The release on GitHub that the registry gives the files of."""
        if one not in self.releases:
            url = self.package(one)["download_url"]
            found = re.fullmatch(r"https://github\.com/([\w.-]+/[\w.-]+)/releases/download/([\w.+-]+)/[\w.+-]+", url)
            self.releases[one] = updates.github_release(found[1], found[2]) if found else None
        return self.releases[one]

    def published(self, one):
        return (self.release(one) or {}).get("published")

    def hashes(self, old, known, new):
        """The checksums of the new version, for the platforms of the old lock."""
        before, after = (self.package(one).get("packages") for one in (old, new))
        if not before or not after:
            raise Problem("the registry gives no checksum")
        hashes = {name: set(one["hashes"]) for name, one in after.items()}
        platforms = {name for name, one in before.items() if any(h.startswith("h1:") and h in known for h in one["hashes"])}
        if not platforms:
            raise Problem(f"the lock of {old} holds none of the checksums of the registry")
        # A lock of every platform follows the ones that appear, and disappear.
        wanted = set(hashes) if platforms == set(before) else platforms
        if gone := sorted(wanted - set(hashes)):
            raise Problem(f"{new} does not exist for {', '.join(gone)}, which the lock holds")
        found = {h for one in hashes.values() for h in one if h.startswith("zh:")}
        found |= {h for name in wanted for h in hashes[name] if h.startswith("h1:")}
        if not all(HASH.fullmatch(one) for one in found):
            raise Problem("the registry gives something else than checksums")
        return sorted(found)


# --- find -------------------------------------------------------------------


def find(root, days, now):
    found = {"updates": [], "waiting": [], "problems": [], "current": [], "unfollowed": []}
    used = units(root)
    for provider in sorted({provider for one in used.values() for provider in one}):
        try:
            for part, entries in look(root, provider, used, days, now).items():
                found[part] += entries
        except (Problem, OSError, KeyError, TypeError, ValueError) as error:
            found["problems"].append(f"{provider}: {type(error).__name__}: {error}")
    followed = {module for unit in used for module in modules(root / unit)}
    for module in sorted({path.parent for path in tracked(root, "*.tf")} - followed):
        if any(True for _ in requirements(module)):
            found["unfollowed"].append(str(module.relative_to(root)))
    return found


def look(root, provider, used, days, now):
    registry = Registry(provider)
    here = {unit: versions[provider] for unit, versions in used.items() if provider in versions}
    if strange := sorted(one for one in here.values() if not version(one)):
        raise Problem(f"cannot follow the version {strange[0]}")
    available, slug = registry.versions(), "-".join(provider.lower().split("/")[1:])
    found = {"updates": [], "waiting": [], "current": [{"provider": provider, "unit": unit, "version": one} for unit, one in here.items()]}

    def add(id, current, breaks):
        to, waiting = updates.newest(current, available, registry.published, days, now, breaks)
        for one in waiting:
            found["waiting"].append({"id": id, "provider": provider, "version": one, "published": registry.published(one)})
        # A breaking update only takes the units for which it is one.
        behind = {unit: one for unit, one in here.items() if to and version(one) < version(to) and breaking(one, to) == breaks}
        if behind:
            release = registry.release(to)
            found["updates"].append(
                {
                    "id": id,
                    "provider": provider,
                    "to": to,
                    "breaking": breaks,
                    "units": behind,
                    "published": release["published"],
                    "url": release["url"],
                    "notes": release["notes"][:4000],
                }
            )

    # The versions of a line may not break: 2.x, or 0.4.x.
    lines = {}
    for one in sorted(here.values(), key=version):
        major, minor, _ = version(one)
        lines.setdefault(f"{major}" if major else f"0.{minor}", one)
    for line, current in lines.items():
        add(f"{KIND}/{slug}-{line}", current, False)
    add(f"{KIND}/{slug}-next", min(here.values(), key=version), True)
    return found


# --- The files of an update -------------------------------------------------


def propose(root, update):
    """The new content of each file that the update changes, by path."""
    provider, to, registry = update["provider"], update["to"], Registry(update["provider"])
    texts, changed = {}, {}

    def text(path):
        return texts.setdefault(path, path.read_text())

    for unit in update["units"]:
        for module in modules(root / unit):
            # From the end: the positions before stay true.
            for one in sorted(requirements(module), key=lambda one: -one["at"]):
                key = (module, one["name"])
                if one["provider"] != provider or key in changed or accepts(one["constraint"], to):
                    continue
                new, path = widen(one["constraint"], to), one["path"]
                changed[key] = (one["constraint"], new)
                texts[path] = text(path)[: one["at"]] + new + text(path)[one["at"] + len(one["constraint"]) :]
                if (module / "README.md").exists():
                    texts[module / "README.md"] = table(text(module / "README.md"), one["name"], one["constraint"], new)
    for unit in update["units"]:
        path = root / unit / LOCK
        old = locked(text(path))[provider]
        hashes = registry.hashes(old["version"], set(HASH.findall(old["inside"])), to)
        inside = old["inside"].replace(f'"{old["version"]}"', f'"{to}"', 1)
        for before, after in [changed[key] for key in changed if key[0] in modules(root / unit)]:
            inside = re.sub(
                r'(constraints\s*=\s*)"([^"]*)"',
                lambda found, before=before, after=after: f'{found[1]}"{merged(found[2], before, after)}"',
                inside,
            )
        listed = "".join(f'    "{one}",\n' for one in hashes)
        inside = re.sub(r"(hashes\s*=\s*\[\n).*?(\n?  \])", lambda found, new=listed: f"{found[1]}{new}  ]", inside, flags=re.DOTALL)
        texts[path] = text(path)[: old["at"]] + inside + text(path)[old["at"] + len(old["inside"]) :]
    return {str(path.relative_to(root)): new for path, new in sorted(texts.items()) if new != path.read_text()}


def merged(constraints, before, after):
    """The constraints of all the modules, as the lock lists them, when the one of a module changes."""
    old, new = ([part.strip().removeprefix("=").strip() for part in one.split(",")] for one in (before, after))
    parts = [new[0] if part == old[0] else part for part in constraints.split(", ") if part not in old[1:]]
    return ", ".join(dict.fromkeys(parts))


def table(text, name, old, new):
    """The README of a module, with the new constraint in the tables of terraform-docs."""
    row = re.compile(rf'^(\| <a name="(?:requirement|provider)_{re.escape(name)}"></a>.*\| ){re.escape(old)} \|$', re.MULTILINE)
    return row.sub(lambda found: f"{found[1]}{new} |", text)


def check(path, old, new):
    """Why a new content is refused: only the versions and the checksums of a file may change."""
    found = FILES.fullmatch(path)
    if not found or old is None:
        return "not a file that an update changes"

    def rest(text):
        if found["name"] == "README.md":
            return re.sub(r'^(\| <a name="(?:requirement|provider)_.*\| )[^|]* \|$', r"\1", text, flags=re.MULTILINE)
        if found["name"] == LOCK:
            text = re.sub(rf'^    "{HASH.pattern}",\n', "", text, flags=re.MULTILINE)
            text = re.sub(r'^(  constraints = ")[ ~>=<!\d.,]+"$', r"\1", text, flags=re.MULTILINE)
        return re.sub(r'^(\s*version\s*=\s*")[ ~>=<!\d.,]+"$', r"\1", text, flags=re.MULTILINE)

    return "" if rest(old) == rest(new) else "something else than a version changes"


# --- test -------------------------------------------------------------------


def run(*command, cwd):
    done = subprocess.run(command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    print(f"$ {' '.join(command)}\n{done.stdout[-3000:]}", file=sys.stderr)
    return done.returncode == 0, done.stdout


def types(directories):
    """The resources and the data sources that modules use."""
    found = set()
    for path in (path for directory in directories for path in directory.glob("*.tf")):
        found |= set(re.findall(r'^\s*(resource|data|ephemeral)\s+"(\w+)"', path.read_text(), re.MULTILINE))
    return found


def compare(where, old, new):
    """What changed in a block, or in an attribute that holds others, and may matter to who uses it."""
    for name, before in {**old.get("attributes", {}), **old.get("block_types", {})}.items():
        place = f"{where}.{name}"
        after = {**new.get("attributes", {}), **new.get("block_types", {})}.get(name)
        if after is None:
            yield place, "gone"
            continue
        if (after.get("required") and not before.get("required")) or after.get("min_items", 0) > before.get("min_items", 0):
            yield place, "required"
        settable = [one.get("required") or one.get("optional") or "block" in one for one in (before, after)]
        if settable == [True, False]:
            yield place, "read-only"
        inside = [one.get("block") or one.get("nested_type") or {} for one in (before, after)]
        shapes = [(one.get("type"), one.get("nesting_mode"), more.get("nesting_mode")) for one, more in zip((before, after), inside, strict=True)]
        if shapes[0] != shapes[1]:
            yield place, "type"
        yield from flags(place, before, after)
        yield from compare(place, *inside)
    for name, after in {**new.get("attributes", {}), **new.get("block_types", {})}.items():
        if name not in {**old.get("attributes", {}), **old.get("block_types", {})}:
            if after.get("required") or after.get("min_items", 0) > 0:
                yield f"{where}.{name}", "required"


def flags(place, before, after):
    before, after = ({**one, **one.get("block", {})} for one in (before, after))
    if after.get("deprecated") and not before.get("deprecated"):
        yield place, "deprecated"
    # The schema of a provider has no field for it: only its descriptions tell.
    replaces = re.compile(r"\b(forc\w+|requir\w+|trigger\w*) (a |the )?(new|replac|re-?creat)|\brecreates?\b|\breplaces? the\b", re.IGNORECASE)
    if replaces.search(after.get("description", "")) and not replaces.search(before.get("description", "")):
        yield place, "replaces"


def differences(used, old, new):
    """The changes between two schemas of a provider, for its own block and what the modules use."""
    parts = {"resource": "resource_schemas", "data": "data_source_schemas", "ephemeral": "ephemeral_resource_schemas"}
    pairs = [("provider", old.get("provider", {}), new.get("provider", {}))]
    for kind, name in sorted(used):
        before, after = (one.get(parts[kind], {}).get(name) for one in (old, new))
        # Another provider has it, when none of the two does.
        if before and not after:
            yield f"{kind}.{name}", "gone"
        elif before:
            pairs.append((f"{kind}.{name}", before, after))
    for where, before, after in pairs:
        if before.get("version", 0) != after.get("version", 0):
            yield where, "state"
        yield from flags(where, before, after)
        yield from compare(where, before.get("block", {}), after.get("block", {}))


def schema(module, provider):
    done = subprocess.run(["tofu", "providers", "schema", "-json"], cwd=module, stdout=subprocess.PIPE, text=True)
    return json.loads(done.stdout)["provider_schemas"][provider] if done.returncode == 0 else None


def signed(proposal, update):
    """Downloads the provider for every platform, checks who signed it, and compares the
    checksums with the ones of the proposal."""
    for path, text in proposal.items():
        if not path.endswith(LOCK):
            continue
        wanted = set(HASH.findall(locked(text)[update["provider"]]["inside"]))
        packages = Registry(update["provider"]).package(update["to"])["packages"]
        platforms = [name for name, one in sorted(packages.items()) if any(h.startswith("h1:") and h in wanted for h in one["hashes"])]
        with tempfile.TemporaryDirectory() as directory:
            source = f'{{ source = "{update["provider"]}", version = "{update["to"]}" }}'
            (Path(directory) / "main.tf").write_text(f"terraform {{\n  required_providers {{\n    tested = {source}\n  }}\n}}\n")
            ok, output = run("tofu", "providers", "lock", "-no-color", *(f"-platform={one}" for one in platforms), cwd=directory)
            # "signed" is also what it says of a developer: without a key, "unauthenticated".
            if not ok or len(re.findall(r"^- Retrieved .*\((?:signed|signed by [^)]*), key ID \w+", output, re.MULTILINE)) != len(platforms):
                return False, output
            tofu = set(HASH.findall((Path(directory) / LOCK).read_text()))
            # tofu adds the checksums that it computes to the ones that the registry tells: one that
            # is false makes one too many. A lock of some platforms holds fewer h1 than that.
            if not wanted <= tofu or len(tofu) != 2 * len(packages) or any(one.startswith("zh:") for one in tofu - wanted):
                return False, "The checksums of the registry are not the ones of the downloaded files."
    return True, output


def test(root, update):
    """Applies the update in root, and tests it."""
    report = {"id": update["id"], "to": update["to"], "files": {}, "checks": {}, "changes": []}

    def checked(name, ok, output=""):
        report["checks"][name] = {"ok": report["checks"].get(name, {"ok": True})["ok"] and ok, "output": "" if ok else output[-6000:]}
        return ok

    try:
        report["files"] = propose(root, update)
    except Problem as error:
        checked(SIGNED, False, str(error))
    if report["checks"] or not checked(SIGNED, *signed(report["files"], update)):
        return report
    changes = set()
    with tempfile.TemporaryDirectory() as directory:
        before = Path(directory).resolve() / "infra"
        shutil.copytree(root / "infra", before, ignore=shutil.ignore_patterns(".terraform", ".terragrunt-cache"))
        for path, text in report["files"].items():
            (root / path).write_text(text)
        # terraform-docs is checked against the index.
        subprocess.run(["git", "add", "--", *report["files"]], cwd=root, check=True)
        for unit in update["units"]:
            schemas = []
            for infra in (before, root / "infra"):
                place = infra.parent / unit
                found = modules(place)
                if found[0] != place:
                    # The tests of the module then use it too, and not the newest version.
                    shutil.copy(place / LOCK, found[0] / LOCK)
                ok, output = run("tofu", "init", "-no-color", "-backend=false", "-input=false", "-lockfile=readonly", cwd=found[0])
                schemas.append(schema(found[0], update["provider"]) if ok else None)
            if checked(CHECKS[1], ok, output):
                checked(CHECKS[2], *run("tofu", "validate", "-no-color", cwd=found[0]))
            if checked(CHECKS[3], all(schemas), "A provider did not print its schema."):
                changes |= set(differences(types(modules(before.parent / unit)), *schemas))
    report["changes"] = sorted(changes)
    for name, target in zip(CHECKS[4:], ("test", "fmt-check", "docs-check"), strict=True):
        checked(name, *run("make", "-C", "infra", target, cwd=root))
    return report


# --- publish ----------------------------------------------------------------


def read_report(path, update):
    """The report of a test, which ran a program made by others: nothing of it is trusted."""
    try:
        if path.is_symlink() or path.stat().st_size > 5_000_000:
            return None
        found = json.loads(path.read_text())
        checks = {name: (one["ok"] is True, str(one["output"])) for name, one in found["checks"].items() if name in CHECKS}
        changes = [(str(where), kind) for where, kind in found["changes"][:200] if kind in CHANGES and re.fullmatch(r"[\w.-]{1,200}", where, re.ASCII)]
        if (found["id"], found["to"]) != (update["id"], update["to"]) or not isinstance(found["files"], dict):
            return None
        return {"files": found["files"], "checks": checks, "changes": changes}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def describe(update, report, run_url):
    """The markdown that the issue and the pull request share."""
    provider = update["provider"].removeprefix("registry.opentofu.org/")
    checks = report["checks"] if report else {}
    lines = [
        f"Version **{update['to']}** of the provider `{provider}`, [published]({update['url']}) on {update['published'][:10]}.",
        "",
        "| Unit | From | To |",
        "| --- | --- | --- |",
        *(f"| `{unit}` | {old} | {update['to']} |" for unit, old in update["units"].items()),
        "",
    ]
    if update["breaking"]:
        lines += ["> [!WARNING]", "> **This version may break**: it is a new major version. Read its notes and its upgrade guide.", ""]
    lines += [f"## Tests ([run]({run_url}))", ""]
    if not report:
        lines.append("The test gave no report: see the run.")
    for name in CHECKS if report else ():
        ok, _ = checks.get(name, (None, ""))
        lines.append(f"- {'not run' if ok is None else 'passed' if ok else '**failed**'}: {name}")
    for name, (ok, output) in checks.items():
        if not ok:
            lines += ["", f"<details><summary>Output of the failure: {name.split(' (')[0]}</summary>", "", updates.quote(output, 4000), "", "</details>"]
    if CHECKS[3] in checks and checks[CHECKS[3]][0]:
        lines += ["", "## Schema", "", "For the provider itself, and the resources and data sources that the modules use:", ""]
        lines += [f"- {'**look at it**: ' if CHANGES[kind][0] else ''}`{where}` {CHANGES[kind][1]}" for where, kind in report["changes"]]
        if not report["changes"]:
            lines.append("- nothing was removed, made required or deprecated.")
        lines += ["", "A schema does not tell which changes replace a resource, but in some descriptions: only a plan does."]
    lines += ["", "## Before the merge", "", "These tests use no real resource and no credential."]
    if any(unit.startswith("infra/ovh/") for unit in update["units"]):
        lines.append(
            "The real plan comes after the merge: `terragrunt-plan` opens the pull request of the deployment, "
            "and nothing is applied before its merge and its approval."
        )
    for unit in update["units"]:
        if not unit.startswith("infra/ovh/"):
            lines.append(f"No pipeline plans `{unit}`: plan it by hand after the merge.")
    return "\n".join(lines) + "\n"


def publish(root, found, reports, publisher, run_url):
    """Publishes the updates, and gives what was done for each one, and whether all was accepted."""
    results, accepted = [], True
    for update in found["updates"]:
        id, to = update["id"], update["to"]
        name = update["provider"].removeprefix("registry.opentofu.org/")
        pending = publisher.pending(id)
        if any((one["id"], one["version"]) == (id, pending) for one in found["waiting"]):
            results.append((id, to, f"left at {pending}, proposed with a shorter wait"))
            continue
        report = read_report(reports / f"{id.split('/')[1]}.json", update)
        checks = report["checks"] if report else {}
        # Without the signature, or a report, there is nothing to commit.
        problem = "" if checks.get(SIGNED, (False,))[0] else "not verified"
        subject = f"chore: bump {name} to {to}" + (" (major)" if update["breaking"] else "")
        notes = f"\n## Release notes\n\nWritten by the authors of the provider, and cut: [the whole text]({update['url']}).\n\n"
        try:
            files = {} if problem else propose(root, update)
            if not problem and files != report["files"]:
                raise updates.Refused("the tested files are not the ones that the registry gives now")
            outcome = publisher.publish(
                updates.Update(
                    id=id,
                    to=to,
                    title=subject,
                    summary=describe(update, report, run_url),
                    details=notes + updates.quote(update["notes"]) + "\n",
                    commits=[updates.Commit(subject, files)],
                    passed=all(checks.get(one, (False,))[0] for one in CHECKS),
                    problem=problem,
                ),
                check,
            )
        except (updates.Refused, Problem, OSError, RuntimeError) as error:
            print(f"::error::{id}: {str(error)[:300]!r}")
            outcome, accepted = "not published: see the log", False
        results.append((id, to, outcome))
    # What could not be read may still need its update.
    if not found["problems"]:
        keep = {one["id"] for one in [*found["updates"], *found["waiting"]]}
        for id in publisher.close(KIND, keep, "Nothing to update anymore: `main` is up to date, or the version was withdrawn."):
            results.append((id, "", "closed"))
    return results, accepted


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("find").add_argument("days", type=int)
    actions.add_parser("test").add_argument("update", type=json.loads)
    last = actions.add_parser("publish")
    last.add_argument("found", type=json.loads)
    last.add_argument("directory", type=Path)
    last.add_argument("--dry-run", action="store_true")
    last.add_argument("--author", default="@me")
    arguments = parser.parse_args()
    if arguments.action == "find":
        found = find(ROOT, arguments.days, datetime.now(UTC))
        print(json.dumps(found))
        sys.exit(bool(found["problems"]))
    if arguments.action == "test":
        print(json.dumps(test(ROOT, arguments.update)))
        return
    publisher = updates.Publisher(ROOT, os.environ.get("ASSIGNEE", ""), arguments.dry_run, arguments.author)
    results, accepted = publish(ROOT, arguments.found, arguments.directory, publisher, os.environ.get("RUN_URL", ""))
    print("\n".join(f"- `{id}` {to}: {outcome}" for id, to, outcome in results) or "Nothing to propose.")
    sys.exit(not accepted)


if __name__ == "__main__":
    main()
