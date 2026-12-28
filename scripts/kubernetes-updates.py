#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Looks for the updates of what kubernetes/ runs, tests them and proposes them.

.github/kubernetes-updates.yaml holds what the files of the components do not say. The workflow
kubernetes-updates runs these steps, each one in its own job:

  find <plan> [name...]     writes the updates in <plan>/plan.json: for each one, the new tags
                            with their digest, and what must be tested. Tells what it did not
                            understand, and exits with 1 after that when there is something.
                            With names, only looks at these ones, all in the same run.
  rehearse <plan> <name=version...>
                            first changes the files to older versions, that find then updates:
                            the way to try the pipeline when nothing is new. It is only good for
                            publish with --dry-run.
  prepare <plan> [name]     commits the files of the rehearsal, if any, then the ones of the
                            update, with the tables of docs/ about them. Only in a clone that is
                            thrown away: HEAD~1 is then what runs, and HEAD the update.
  compare <plan> <name> <results>
                            compares these two commits, their objects and their images: they are
                            downloaded and read, never run
  tested <test> <status> <output> <results>
                            keeps the result of a test that this script does not run
  publish <plan> <results> [--dry-run]
                            opens the issues and the pull requests. The files are made again
                            from main: of what the other jobs give, only tags and digests are
                            taken, and the registries are asked whether they belong together.

It needs helm and kubectl for find and compare, and trivy for compare, never a cluster.
  UPDATE_DAYS for find: how many days a version must be public, instead of the setting
  GH_TOKEN    read by find to know what is already proposed, and by publish
  GITHUB_REPOSITORY_OWNER   for find: who opens the issues of the updates
  ASSIGNEE    for publish: who they are assigned to, the owner of the token by default
  RUN_URL     for publish: the address of the run
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

import deployed_objects
import kubernetes_compare
import kubernetes_pins
import updates
import yaml
from registry import GitHub, Registry, Tag, Unreachable, newer

ROOT = Path(__file__).resolve().parent.parent
KIND = "kubernetes"
MOVED = f"{KIND}/moved-tags"
# The settings of the cluster that matters.
# What production does not run is read in development.
ENVIRONMENTS = ("production", "development")
GITHUB = re.compile(r"(?:https|git)://github\.com/([\w.-]+/[\w.-]+?)(?:\.git)?(?:/.*)?")
DOCS = "docs/reference/components/"
PLAN, REHEARSAL = "plan.json", "rehearsal.patch"
RAW = "https://raw.githubusercontent.com"


# --- What belongs together --------------------------------------------------


class Unit:
    """What moves together: a chart with its images, or an image wherever it is."""

    def __init__(self, name, pins):
        self.name = name
        self.pins = pins
        self.leads = [pin for pin in pins if pin.kind != "value"]
        self.lead = min(self.leads, key=lambda pin: Tag.parse(pin.tag).order)

    @property
    def components(self):
        return sorted({pin.component for pin in self.pins})

    @property
    def current(self):
        return Tag.parse(self.lead.tag)


def units(pins):
    """The pins, by what moves together. Two names are never the same."""
    groups = {}
    for pin in pins:
        if pin.kind in ("chart", "value"):
            key = ("chart", pin.name)
        else:
            # An image and a repository of the same project, or the same image in several places.
            key = ("/".join(pin.repository.split("/")[-2:]),)
        groups.setdefault(key, []).append(pin)
    found, taken = [], set()
    for group in groups.values():
        lead = next(pin for pin in group if pin.kind != "value")
        name = lead.name
        if name in taken:
            name = f"{lead.component}-{name}".replace("/", "-")
        taken.add(name)
        found.append(Unit(name, group))
    return sorted(found, key=lambda unit: unit.name)


def of_the_application(root):
    """The images of the charts of application/: their own pipeline updates them everywhere."""
    found = set()
    for path in root.glob("application/*/charts/*/values.yaml"):
        for match in re.finditer(r"repository: (\S+)", path.read_text()):
            found.add(match[1])
    return found


# --- What is new ------------------------------------------------------------


