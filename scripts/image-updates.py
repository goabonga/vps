#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Finds the updates of the images that application/ pins, and proposes them.

The images are read in the files that name them: the Dockerfiles, the compose files, the values
of the charts. A new service is found by itself. An image that is not pinned by a tag and a
digest, or a digest that nothing explains, is an error. An image that a chart deploys is also
changed where kubernetes/ pins it. The other images of kubernetes/ have their own pipeline:
PostgreSQL and Redis only follow here the version that the cluster runs.

What is proposed:

  version    a newer stable version with the same suffix, 7 days after its release. After 2 days,
             when it corrects serious vulnerabilities of what the cluster runs. An image that only
             builds or tests waits until its current version is 30 days old.
  rebuild    the same tag, made again. At once when it corrects serious vulnerabilities of what
             the cluster runs. Otherwise when it changes something and the pin is 30 days old.
             Never when only another platform than linux/amd64 changed.
  major      a version that may break, apart from the others.
  decision   a version that needs another change first: an issue, without a pull request.

Usage: scripts/image-updates.py pins
         Prints each pin: its file and its line, what it is for, the image.
       scripts/image-updates.py find <file.json> [--limit N] [--again]
         Writes what to propose, N pull requests at most, 3 by default. It reads the registries and
         GitHub, with trivy, cosign and gh, and runs nothing of the images. What is already open is
         left out, unless --again.
       scripts/image-updates.py apply <file.json> <id>
         Changes the files of the working tree, to test an update.
       scripts/image-updates.py publish <file.json> <results> [--dry-run] [--author <login>]
         Writes the issues and the pull requests, from the files of main and the results of the
         tests, <results>/result-<name>.json. See scripts/updates.py.
  GH_TOKEN                 for find, a token that reads the issues; for publish, one that writes
  RUN_URL                  for publish, the address of this run
  GITHUB_REPOSITORY_OWNER  for find without --again: who the issues of the pipeline come from