class Finder:
    def __init__(self, root, settings, registry, github, downloads, now=None):
        self.root, self.settings = root, settings
        self.registry, self.github, self.downloads = registry, github, downloads
        self.now = now or datetime.now(UTC)
        self.objects = {}
        self.rendered = {}
        self.dates = {}

    def releases_of_flux(self):
        """The objects of the repository with the settings of their environment, by kind and name."""
        if not self.objects:
            for environment in ENVIRONMENTS:
                for _, content in deployed_objects.script("kubernetes-render").render(self.root, environment):
                    for item in deployed_objects.objects_of(content):
                        self.objects.setdefault((item["kind"], item["metadata"]["name"]), item)
        return self.objects

    def images(self, chart, digest, without=()):
        """The images that a chart uses with our values, the ones that it chooses when we do not.

        without: where our values pin an image.
        """
        key = (chart.name, digest, tuple(without))
        if key not in self.rendered:
            objects = self.releases_of_flux()
            release = next(
                item
                for (kind, _), item in objects.items()
                if kind == "HelmRelease" and item["spec"]["chartRef"]["name"] == chart.name
            )
            values = json.loads(json.dumps(release["spec"].get("values", {})))
            for keys in without:
                place = values
                for one in keys:
                    place = place[one]
                place.pop("tag", None)
                place.pop("digest", None)
            place = self.downloads.pull(chart.repository, digest)
            made = deployed_objects.Cluster(self.root).template(release, place, values)
            self.rendered[key] = kubernetes_compare.images(made)
        return self.rendered[key]

    def named(self, unit):
        """The images that the values of a chart pin, with the name that the chart gives them."""
        found = {}
        for pin in unit.pins:
            if pin.kind == "value" and pin.digest not in found:
                names = {name for name, _, digest in self.images(unit.lead, unit.lead.digest) if digest == pin.digest}
                if len(names) != 1:
                    raise deployed_objects.NotUnderstood(f"{pin.path}: the chart {unit.name} does not use {pin.tag}")
                found[pin.digest] = names.pop()
        return found

    def project(self, unit):
        """The project on GitHub that publishes the releases, or None."""
        lead = unit.lead
        if lead.kind == "git":
            return GITHUB.fullmatch(lead.repository)[1]
        known = self.settings["projects"].get(lead.repository)
        if known:
            return known
        manifest = self.registry.manifest(lead.repository, lead.digest)
        found = [(manifest.get("annotations") or {}).get("org.opencontainers.image.source")]
        if "manifests" in manifest:
            image = self.registry.image(lead.repository, lead.digest)
            found.append(((image.get("config") or {}).get("Labels") or {}).get("org.opencontainers.image.source"))
        else:
            chart = json.loads(self.registry.blob(lead.repository, manifest["config"]["digest"]))
            found += [*(chart.get("sources") or []), chart.get("home")]
        return next((match[1] for match in (GITHUB.fullmatch(url) for url in found if url) if match), None)

    def release(self, project, unit, tag):
        """The release of a tag: {published, url, notes}, or None."""
        if not project:
            return None
        names = [tag.prefix + tag.version, f"v{tag.version}", tag.version, f"{unit.name}-{tag.version}"]
        for name in dict.fromkeys([*names, f"{unit.name}-v{tag.version}", f"helm-chart-{tag.version}"]):
            try:
                return updates.github_release(project, name)
            except urllib.error.HTTPError as error:
                if error.code != 404:
                    raise Unreachable(f"the releases of {project}: {error}") from error
            except OSError as error:
                raise Unreachable(f"the releases of {project}: {error}") from error
        return None

    def made(self, pin, tag):
        """When an image or a chart was made, as it says itself."""
        if pin.kind == "git":
            return None
        manifest = self.registry.manifest(pin.repository, tag.text)
        date = (manifest.get("annotations") or {}).get("org.opencontainers.image.created")
        if not date:
            date = self.registry.image(pin.repository, tag.text).get("created")
        # A build that can be repeated has no real date.
        return re.sub(r"\.\d+", "", date) if date and date > "2000" else None

    def published(self, unit, project, tag):
        """The last of the dates that are known: the one of the release, and the one of the files."""
        if tag.text not in self.dates.setdefault(unit.name, {}):
            release = self.release(project, unit, tag)
            dates = [self.made(pin, tag) for pin in unit.leads]
            known = [datetime.fromisoformat(date) for date in [*dates, (release or {}).get("published")] if date]
            date = max(known).isoformat() if known else None
            self.dates[unit.name][tag.text] = (date, release)
        return self.dates[unit.name][tag.text][0]

    def newer(self, unit):
        """The newer tags that exist for everything in the unit."""
        found = None
        for pin in unit.leads:
            if pin.kind == "git":
                releases = self.github.releases(GITHUB.fullmatch(pin.repository)[1])
                tags = [one["tag"] for one in releases if not one["draft"] and not one["prerelease"]]
            else:
                tags = self.registry.tags(pin.repository)
            versions = {tag.version: tag for tag in newer(pin.tag, tags)}
            found = versions if found is None else {one: tag for one, tag in found.items() if one in versions}
        return found

    def choose(self, unit, project, breaks):
        """The tag to propose, or None, and the versions that wait."""
        found = self.newer(unit)
        now = unit.current
        if unit.name in self.settings["one_minor_at_a_time"] and not breaks:
            found = {one: tag for one, tag in found.items() if tag.numbers[1] <= now.numbers[1] + 1}
        # A correction of a release has the numbers of this release: the last one is taken.
        last = {}
        for tag in sorted(found.values(), key=lambda tag: tag.order):
            last[".".join(map(str, tag.numbers))] = tag
        current = ".".join(map(str, now.numbers))
        date = lambda one: self.published(unit, project, last[one])  # noqa: E731
        days = self.settings["cooldown"]
        chosen, waiting = updates.newest(current, last, date, days, self.now, breaks)
        if chosen is None and current in last and not breaks:
            published = date(current)
            if published and (self.now - datetime.fromisoformat(published)).days >= days:
                return last[current], waiting
            waiting.append(last[current].version)
        return last.get(chosen), waiting

    def digest(self, pin, tag):
        if pin.kind == "git":
            return self.github.commit(GITHUB.fullmatch(pin.repository)[1], tag)
        return self.registry.digest(pin.repository, tag)

    def changes(self, unit, version):
        """For each digest to replace: what it is, and the new tag with its digest."""
        found = {}
        for pin in unit.leads:
            now = Tag.parse(pin.tag)
            tag = f"{now.prefix}{version}{now.suffix}"
            made = {"kind": pin.kind, "repository": pin.repository, "tag": pin.tag}
            found[pin.digest] = {**made, "to_tag": tag, "to_digest": self.digest(pin, tag)}
        names = self.named(unit)
        if names:
            new = found[unit.lead.digest]["to_digest"]
            keys = [pin.keys for pin in unit.pins if pin.kind == "value"]
            chosen = {}
            for name, tag, _ in self.images(unit.lead, new, keys):
                chosen.setdefault(name, set()).add(tag)
            for pin in unit.pins:
                if pin.kind != "value":
                    continue
                name = names[pin.digest]
                tags = chosen.get(name, set())
                if not tags and pin.tag == unit.lead.tag:
                    # The chart only names it when we do. It is released with the chart.
                    tags = {found[unit.lead.digest]["to_tag"]}
                if len(tags) != 1:
                    raise deployed_objects.NotUnderstood(
                        f"{unit.name} {version} does not use the image {name}, that {pin.path} pins"
                    )
                (tag,) = tags
                made = {"kind": "image", "repository": name, "tag": pin.tag, "to_tag": tag}
                found[pin.digest] = {**made, "to_digest": self.registry.digest(name, tag)}
        return {digest: change for digest, change in found.items() if change["to_digest"] != digest}

    def built_with(self, unit, version, project, module):
        """The version of a module that a release was built with, or None when it is not a release."""
        address = f"{RAW}/{project}/v{version}/go.mod"
        text = self.registry.request(address, {})[1].decode()
        built = re.search(rf"^\s*(?:require )?{re.escape(module)} (\S+)", text, re.MULTILINE)
        tag = Tag.parse(built[1]) if built else None
        return None if tag is None or tag.suffix else tag

    def led(self, unit, all_units):
        """The tag that a follower must have today, for the version of the one that it follows."""
        wanted = self.settings["follows"][unit.name]
        leader = next((one for one in all_units if one.name == wanted["name"]), None)
        if leader is None:
            raise deployed_objects.NotUnderstood(f"it follows {wanted['name']}, which does not exist")
        tag = self.built_with(leader, leader.current.version, self.project(leader), wanted["module"])
        if tag is None or tag.order == unit.current.order:
            return None
        self.published(unit, self.project(unit), tag)
        return tag

    def follower(self, unit, version, project, all_units):
        """What another unit must become for this version, from the module that it was built with."""
        found, warnings = {}, []
        for name, wanted in self.settings["follows"].items():
            follower = next((one for one in all_units if one.name == name), None)
            if wanted["name"] != unit.name or follower is None:
                continue
            tag = self.built_with(unit, version, project, wanted["module"])
            if tag is None:
                warnings.append(f"`{name}` was not found in what {unit.name} {version} was built with: check it.")
            elif tag.order != follower.current.order:
                found |= self.changes(follower, tag.version)
                verb = "moves to" if tag.order > follower.current.order else "goes back to"
                warnings.append(f"`{name}` {verb} {tag.text}, the version that {unit.name} {version} was built with.")
        return found, warnings

    def moved(self, unit):
        """The tags that do not give anymore what is pinned."""
        names = self.named(unit)
        found = []
        for digest, pin in {pin.digest: pin for pin in unit.pins}.items():
            repository = pin.repository or names[digest]
            if pin.kind == "git":
                now = self.digest(pin, pin.tag)
                if now != digest:
                    found.append({"name": repository, "tag": pin.tag, "digest": digest, "now": now})
                continue
            now = self.registry.moved(repository, pin.tag, digest)
            # Only another platform was built again: the server would run the same files.
            if now and self.registry.platform(repository, now) != self.registry.platform(repository, digest):
                found.append({"name": repository, "tag": pin.tag, "digest": digest, "now": now})
        return found


def tests_of(root, components):
    """The tests that start these components in a cluster, the fewest that touch them all."""
    known = deployed_objects.script("test-components").suites(root)
    clusters = {name: uses for name, uses in known.items() if "cluster.py" in uses}
    found, untested = set(), []
    for component in components:
        starting = {name: uses for name, uses in clusters.items() if f"component/{component}" in uses}
        if component in starting:
            found.add(component)
        elif starting:
            started = {name: sum(use.startswith("component/") for use in uses) for name, uses in starting.items()}
            found.add(min(starting, key=lambda name: (started[name], name)))
        else:
            untested.append(component)
    return sorted(found), untested


def update_of(finder, unit, tag, breaks, project, all_units):
    """An update as the other jobs read it."""
    old, new = unit.current, tag.version
    date, release = finder.dates[unit.name][tag.text]
    settings = finder.settings
    changes = finder.changes(unit, new)
    more, warnings = finder.follower(unit, new, project, all_units)
    changes |= more
    components = sorted({pin.component for one in all_units for pin in one.pins if pin.digest in changes})
    tests, untested = tests_of(finder.root, components)
    warnings += [settings["warnings"][unit.name]] if unit.name in settings["warnings"] else []
    warnings += [f"No test starts `{component}` in a cluster." for component in untested]
    return {
        "name": f"{unit.name}-major" if breaks else unit.name,
        "unit": unit.name,
        "from": old.version,
        "to": new,
        "breaks": breaks,
        "level": "minor" if breaks or old.numbers[:2] != tag.numbers[:2] else "patch",
        "date": date,
        "project": project,
        "url": (release or {}).get("url"),
        "notes": (release or {}).get("notes", ""),
        "components": components,
        "changes": changes,
        "warnings": warnings,
        "draft": settings["draft"].get(unit.name),
        "tests": tests,
    }