"""

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import registry
import updates

ROOT = Path(__file__).resolve().parent.parent
KIND = "images"

COOLDOWN, URGENT, AGE = 7, 2, 30
SERIOUS = ("CRITICAL", "HIGH")

NAME = r"[a-z0-9.-]+\.[a-z]+/[a-z0-9._/-]+"
TAG = r"\w[\w.-]{0,127}"
DIGEST = r"sha256:[0-9a-f]{64}"
PINNED = re.compile(rf"({NAME}):({TAG})@({DIGEST})", re.ASCII)
# What an image is for. The first three run in the cluster.
RUNTIME, CHART, CLUSTER, TOOL = "runtime", "chart", "cluster", "tool"
# They hold the digests of packages.
LOCKS = ("uv.lock", "package-lock.json")

PYTHON, NODE = "docker.io/library/python", "docker.io/library/node"
# The cluster decides of these versions: where it says which one it runs.
FOLLOWED = {
    "docker.io/library/redis": "kubernetes/components/redis/release.yaml",
    "docker.io/library/postgres": "kubernetes/components/postgresql/cluster.yaml",
}
# Where the releases are announced. The date of an image is often the one of its last build.
RELEASES = {
    "docker.io/ghostunnel/ghostunnel": ("ghostunnel/ghostunnel", "v"),
    "ghcr.io/astral-sh/uv": ("astral-sh/uv", ""),
    "ghcr.io/zaproxy/zaproxy": ("zaproxy/zaproxy", "v"),
}
# How their publishers say to check who made them.
SIGNED = {
    "gcr.io/distroless/": (
        "cosign",
        "verify",
        "--certificate-oidc-issuer=https://accounts.google.com",
        "--certificate-identity=keyless@distroless.iam.gserviceaccount.com",
        "{image}@{digest}",
    ),
    "ghcr.io/astral-sh/uv": ("gh", "attestation", "verify", "--owner=astral-sh", "oci://{image}@{digest}"),
}


class Unknown(Exception):
    """A file names an image in a way that this script does not understand."""


# --- Where the images are ---------------------------------------------------


@dataclass(frozen=True)
class Pin:
    path: str
    line: int  # of the digest, from 1
    use: str
    image: str  # docker.io/library/python
    tag: str
    digest: str
    tag_line: int = 0  # when it is not the one of the digest

    @property
    def to(self):
        return self.tag, self.digest


def pinned(path, line, use, text):
    found = PINNED.fullmatch(text)
    if not found:
        raise Unknown(f"{path}:{line}: {text} is not <image>:<tag>@sha256:<digest>")
    return Pin(path, line, use, *found.groups())


def dockerfile(path, text):
    """The last stage is published, with the images that it starts from and copies. The other
    stages only build."""
    names, bases, found = [], [], []
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        known = names[:-1]
        used = re.findall(r"--from=(\S+)", line) + re.findall(r"--mount=\S*?\bfrom=([^,\s]+)", line)
        if re.match(r"\s*FROM\s", line, re.IGNORECASE):
            start = re.fullmatch(r"\s*FROM\s+(?:--\S+\s+)*([^\s-]\S*)(?:\s+AS\s+(\S+))?\s*", line, re.IGNORECASE)
            if not start:
                raise Unknown(f"{path}:{number}: {line.strip()}")
            known, used = list(names), [start[1]]
            names.append((start[2] or "").lower())
            bases.append(start[1].lower())
        for one in used:
            if one.lower() not in known and one != "scratch" and not (one.isdigit() and int(one) < len(known)):
                found.append((len(names) - 1, pinned(path, number, TOOL, one)))
    if not names:
        raise Unknown(f"{path}: no stage")
    stage, published = len(names) - 1, set()
    while stage not in published:
        published.add(stage)
        if bases[stage] in names[:stage]:
            stage = names.index(bases[stage])
    return [replace(pin, use=RUNTIME) if stage in published else pin for stage, pin in found]


def compose(path, text):
    """The images of the services, vps-<service>:test, are built here."""
    lines = [(number, re.match(r"\s*image:\s*(\S+)", line)) for number, line in enumerate(text.splitlines(), 1)]
    return [
        pinned(path, number, TOOL, found[1])
        for number, found in lines
        if found and not re.fullmatch(r"vps-[a-z]+:test", found[1])
    ]


def values(path, text):
    """The values of a chart name an image with three keys: repository, tag and digest."""
    lines, found = text.splitlines(), []
    for number, line in enumerate(lines, 1):
        start = re.match(r"(\s*)repository:\s*(\S+)", line)
        if not start:
            continue
        keys = {}
        for after, other in enumerate(lines[number:], number + 1):
            if other.strip() and not other.startswith(start[1]):
                break
            if key := re.match(rf"{start[1]}(tag|digest):\s*(\S+)", other):
                keys.setdefault(key[1], (after, key[2].strip("\"'")))
        tag, digest = keys.get("tag", (0, "")), keys.get("digest", (0, ""))
        if start[2].startswith("ghcr.io/goabonga/") and not tag[1] and not digest[1]:
            continue  # the image of the service: its version is the one of the chart
        pin = pinned(path, digest[0] or number, CHART, f"{start[2]}:{tag[1]}@{digest[1]}")
        found.append(replace(pin, tag_line=tag[0]))
    return found


READERS = (
    (re.compile(r"(.*/)?(Dockerfile[^/]*|[^/]+\.Dockerfile)"), dockerfile),
    (re.compile(r"(.*/)?[^/]*compose[^/]*\.ya?ml"), compose),
    (re.compile(r".*/charts/[^/]+/values[^/]*\.ya?ml"), values),
)


def tracked(root, *folders):
    command = ["git", "ls-files", "-z", "--", *folders]
    listed = subprocess.run(command, cwd=root, stdout=subprocess.PIPE, text=True, check=True).stdout
    return [path for path in listed.split("\0") if path and (root / path).is_file()]


def pins(root):
    """Every pin of application/, and the ones of kubernetes/ for the images of the charts."""
    found = []
    for path in tracked(root, "application"):
        if path.endswith(LOCKS):
            continue
        try:
            text = (root / path).read_text()
        except UnicodeDecodeError:
            continue
        reader = next((read for name, read in READERS if name.fullmatch(path)), None)
        here = reader(path, text) if reader else []
        for number, line in enumerate(text.splitlines(), 1):
            if re.search(DIGEST, line) and number not in {pin.line for pin in here}:
                raise Unknown(f"{path}:{number}: a digest that is not the one of a known image")
            if not reader and path.endswith((".yaml", ".yml")) and re.search(rf"\bimage:\s*[\"']?{NAME}", line):
                raise Unknown(f"{path}:{number}: an image out of the values of the chart")
        found += here
    deployed = {pin.image for pin in found if pin.use == CHART}
    for path in tracked(root, "kubernetes"):
        if not path.endswith((".yaml", ".yml")):
            continue
        for number, line in enumerate((root / path).read_text().splitlines(), 1):
            for image in deployed:
                if re.search(rf"(?<![\w./-]){re.escape(image)}(?![\w./-])", line):
                    here = PINNED.search(line)
                    found.append(pinned(path, number, CLUSTER, here[0] if here else line.strip()))
    return found


def shape(tag):
    """What the updates of a tag keep."""
    found = registry.Tag.parse(tag)
    return (found.prefix, len(found.numbers), found.suffix) if found else tag


def order(tag):
    found = registry.Tag.parse(tag)
    return found.order if found else ()


def groups(found):
    """The pins that change together, by id: the same image, whatever the version of each."""
    together = {}
    for pin in found:
        together.setdefault((pin.image, shape(pin.tag)), []).append(pin)
    names = [image.rsplit("/", 1)[1] for image, _ in together]
    named = {}
    for (image, _), group in together.items():
        name = image.rsplit("/", 1)[1]
        if names.count(name) > 1:  # python:3.13-slim and python:3.13-alpine
            name = re.sub(r"[^a-z0-9]+", "-", f"{name}-{group[0].tag}".lower()).strip("-")
        named[f"{KIND}/{name}"] = group
    return named


# --- What changes in the files ----------------------------------------------


def rewrite(text, here, tag, digest):
    """The text with other tags and digests, and nothing else changed."""
    lines = text.splitlines(keepends=True)
    for pin in here:
        if pin.tag_line:
            lines[pin.tag_line - 1] = lines[pin.tag_line - 1].replace(pin.tag, tag, 1)
            lines[pin.line - 1] = lines[pin.line - 1].replace(pin.digest, digest, 1)
        else:
            old, new = f"{pin.image}:{pin.tag}@{pin.digest}", f"{pin.image}:{tag}@{digest}"
            lines[pin.line - 1] = lines[pin.line - 1].replace(old, new, 1)
    return "".join(lines)


def change(root, group, tag, digest):
    """What to commit: [(subject, {path: new content})], in order.

    multicz releases a component for a fix, and nothing for a chore. What runs in the cluster is
    a fix for each component that ships it. What only builds or tests is a chore.
    """
    name = group[0].image.rsplit("/", 1)[1]
    moving = [pin for pin in group if pin.to != (tag, digest)]
    new_tag = any(pin.tag != tag for pin in moving)
    wanted = f"update the {name} image to {tag}" if new_tag else f"use the rebuilt {name}:{tag}"
    commits = {}
    for path in dict.fromkeys(pin.path for pin in moving):
        here = [pin for pin in moving if pin.path == path]
        uses, service = {pin.use for pin in here}, path.split("/")[1]
        if CLUSTER in uses:
            subject = f"fix(kubernetes): {wanted}"
        elif CHART in uses:
            subject = f"fix(chart-{service}): {wanted}"
        elif RUNTIME in uses:
            subject = f"fix({service}): {wanted}"
        else:
            subject = f"chore: {wanted}"
        commits.setdefault(subject, {})[path] = rewrite((root / path).read_text(), here, tag, digest)
    documented = {}
    for path in tracked(root, "docs/reference"):
        text = new = (root / path).read_text()
        for old in {pin.tag for pin in moving if pin.use == CLUSTER} - {tag}:
            # As scripts/docs-reference.py writes it, only between its comments.
            new = re.sub(
                r"<!-- BEGIN .*?<!-- END -->",
                lambda block, old=old: block[0].replace(f"{name} `{old}`", f"{name} `{tag}`"),
                new,
                flags=re.DOTALL,
            )
        if new != text:
            documented[path] = new
    if documented:
        commits[f"docs(kubernetes): {wanted}"] = documented
    return list(commits.items())


ALLOWED = re.compile(r"application/.+|kubernetes/components/(?:sign-in/)?[^/]+/[^/]+\.ya?ml|docs/reference/.+\.md")


def checker(image, tag, digest):
    """Accepts a file in which only the pins of this image changed, to this tag and digest.

    It compares the texts, and knows nothing of what made the new one.
    """
    name = image.rsplit("/", 1)[1]
    allowed = [
        (re.compile(pattern, re.ASCII), text)
        for pattern, text in (
            (rf"{re.escape(image)}:{TAG}@{DIGEST}", f"{image}:{tag}@{digest}"),
            (rf"(?<=tag: ){TAG}", tag),
            (rf"(?<=digest: ){DIGEST}", digest),
            (rf"(?<={re.escape(name)} `){TAG}(?=`)", tag),
        )
    ]

    def check(path, old, new):
        if old is None or not ALLOWED.fullmatch(path):
            return "it is not a file that holds images"
        old, new = old.splitlines(keepends=True), new.splitlines(keepends=True)
        if len(old) != len(new):
            return "lines were added or removed"
        for number, (one, other) in enumerate(zip(old, new, strict=True), 1):
            if one != other and not any(pattern.sub(lambda _, text=text: text, one) == other for pattern, text in allowed):
                return f"line {number} changes something else than the image"
        return ""

    return check


# --- What is in an image ----------------------------------------------------


def output(*command, root=None):
    return subprocess.run(command, cwd=root, stdout=subprocess.PIPE, text=True, check=True).stdout


def scan(image, digest):
    """The packages of an image and their known vulnerabilities. Trivy only reads its files."""
    options = "--quiet --platform=linux/amd64 --scanners=vuln --list-all-pkgs --timeout=15m --format=json"
    return json.loads(output("trivy", "image", *options.split(), f"{image}@{digest}"))


PACKAGES = (
    (re.compile(r"python3\.\d+-minimal"), "Python"),
    (re.compile(r"libssl3(t64)?"), "OpenSSL"),
    (re.compile(r"libc6"), "glibc"),
    (re.compile(r"musl"), "musl"),
    (re.compile(r"stdlib"), "Go"),
)
VARIABLES = {"PYTHON_VERSION": "Python", "NODE_VERSION": "Node.js", "PG_VERSION": "PostgreSQL", "REDIS_VERSION": "Redis"}


def inside(config, report):
    """The versions of what matters in an image."""
    found = {}
    for result in report.get("Results") or []:
        for package in result.get("Packages") or []:
            for name, title in PACKAGES:
                if name.fullmatch(package.get("Name", "")):
                    release = package.get("Release")
                    found[title] = package.get("Version", "") + (f"-{release}" if release else "")
    for variable in config.get("config", {}).get("Env") or []:
        name, _, value = variable.partition("=")
        if name in VARIABLES:
            found[VARIABLES[name]] = value
    return found


def runtime_python(root):
    """The Python of the published images: the Dockerfiles have it in their paths."""
    found = set()
    for path in tracked(root, "application/*Dockerfile"):
        found |= set(re.findall(r"lib/python(3\.\d+)/site-packages", (root / path).read_text()))
    if len(found) != 1:
        raise Unknown(f"the Dockerfiles need one version of Python in their paths, not {sorted(found)}")
    return found.pop()


def accepts(engines, major):
    """Whether "engines" of a package.json takes the last release of a major of Node.js."""
    for one in engines.split("||"):
        found = re.fullmatch(r"\s*(\^|>=)\s*(\d+)(?:\.\d+){0,2}\s*", one)
        if found and (major == int(found[2]) or (found[1] == ">=" and major > int(found[2]))):
            return True
    return False


# --- What to propose --------------------------------------------------------


class Finder:
    """source is a registry.Registry. state(id, to) says "open" or "refused" for what the owner
    already knows, or nothing."""

    def __init__(self, root, source, now, scan=scan, release=updates.github_release, run=output, state=None):
        self.root, self.source, self.now = root, source, now
        self.scan, self.release, self.run = scan, release, run
        self.state = state or (lambda id, to: "")
        self.reports, self.releases = {}, {}
        # keep: the ids that still have something to say, whose issues must stay.
        self.notes, self.keep, self.failed = [], set(), False

    def note(self, id, text):
        self.notes.append({"id": id, "text": text})

    def all(self, limit):
        """The updates to propose. The decisions open no pull request: they are not counted."""
        found = []
        for id, group in groups(pins(self.root)).items():
            try:
                found += self.look(id, group)
            except (registry.Unreachable, subprocess.CalledProcessError, OSError, ValueError, KeyError) as error:
                # The next one can still be read. What is open for this one stays.
                self.failed = True
                self.keep |= {id, f"{id}-major", f"{id}-decision"}
                self.note(id, f"not read: {type(error).__name__}: {error}")
        self.keep |= {one["id"] for one in found}
        left = []
        for one in found:
            if state := self.state(one["id"], one["to"]):
                self.note(one["id"], f"{one['to']} is already {state}")
            else:
                left.append(one)
        left.sort(key=lambda one: (not one["urgent"], one["kind"] == "major", one["id"]))
        decisions = [one for one in left if one["kind"] == "decision"]
        changes = [one for one in left if one["kind"] != "decision"]
        for one in changes[limit:]:
            self.note(one["id"], f"{one['to']} waits for the next run: {limit} pull requests at most")
        return [one for one in changes[:limit] if self.verified(one)] + decisions

    def look(self, id, group):
        old = min(group, key=lambda pin: order(pin.tag))
        image, tag = old.image, old.tag
        if image in FOLLOWED:
            return self.follow(id, group, old)
        found = []
        for kind, newest, waiting in self.versions(id, old):
            if waiting:
                self.note(id, f"too recent, or without a date: {', '.join(waiting)}")
            if not newest:
                continue
            if kind == "version" and not self.due(old, group):
                self.note(id, f"{newest} waits: an image that only builds or tests changes once every {AGE} days")
            elif kind == "version":
                tag = newest
                reason = f"it was released at least {COOLDOWN} days ago"
                found.append(self.propose(id, kind, group, old, newest, self.source.digest(image, newest), reason))
            elif blocked := self.blocked(image, newest):
                decision = {"id": f"{id}-decision", "kind": "decision", "image": image, "to": newest, "tag": newest}
                found.append({**decision, "urgent": False, "reason": blocked, "old": [list(old.to)]})
            else:
                reason = "it is the newest one, and it may break something"
                digest = self.source.digest(image, newest)
                found.append(self.propose(f"{id}-major", kind, group, old, newest, digest, reason))
        if tag == old.tag:
            # A tag that is too recent, or the current one made again.
            found += self.urgent(id, group, old) or self.rebuild(id, group, old)
        return found

    def due(self, old, group):
        """Whether a newer version is worth a change: some tools have one every week."""
        if any(pin.use != TOOL for pin in group):
            return True
        date = self.published(old.image, old.tag)
        return not date or datetime.fromisoformat(date) <= self.now - timedelta(days=AGE)

    def versions(self, id, old):
        """The newest version that may not break, then the newest that may."""
        current = registry.Tag.parse(old.tag)
        if not current:
            return []
        following = registry.newer(old.tag, self.source.tags(old.image))
        if old.image == NODE:
            # Not the versions without a long support. It starts months after the release: no other
            # date is needed.
            lts = inside(self.source.image(old.image, f"lts{current.suffix}"), {})["Node.js"]
            short = [tag for tag in following if tag.numbers[0] > int(lts.split(".")[0])]
            if short:
                self.note(id, f"without a long support yet: {', '.join(tag.text for tag in short)}")
            following = [tag for tag in following if tag not in short]
        if len(current.numbers) == 1 or old.image == PYTHON:
            # The minor versions, or the corrections, come with the rebuilds.
            return [("major", following[-1].text if following else None, [])]
        texts = {tag.version: tag.text for tag in following}
        found = []
        for kind, breaks in (("version", False), ("major", True)):
            chosen, waiting = self.newest(old.image, current, texts, COOLDOWN, breaks)
            found.append((kind, texts.get(chosen), [texts[one] for one in waiting]))
        return found

    def newest(self, image, current, texts, days, breaks):
        return updates.newest(
            current.version, texts, lambda version: self.published(image, texts[version]), days, self.now, breaks
        )

    def published(self, image, tag):
        """When a version was released, or None."""
        if image in RELEASES:
            project, prefix = RELEASES[image]
            if (image, tag) not in self.releases:
                self.releases[image, tag] = self.release(project, prefix + registry.Tag.parse(tag).version)
            return self.releases[image, tag]["published"]
        created = self.source.image(image, tag).get("created") or ""
        # Some images say 1970, so that two builds give the same digest.
        return created if created > "2000" else None

    def blocked(self, image, tag):
        """What must change before this version can be used, or nothing."""
        numbers = registry.Tag.parse(tag).numbers
        if image == PYTHON:
            runs = runtime_python(self.root)
            if ".".join(map(str, numbers[:2])) != runs:
                return (
                    f"The services run on the Python {runs} of the distroless image, and must be built with the "
                    "same version. Another one changes together the distroless image, the paths of the Dockerfiles, "
                    "`application/.python-version` and `requires-python` in the `pyproject.toml` files."
                )
        if image == NODE:
            engines = json.loads((self.root / "application/web/package.json").read_text())["engines"]["node"]
            if not accepts(engines, numbers[0]):
                return "`engines` in `application/web/package.json` does not accept this version of Node.js."
        return ""

    def follow(self, id, group, old):
        """The version that the cluster runs, of the same image or of another one."""
        found = PINNED.findall((self.root / FOLLOWED[old.image]).read_text())
        for image, tag, digest in found:
            if image == old.image:
                if all(pin.to == (tag, digest) for pin in group):
                    return []
                kind = "rebuild" if tag == old.tag else "version"
                return [self.propose(id, kind, group, old, tag, digest, "the cluster runs it")]
        if len(found) != 1:
            raise Unknown(f"{FOLLOWED[old.image]}: which image is followed?")
        runs, current = registry.Tag.parse(found[0][1]), registry.Tag.parse(old.tag)
        if runs.numbers == current.numbers:
            return self.rebuild(id, group, old)
        tag = f"{current.prefix}{runs.version}{current.suffix}"
        reason = f"the cluster runs {runs.version}"
        return [self.propose(id, "version", group, old, tag, self.source.digest(old.image, tag), reason)]

    def rebuild(self, id, group, old):
        """The same tag, made again."""
        digest = self.source.digest(old.image, old.tag)
        old = next((pin for pin in group if pin.to != (old.tag, digest)), None)
        if not old:
            return []
        try:
            same = self.source.platform(old.image, digest) == self.source.platform(old.image, old.digest)
        except registry.Unreachable as error:
            if "answers 404" not in str(error):
                raise
            reason = "the registry deleted the current one, so nothing can be built"
            return [self.propose(id, "rebuild", group, old, old.tag, digest, reason, gone=True)]
        if same:
            self.note(id, f"{old.tag} was made again, but not for linux/amd64")
            return []
        update = self.propose(id, "rebuild", group, old, old.tag, digest, "")
        if update["urgent"]:
            reason = "it corrects serious vulnerabilities of what the cluster runs"
            return [{**update, "reason": reason}]
        changes = update["corrected"] or update["before"]["versions"] != update["after"]["versions"]
        age = (self.now - self.pinned_on(old)).days
        if changes and age >= AGE:
            return [{**update, "reason": f"the current one was pinned {age} days ago"}]
        why = f"proposed when the pin is {AGE} days old, it has {age}" if changes else "it changes nothing that matters"
        self.note(id, f"{old.tag} was made again: {why}")
        return []

    def urgent(self, id, group, old):
        """A recent version, when what the cluster runs needs it."""
        current = registry.Tag.parse(old.tag)
        if not current or len(current.numbers) < 3 or all(pin.use == TOOL for pin in group):
            return []
        texts = {tag.version: tag.text for tag in registry.newer(old.tag, self.source.tags(old.image))}
        chosen, _ = self.newest(old.image, current, texts, URGENT, False)
        if not chosen:
            return []
        reason = "it corrects serious vulnerabilities of what the cluster runs"
        digest = self.source.digest(old.image, texts[chosen])
        update = self.propose(id, "version", group, old, texts[chosen], digest, reason)
        return [update] if update["urgent"] else []

    def pinned_on(self, pin):
        """When the digest was first written: a new service that uses it does not make it new."""
        log = self.run("git", "log", "--reverse", "--format=%cI", f"-S{pin.digest}", "--", "application", root=self.root)
        return datetime.fromisoformat(log.split()[0]) if log.strip() else self.now

    def describe(self, image, digest):
        if (image, digest) not in self.reports:
            self.reports[image, digest] = self.scan(image, digest)
        report = self.reports[image, digest]
        config = self.source.image(image, digest)
        layers = self.source.manifest(image, self.source.platform(image, digest))["layers"]
        return report, {
            "size": sum(layer.get("size", 0) for layer in layers),
            "user": config.get("config", {}).get("User") or "root",
            "versions": inside(config, report),
        }

    def propose(self, id, kind, group, old, tag, digest, reason, gone=False):
        new_report, after = self.describe(old.image, digest)
        before, compared = None, {"corrected": [], "added": [], "left": []}
        if not gone:
            old_report, before = self.describe(old.image, old.digest)
            compared = registry.compare(old_report, new_report)
        release = self.releases.get((old.image, tag)) or {}
        clusters = {pin.path.split("/")[2] for pin in group if pin.use == CLUSTER}
        shipped = any(pin.use != TOOL for pin in group)
        return {
            "id": id,
            "kind": kind,
            "image": old.image,
            # A rebuild is known by its digest: to refuse one refuses only this one.
            "to": f"{tag}@{digest}" if kind == "rebuild" else tag,
            "tag": tag,
            "digest": digest,
            # It corrects something serious in what the cluster runs, or nothing can be built.
            "urgent": gone or (shipped and any(one["severity"] in SERIOUS for one in compared["corrected"])),
            "reason": reason,
            "old": [list(old.to)],
            "before": before,
            "after": after,
            **compared,
            "release": {"url": release.get("url", ""), "notes": release.get("notes", "")[:20000]},
            # What tests it: the images of the services, or the components of the cluster.
            "services": any(pin.use in (RUNTIME, TOOL) for pin in group),
            "hosts": sorted(name for name in clusters if (self.root / "tests" / name).is_dir()),
        }

    def verified(self, update):
        """Checks who made the image, when its publisher tells how. Without a proof, the image is
        neither tested nor proposed."""
        update["signed"] = False
        for start, command in SIGNED.items():
            if update["image"].startswith(start):
                try:
                    self.run(*(part.format(**update) for part in command))
                except subprocess.CalledProcessError:
                    self.failed = True
                    self.note(update["id"], f"{update['to']} is signed by its publisher, but the check failed")
                    return False
                update["signed"] = True
        return True


# --- What is written --------------------------------------------------------


def code(text, limit=120):
    """A short text written by others."""
    return f"`{re.sub(r'[^A-Za-z0-9 .,:;+~@/_()-]', '?', str(text))[:limit] or '-'}`"


def table(header, rows):
    return "\n".join("| " + " | ".join(row) + " |" for row in (header, ["---"] * len(header), *rows)) + "\n"


def weaknesses(title, found):
    if not found:
        return ""
    rows = [[code(one["id"]), code(one["package"]), code(one["severity"]), code(one["fixed"] or "no fix yet")] for one in found[:20]]
    more = f"\nAnd {len(found) - 20} more, not more serious.\n" if len(found) > 20 else ""
    listed = table(["Id", "Package", "Severity", "Fixed in"], rows)
    return f"\n<details><summary>{title}: {len(found)}</summary>\n\n{listed}{more}\n</details>\n"


def count(found):
    by = {}
    for one in found:
        by[one["severity"]] = by.get(one["severity"], 0) + 1
    return ", ".join(f"{number} {code(severity.lower())}" for severity, number in by.items()) or "none"


KINDS = {"version": "a newer version", "rebuild": "the same tag, made again", "major": "**a version that may break**"}
STEPS = {
    "build": "Build of every image",
    "images": "Functional tests of each image",
    "scan": "Known vulnerabilities and secrets (Trivy)",
    "stack": "Start of the services together",
    "integration": "Integration tests",
    "zap-page": "OWASP ZAP on the page",
    "zap-api": "OWASP ZAP on the api",
}


def tested(update, outcomes):
    """The results in markdown, and whether all the tests passed. The job that gives them runs the
    images: only known words are read."""
    wanted = STEPS if update["services"] else {"charts": "Checks of the charts"}
    if update["hosts"] and not update["services"]:
        wanted["cluster"] = f"Tests in a cluster: {', '.join(update['hosts'])}"
    words = ("success", "failure", "cancelled", "skipped")
    found = {title: outcomes.get(step) if outcomes.get(step) in words else "no result" for step, title in wanted.items()}
    rows = [[title, result if result == "success" else f"**{result}**"] for title, result in found.items()]
    return table(["Test", "Result"], rows), all(result == "success" for result in found.values())


def summary(update, commits, outcomes, run_url):
    """The markdown of the issue and of the pull request, and whether the tests passed."""
    image, tag, old = code(update["image"]), code(update["tag"]), update["old"][0]
    if update["kind"] == "decision":
        return (
            f"{image} has a newer version, {tag}. `application/` uses {code(old[0])}.\n\n{update['reason']}\n\n"
            "Nothing is proposed: it is a decision to take. Close this issue as not planned to hear nothing more "
            "of this version.\n"
        ), False
    text = f"{image}: {KINDS[update['kind']]}. Why now: {update['reason']}.\n\n"
    before, after = update["before"], update["after"]
    rows = [["Tag", code(old[0]), tag], ["Digest", code(old[1]), code(update["digest"])]]
    if before:
        rows.append(["Compressed size", *(f"{one['size'] / 1e6:.1f} MB" for one in (before, after))])
        rows.append(["User", code(before["user"]), code(after["user"])])
        for title in dict.fromkeys([*VARIABLES.values(), *(title for _, title in PACKAGES)]):
            if title in before["versions"] or title in after["versions"]:
                rows.append([title, *(code(one["versions"].get(title, "none")) for one in (before, after))])
    text += table(["", "Current", "New"], rows)
    text += (
        f"\nKnown vulnerabilities, for Trivy: corrected: {count(update['corrected'])}. Added: {count(update['added'])}. "
        f"Left: {count(update['left'])}.\n"
    )
    text += weaknesses("Corrected", update["corrected"]) + weaknesses("Added", update["added"])
    signed = "The signature of its publisher was checked."
    unsigned = "Its publisher documents no signature to check: only the digest says what it is."
    text += f"\n{signed if update['signed'] else unsigned}\n"
    results, passed = tested(update, outcomes)
    text += f"\n## Tests\n\n{results}\n[This run]({run_url}) made them. The checks of the pull request make them again.\n"
    text += "\n## After the merge\n\n"
    released = [found[1] for subject, _ in commits if (found := re.match(r"fix\(([a-z-]+)\)", subject))]
    if not released:
        return text + "Nothing is released: this image only builds or tests.\n", passed
    text += (
        f"The pipeline of `main` releases {', '.join(code(one) for one in released)} and what ships them. The cluster takes "
        "a release of a service only when its pin changes in `kubernetes/components/vps-*/source.yaml`, by hand.\n"
    )
    if "kubernetes" in released:
        text += "What changes in `kubernetes/` reaches production with the next deployment pull request.\n"
    return text, passed


TITLES = {
    "decision": "Decide when to use {name}:{tag}",
    "rebuild": "Use the rebuilt image {name}:{tag}",
    "major": "Update the image {name} to {tag}, which may break",
    "version": "Update the image {name} to {tag}",
}


def proposal(root, known, update, results, run_url):
    """The updates.Update of what find wrote. The files are computed again from main: only the names,
    the tag and the digest are used, once checked."""
    id, tag = update["id"], update["tag"]
    group = known.get(re.sub(r"-(major|decision)$", "", id))
    if not group or group[0].image != update["image"] or shape(tag) != shape(group[0].tag):
        raise updates.Refused(f"{id} is not an image of application/")
    if not re.fullmatch(TAG, tag, re.ASCII):
        raise updates.Refused(f"{id} has no tag")
    commits, decision = [], update["kind"] == "decision"
    if not decision:
        if not re.fullmatch(DIGEST, update["digest"]):
            raise updates.Refused(f"{id} has no digest")
        commits = change(root, group, tag, update["digest"])
    outcomes = read(results / f"result-{id.split('/')[1]}.json")
    text, passed = summary(update, commits, outcomes, run_url)
    release = update.get("release") or {}
    details = f"\n## Release notes\n\n{updates.quote(release['notes'], 6000)}\n\n{release['url']}\n" if release.get("notes") else ""
    return updates.Update(
        id=id,
        to=update["to"],
        title=TITLES[update["kind"]].format(name=update["image"].rsplit("/", 1)[1], tag=tag),
        summary=text,
        commits=[updates.Commit(subject, files) for subject, files in commits],
        details=details,
        passed=passed,
        problem="a decision to take" if decision else "",
    )


def read(path):
    """What a test wrote, or nothing."""
    try:
        found = json.loads(path.read_text()[:10000])
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def publish(root, found, results, publisher, run_url):
    """Publishes each update, and says whether one could not be, or something could not be read."""
    known, failed = groups(pins(root)), found["failed"]
    for update in found["updates"]:
        try:
            wanted = proposal(root, known, update, results, run_url)
            done = publisher.publish(wanted, checker(update["image"], update["tag"], update.get("digest", "")))
        except (updates.Refused, RuntimeError) as error:
            failed, done = True, "not published"
            print(f"::error::{update['id']}: {error}")
        print(f"- {code(update['id'])}: {done}")
    comment = "Nothing is left to update here: `main` has this version, or it is not proposed anymore."
    for id in publisher.close(KIND, set(found["keep"]), comment):
        print(f"- {code(id)}: closed")
    return failed


# --- The commands -----------------------------------------------------------


def report(found):
    lines = [f"- {code(one['id'])}: {one['kind']}, {code(one['to'], 200)}" for one in found["updates"]]
    lines += [f"- {code(one['id'])}: {one['text']}" for one in found["notes"]]
    return "\n".join(["## Images of the application", "", *(lines or ["Everything is up to date."])])


def known_state():
    """What the owner already knows of an update. The issues are read as anyone can."""
    publisher = updates.Publisher(ROOT, dry_run=True, author=os.environ["GITHUB_REPOSITORY_OWNER"])

    def state(id, to):
        if publisher.refused(id, to):
            return "refused"
        return "open" if publisher.pending(id) == to else ""

    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("pins")
    finding = commands.add_parser("find")
    finding.add_argument("file", type=Path)
    finding.add_argument("--limit", type=int, default=3)
    finding.add_argument("--again", action="store_true")
    applying = commands.add_parser("apply")
    applying.add_argument("file", type=Path)
    applying.add_argument("id")
    publishing = commands.add_parser("publish")
    publishing.add_argument("file", type=Path)
    publishing.add_argument("results", type=Path)
    publishing.add_argument("--dry-run", action="store_true")
    publishing.add_argument("--author", default="@me")
    options = parser.parse_args()

    if options.command == "pins":
        for pin in pins(ROOT):
            print(f"{pin.path}:{pin.line} {pin.use} {pin.image}:{pin.tag}@{pin.digest}")
    elif options.command == "find":
        finder = Finder(ROOT, registry.Registry(), datetime.now(UTC), state=None if options.again else known_state())
        found = {"updates": finder.all(options.limit), "keep": sorted(finder.keep), "notes": finder.notes}
        options.file.write_text(json.dumps({**found, "failed": finder.failed}, indent=1))
        print(report(found))
    elif options.command == "apply":
        update = next(one for one in json.loads(options.file.read_text())["updates"] if one["id"] == options.id)
        group = groups(pins(ROOT))[re.sub(r"-major$", "", options.id)]
        for _, files in change(ROOT, group, update["tag"], update["digest"]):
            for path, text in files.items():
                (ROOT / path).write_text(text)
    else:
        publisher = updates.Publisher(ROOT, os.environ.get("ASSIGNEE", ""), options.dry_run, options.author)
        found = json.loads(options.file.read_text())
        sys.exit(publish(ROOT, found, options.results, publisher, os.environ.get("RUN_URL", "")))


if __name__ == "__main__":
    main()