def find(root, settings, registry, github, downloads, known=None, now=None, only=()):
    """Everything that a run has to say. known: what is already proposed (updates.Publisher)."""
    finder = Finder(root, settings, registry, github, downloads, now)
    pins = kubernetes_pins.find(root)
    result = {"updates": [], "later": [], "refused": [], "moved": [], "notes": [], "table": []}
    # Whose state is not known: what is open about them stays open.
    result |= {"problems": list(pins.problems), "unknown": []}
    others = of_the_application(root)
    all_units = units(pins.pins)
    missing = set(only) - {unit.name for unit in all_units}
    result["problems"] += [f"nothing is named {name}" for name in sorted(missing)]
    for unit in all_units:
        if only and unit.name not in only:
            result["unknown"].append(unit.name)
            continue
        row = {"name": unit.name, "current": unit.current.version, "new": "", "waiting": [], "state": ""}
        result["table"].append(row)
        by_hand = next((why for start, why in settings["by_hand"].items() if unit.lead.repository.startswith(start)), None)
        try:
            if len({pin.tag for pin in unit.leads if pin.kind == "image"}) > 1:
                result["problems"].append(f"{unit.name} has several versions: {', '.join(unit.components)}")
            result["moved"] += finder.moved(unit)
            if by_hand:
                last = list(finder.newer(unit).values())[-1:]
                row |= {"new": last[0].version if last else "", "state": "by hand"}
                continue
            if unit.lead.repository in others:
                row["state"] = "with the images of the application"
                continue
            project = finder.project(unit)
            if unit.name in settings["follows"]:
                leader = settings["follows"][unit.name]["name"]
                row["state"] = f"with {leader}"
                tag = finder.led(unit, all_units)
                # An update of the one that it follows already takes it along.
                if tag and not any(set(unit.components) <= set(one["components"]) for one in result["updates"]):
                    row["new"] = tag.version
                    update = update_of(finder, unit, tag, updates.breaking(unit.current.version, tag.version), project, all_units)
                    update["name"] = unit.name
                    update["warnings"].append(f"It is the version that the {leader} of today was built with.")
                    result["updates"].append(update)
                continue
            for breaks in (False, True):
                tag, waiting = finder.choose(unit, project, breaks)
                row["waiting"] += waiting
                if tag is None:
                    continue
                row["new"] = ", ".join(filter(None, [row["new"], tag.version + (" (may break)" if breaks else "")]))
                result["updates"].append(update_of(finder, unit, tag, breaks, project, all_units))
        except (Unreachable, deployed_objects.NotUnderstood, OSError) as error:
            result["problems"].append(f"{unit.name}: {error}")
            result["unknown"].append(unit.name)
            row["state"] = "not known"
    for name in settings["follows"].keys() - {unit.name for unit in all_units}:
        result["problems"].append(f"{name}, of .github/kubernetes-updates.yaml, does not exist")
    limit(result, len(all_units) if only else settings["limit"], known)
    return result


def rehearse(root, settings, registry, github, downloads, wanted):
    """The files with older versions: {name: version}."""
    finder = Finder(root, settings, registry, github, downloads)
    changes = {}
    for unit in units(kubernetes_pins.find(root).pins):
        if unit.name in wanted:
            changes |= finder.changes(unit, wanted.pop(unit.name))
    if wanted:
        sys.exit(f"nothing is named {', '.join(wanted)}")
    return new_files(root, {"changes": changes})


def limit(result, most, known):
    """Keeps what already waits for the owner, and some new ones. The safe and old ones first."""
    kept = []
    for update in sorted(result["updates"], key=lambda one: (one["breaks"], one["date"])):
        id = f"{KIND}/{update['name']}"
        if known and known.refused(id, update["to"]):
            result["refused"].append({"name": update["name"], "to": update["to"]})
        elif known and known.pending(id):
            kept.append(update)
        elif most > 0:
            most -= 1
            kept.append(update)
        else:
            result["later"].append(f"{update['name']} {update['to']}")
    result["updates"] = kept


def report(result):
    """What a run found, in markdown."""
    lines = ["## Updates of the cluster", "", "| | Runs | Newer | Too recent | |", "| --- | --- | --- | --- | --- |"]
    for row in result["table"]:
        cells = (row["name"], row["current"], row["new"], ", ".join(row["waiting"]), row["state"])
        lines.append("| " + " | ".join(re.sub(r"[^\w.,() -]", "", cell) for cell in cells) + " |")
    for title, items in (
        ("Tested by this run", [f"{one['name']} {one['from']} -> {one['to']}" for one in result["updates"]]),
        ("Left for the next run", result["later"]),
        ("Refused by the owner", [f"{one['name']} {one['to']}" for one in result["refused"]]),
        ("Tags that moved", [f"{one['name']}:{one['tag']} {one['digest']} -> {one['now']}" for one in result["moved"]]),
        ("Not understood, or not reached", result["problems"]),
    ):
        if items:
            lines += ["", f"**{title}**", "", updates.quote("\n".join(items), 8000)]
    return "\n".join(lines) + "\n"


# --- The files --------------------------------------------------------------


def named(plan, name):
    return next(update for update in plan["updates"] if update["name"] == name)


def tables(root):
    """The pages of the components, with what the sources say written in them."""
    program = [sys.executable, str(root / "scripts" / "docs-reference.py")]
    subprocess.run(program, check=True, stdout=subprocess.DEVNULL)
    return {f"{DOCS}{path.name}": path.read_text() for path in sorted((root / DOCS).glob("*.md"))}


def new_files(root, update):
    """The new content of each file, from the ones of root and the tags of the update."""
    changes = {digest: (one["tag"], one["to_tag"], one["to_digest"]) for digest, one in update["changes"].items()}
    files = kubernetes_pins.replace(root, changes)
    with tempfile.TemporaryDirectory() as directory:
        tree = Path(directory).resolve() / "tree"
        git = ("git", "-C", str(root), "worktree")
        subprocess.run([*git, "add", "--quiet", "--detach", str(tree), "HEAD"], check=True)
        try:
            before = tables(tree)
            for path, text in files.items():
                (tree / path).write_text(text)
            for path, text in tables(tree).items():
                # A page that was late already would change for another reason too.
                if text != before[path] and before[path] == (root / path).read_text():
                    files[path] = text
        finally:
            subprocess.run([*git, "remove", "--force", str(tree)], check=True)
    return files


def only_versions(path, old, new):
    """Refuses a file where something else than a version, a digest or a commit changes."""
    if old is None:
        return "a new file"
    if not re.fullmatch(r"kubernetes/(components|environments)/[\w./-]+\.yaml", path):
        if not re.fullmatch(rf"{DOCS}[\w-]+\.md", path):
            return "not a file that an update changes"

    def without(text):
        text = re.sub(r"sha256:[0-9a-f]{64}|\b[0-9a-f]{40}\b", "<digest>", text)
        return re.sub(r"\bv?\d+(\.\d+)+(-security-\d+)?", "<version>", text)

    return "" if without(old) == without(new) else "more than the versions changes"


# --- The registries are asked again -----------------------------------------


def verify(root, update, registry, github):
    """Refuses an update whose tags and digests do not belong together, or are not newer."""
    if not re.fullmatch(r"[a-z0-9]+([.-][a-z0-9]+)*", update["name"]):
        raise updates.Refused("not the name of an update")
    pins = {}
    for pin in kubernetes_pins.find(root).pins:
        pins.setdefault(pin.digest, []).append(pin)
    follows = settings_of(root)["follows"]
    for digest, change in update["changes"].items():
        if digest not in pins:
            raise updates.Refused(f"nothing has the digest {digest[:20]} anymore")
        for pin in pins[digest]:
            if pin.repository and pin.repository != change["repository"]:
                raise updates.Refused(f"{pin.path} uses {pin.repository}")
            back = pin.name in follows
            if not back and not newer(pin.tag, [change["to_tag"]]):
                raise updates.Refused(f"{change['to_tag']} does not follow {pin.tag}")
        repository, tag = change["repository"], change["to_tag"]
        if not Tag.parse(tag) or not re.fullmatch(r"[\w.-]+", tag, re.ASCII):
            raise updates.Refused("not a tag")
        if change["kind"] == "git":
            now = github.commit(GITHUB.fullmatch(repository)[1], tag)
        else:
            now = registry.digest(repository, tag)
        if now != change["to_digest"]:
            raise updates.Refused(f"{repository}:{tag} is not {change['to_digest'][:20]}")


# --- What is published ------------------------------------------------------


def results(directory, update):
    """What each test says, in the order of the report. A test without a result failed."""
    found = []
    names = ["files", "objects", "attention", "vulnerabilities", *(f"cluster-{test}" for test in update["tests"])]
    for name in names:
        # One directory for each job: none can answer for another one.
        job = name if name.startswith("cluster-") else "files"
        path = Path(directory) / f"results-{update['name']}-{job}" / f"{name}.json"
        try:
            read = json.loads(path.read_text()) if path.stat().st_size < 1_000_000 else {}
        except (OSError, ValueError):
            read = {}
        text = read.get("text") if isinstance(read, dict) else None
        passed = isinstance(text, str) and read.get("passed") is True
        found.append({"name": name, "passed": passed, "text": text if isinstance(text, str) else "It gave no result."})
    return found


TITLES = {
    "files": "The checks of the files",
    "objects": "What changes in the objects of the cluster",
    "attention": "What to look at first",
    "vulnerabilities": "Known vulnerabilities, high and critical",
}


def proposal(root, update, tested, run):
    """The update as scripts/updates.py publishes it."""
    named = {one["name"]: one for one in tested}
    failed = [one["name"] for one in tested if not one["passed"]]
    title = f"{'feat' if update['level'] == 'minor' else 'fix'}({KIND}): update {update['unit']} to {update['to']}"
    lines = [f"`{update['unit']}` can move from **{update['from']}** to **{update['to']}**", ""]
    lines[0] += f", published on {update['date'][:10]}." if update["date"] else "."
    if update["breaks"]:
        lines += ["> [!WARNING]", "> **This version may break**: read its notes before anything else.", ""]
    if update["draft"]:
        lines += ["> [!CAUTION]", f"> **This pull request stays a draft.** {update['draft'].strip()}", ""]
    if failed:
        what = ", ".join(f"`{name}`" for name in failed)
        lines += ["> [!CAUTION]", f"> **A test failed**: {what}. See below, and [the run]({run}).", ""]
    lines += [f"- {updates.quote(warning, 500).splitlines()[1]}" for warning in update["warnings"]]
    lines += ["", "| What is downloaded | From | To | Digest |", "| --- | --- | --- | --- |"]
    for change in update["changes"].values():
        cells = (change["repository"].removeprefix("https://"), change["tag"], change["to_tag"], change["to_digest"])
        lines.append("| " + " | ".join(f"`{cell}`" for cell in cells) + " |")
    lines += ["", "| Test | |", "| --- | --- |"]
    for one in tested:
        label = TITLES.get(one["name"]) or f"Upgrade of a new cluster, then `tests/{one['name'].removeprefix('cluster-')}`"
        if one["name"] not in ("objects", "attention", "vulnerabilities") or not one["passed"]:
            lines.append(f"| {label} | {'passed' if one['passed'] else '**failed**'} |")
    for name, most in (("attention", 6000), ("vulnerabilities", 5000)):
        lines += ["", f"### {TITLES[name]}", "", updates.quote(named[name]["text"], most)]
    for name in failed:
        if name.startswith("cluster-") or name == "files":
            lines += ["", f"### Why `{name}` failed", "", updates.quote(named[name]["text"][-5000:], 5000)]
    lines += ["", "### Notes of the release", ""]
    lines += [f"<{update['url']}>", ""] if re.fullmatch(r"https://github\.com/[\w./+-]+", update["url"] or "") else []
    lines += [updates.quote(update["notes"], 3000) if update["notes"] else "None was found.", ""]
    lines += [
        "### What is not tested",
        "",
        "- The upgrade ran in a small cluster with the settings of development, a few data and no traffic.",
        "- The tests say that it works, not that the new version is honest: they ran its code.",
        "",
        "A merge releases `kubernetes/` and opens a deployment, that the owner merges and approves. "
        f"Close the issue as not planned to refuse {update['to']}: only another version is proposed then. "
        f"Made by [this run]({run}).",
        "",
    ]
    details = f"\n### {TITLES['objects']}\n\n{updates.quote(named['objects']['text'], 20000)}\n"
    return updates.Update(
        id=f"{KIND}/{update['name']}",
        to=update["to"],
        title=title,
        summary="\n".join(lines),
        details=details,
        commits=[updates.Commit(title, new_files(root, update))],
        passed=not failed and not update["draft"],
    )


def moved_tags(moved, run):
    """The issue about the tags that give something else than what is pinned."""
    listed = "\n".join(f"{one['name']}:{one['tag']}\n  pinned {one['digest']}\n  now    {one['now']}" for one in moved)
    summary = (
        "These tags do not give anymore what `kubernetes/` pins. The cluster still runs what is pinned. An image "
        "that is built again to correct its base is common; a chart or a commit that changes under the same version "
        "is not, and needs an explanation of its project.\n\n"
        f"{updates.quote(listed, 20000)}\n\n"
        "To take one, change its digest by hand. To ignore these ones, close this issue as not planned. "
        f"Made by [this run]({run}).\n"
    )
    state = sha256(listed.encode()).hexdigest()[:16]
    title = "Tags of kubernetes/ give something else than what is pinned"
    return updates.Update(id=MOVED, to=state, title=title, summary=summary, problem="nothing is changed")


def publish(root, plan, directory, publisher, registry, github, run):
    """Proposes every update, and says what was done with each one."""
    done = {}
    for update in plan["updates"]:
        try:
            verify(root, update, registry, github)
            proposed = proposal(root, update, results(directory, update), run)
            done[update["name"]] = publisher.publish(proposed, only_versions)
        except (updates.Refused, Unreachable, ValueError, RuntimeError) as error:
            done[update["name"]] = f"not published: {error}"
    for one in plan["refused"]:
        # Closes the pull request, when only the issue was closed.
        refused = updates.Update(f"{KIND}/{one['name']}", one["to"], "refused", "", problem="the owner refused it")
        done[one["name"]] = publisher.publish(refused, only_versions)
    keep = {f"{KIND}/{update['name']}" for update in [*plan["updates"], *plan["refused"]]}
    keep |= {f"{KIND}/{name.split()[0]}" for name in plan["later"]}
    keep |= {f"{KIND}/{name}{end}" for name in plan["unknown"] for end in ("", "-major")}
    if plan["moved"]:
        done["moved-tags"] = publisher.publish(moved_tags(plan["moved"], run), only_versions)
    if plan["moved"] or plan["unknown"]:
        keep.add(MOVED)
    for id in publisher.close(KIND, keep, "Nothing is left to update: what `main` holds is up to date.\n"):
        done[id.split("/")[1]] = "closed"
    return done


# --- Commands ---------------------------------------------------------------


def settings_of(root):
    return yaml.safe_load((root / ".github" / "kubernetes-updates.yaml").read_text())


def write(files):
    for path, text in files.items():
        (ROOT / path).write_text(text)
        print(path)


def keep(directory, test, passed, text):
    Path(directory).mkdir(parents=True, exist_ok=True)
    (Path(directory) / f"{test}.json").write_text(json.dumps({"passed": passed, "text": text}))


def commit(message):
    """In a clone that is thrown away: these commits are never pushed, and need no key."""
    who = ("-c", "user.name=nobody", "-c", "user.email=nobody", "-c", "commit.gpgsign=false")
    subprocess.run(["git", *who, "commit", "--quiet", "--all", f"--message={message}"], cwd=ROOT, check=True)


def prepare(place, name):
    patch = place / REHEARSAL
    if patch.exists():
        subprocess.run(["git", "apply", str(patch.resolve())], cwd=ROOT, check=True)
        commit("chore: rehearse with older versions")
    if name:
        write(new_files(ROOT, named(json.loads((place / PLAN).read_text()), name)))
        commit(f"chore: update {name}")


def environment_of(root, components):
    """The first environment that runs all these components."""
    for environment in ENVIRONMENTS:
        place = root / "kubernetes" / "environments" / environment
        if all((place / f"{name}.yaml").exists() for name in components):
            return environment
    raise deployed_objects.NotUnderstood(f"no environment runs {', '.join(components)}")


def main():
    commands = {"find": 1, "rehearse": 2, "prepare": 1, "compare": 3, "tested": 4, "publish": 2}
    if len(sys.argv) < 2 or len(sys.argv) - 2 < commands.get(sys.argv[1], 99):
        sys.exit(__doc__)
    command, *arguments = sys.argv[1:]
    if command == "tested":
        test, status, output, directory = arguments
        text = Path(output).read_text(errors="replace")[-20000:] if Path(output).exists() else "It did not start."
        keep(directory, test, status == "success", text)
        return
    place = Path(arguments.pop(0))
    if command == "prepare":
        prepare(place, arguments[0] if arguments else None)
        return
    token = os.environ.get("GH_TOKEN", "")
    registry, github, settings = Registry(), GitHub(token), settings_of(ROOT)
    if command in ("find", "rehearse"):
        place.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as directory:
            downloads = deployed_objects.Downloads(directory, registry)
            if command == "rehearse":
                write(rehearse(ROOT, settings, registry, github, downloads, dict(one.split("=", 1) for one in arguments)))
                patch = subprocess.run(["git", "diff"], cwd=ROOT, stdout=subprocess.PIPE, check=True).stdout
                (place / REHEARSAL).write_bytes(patch)
                commit("chore: rehearse with older versions")
                return
            settings["cooldown"] = int(os.environ.get("UPDATE_DAYS") or settings["cooldown"])
            owner = os.environ.get("GITHUB_REPOSITORY_OWNER")
            known = updates.Publisher(ROOT, author=owner, dry_run=True) if token and owner else None
            result = find(ROOT, settings, registry, github, downloads, known, only=arguments)
        (place / PLAN).write_text(json.dumps(result, indent=1))
        print(report(result))
        sys.exit(bool(result["problems"]))
    plan = json.loads((place / PLAN).read_text())
    if command == "compare":
        name, directory = arguments
        components = named(plan, name)["components"]
        environment = environment_of(ROOT, components)
        for test, passed, text in kubernetes_compare.compare(ROOT, "HEAD~1", "HEAD", environment, components, registry):
            keep(directory, test, passed, text)
            print(f"## {test}\n{text}\n")
    if command == "publish":
        dry_run = "--dry-run" in arguments
        # The token of a dry run is the one of the workflow, which opened nothing.
        author = os.environ.get("GITHUB_REPOSITORY_OWNER", "@me") if dry_run else "@me"
        publisher = updates.Publisher(ROOT, os.environ.get("ASSIGNEE", ""), dry_run, author)
        done = publish(ROOT, plan, arguments[0], publisher, registry, github, os.environ.get("RUN_URL", "https://github.com"))
        said = "\n".join(f"- `{name}`: {re.sub(r'[^ -~]|[`<>@#]', ' ', what)}" for name, what in done.items())
        with Path(os.environ.get("GITHUB_STEP_SUMMARY", os.devnull)).open("a") as summary:
            summary.write(f"## Issues and pull requests\n\n{said or 'Nothing to do.'}\n")
        print(said)
        sys.exit(any(what.startswith("not published") for what in done.values()))


if __name__ == "__main__":
    main()
