#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Finds the versions that kubernetes/ pins, and replaces them without touching anything else.

It reads every file, so a new component needs nothing here. It understands:

- an OCIRepository with a tag and a digest, a GitRepository with a tag and a commit;
- an image written name:tag@sha256:..., wherever it is, also in the text of a patch;
- in the values of a HelmRelease, a tag with a digest next to it, or tag@sha256:... The chart
  gives the name of the image.

Anything else that looks like a version is a problem, which is told and never ignored.

Usage: scripts/kubernetes_pins.py
  Prints what it finds, and exits with 1 when there is a problem.
"""

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from registry import Tag

ROOT = Path(__file__).resolve().parent.parent
DIGEST = r"sha256:[0-9a-f]{64}"
IMAGE = re.compile(rf"(?P<repository>[a-z0-9.-]+\.[a-z]+(?::\d+)?/[a-z0-9._/-]+):(?P<tag>[\w.-]+)@(?P<digest>{DIGEST})")
TAGGED = re.compile(rf"(?P<tag>[\w.-]+)@(?P<digest>{DIGEST})")
PINNED = re.compile(rf"{DIGEST}|\b[0-9a-f]{{40}}\b")
# Other ways to download something, that nothing here uses.
FOREIGN_KINDS = {"HelmRepository", "HelmChart", "Bucket", "ExternalArtifact", "ImageRepository", "ImagePolicy"}
FOREIGN_KEYS = {"newTag", "newName", "helmCharts", "semver", "semverFilter", "branch"}


@dataclass(frozen=True)
class Spot:
    """Where a value is written: between two characters of a file."""

    path: str
    start: int
    end: int


@dataclass(frozen=True)
class Pin:
    kind: str  # chart, git, image, or value: an image that only a chart names
    path: str
    name: str  # of the object of Flux, or of the image
    repository: str  # docker.io/library/redis, or the address of a Git repository
    tag: str
    digest: str  # or a commit
    tags: tuple
    digests: tuple
    keys: tuple = ()  # where a value is in the ones of its chart

    @property
    def component(self):
        parts = self.path.split("/")
        return parts[2] if parts[1] == "components" else f"{parts[2]}/{Path(parts[-1]).stem}"


@dataclass
class Found:
    pins: list = field(default_factory=list)
    problems: list = field(default_factory=list)


class File:
    def __init__(self, root, path, found):
        self.path = path
        self.text = (root / path).read_text()
        self.found = found
        self.seen = set()

    def problem(self, message, node=None):
        line = f":{node.start_mark.line + 1}" if node is not None else ""
        self.found.problems.append(f"{self.path}{line}: {message}")

    def spot(self, node, value):
        start = self.text.index(value, node.start_mark.index, node.end_mark.index)
        return Spot(self.path, start, start + len(value))

    def add(self, kind, name, repository, tag, digest, keys=()):
        """A pin, from the nodes that hold its tag and its digest: one or two."""
        nodes = (tag, digest)
        values = (tag.value, digest.value)
        if tag is digest:
            read = IMAGE.fullmatch(tag.value) or TAGGED.fullmatch(tag.value)
            values = (read["tag"], read["digest"])
        if Tag.parse(values[0]) is None:
            self.problem(f"{values[0]} is not a version", tag)
            return
        spots = [self.spot(node, value) for node, value in zip(nodes, values, strict=True)]
        if tag is digest:
            # The tag may also be a part of the name.
            start = spots[1].start - 1 - len(values[0])
            spots[0] = Spot(self.path, start, start + len(values[0]))
        pin = Pin(kind, self.path, name, repository, *values, (spots[0],), (spots[1],), keys)
        self.found.pins.append(pin)

    def read(self):
        if self.path.endswith(".yaml"):
            try:
                documents = list(yaml.compose_all(self.text, Loader=yaml.SafeLoader))
            except yaml.YAMLError as error:
                self.problem(f"not a YAML file: {error}")
                documents = []
            for document in documents:
                if document is not None:
                    self.document(document)
        used = [spot for pin in self.found.pins for spot in pin.digests if spot.path == self.path]
        for match in PINNED.finditer(self.text):
            if not any(spot.start <= match.start() < spot.end for spot in used):
                line = self.text.count("\n", 0, match.start()) + 1
                self.found.problems.append(f"{self.path}:{line}: {match[0][:19]}... belongs to nothing that is understood")

    def document(self, node):
        kind = scalar(get(node, "kind"))
        name = scalar(get(node, "metadata", "name"))
        if kind in FOREIGN_KINDS:
            self.problem(f"a {kind} is not understood", node)
        if kind in ("OCIRepository", "GitRepository"):
            self.source(kind, name, node)
        if kind == "HelmRelease":
            if get(node, "spec", "chartRef", "name") is None:
                self.problem("this HelmRelease has no chartRef", node)
            values = get(node, "spec", "values")
            if values is not None:
                self.values(values, scalar(get(node, "spec", "chartRef", "name")), ())
        self.walk(node, kind)

    def source(self, kind, name, node):
        url, reference = get(node, "spec", "url"), get(node, "spec", "ref")
        exact = "digest" if kind == "OCIRepository" else "commit"
        keys = {scalar(key) for key, _ in reference.value} if isinstance(reference, yaml.MappingNode) else set()
        if url is None or keys != {"tag", exact}:
            self.problem(f"this {kind} must have a url, a tag and a {exact}, and nothing else", node)
            return
        start = "oci://" if kind == "OCIRepository" else "https://github.com/"
        if not url.value.startswith(start):
            self.problem(f"the address of this {kind} does not start with {start}", url)
            return
        tag, digest = get(reference, "tag"), get(reference, exact)
        kind = "chart" if kind == "OCIRepository" else "git"
        self.add(kind, name, url.value.removeprefix("oci://").removesuffix(".git"), tag, digest)

    def values(self, node, chart, keys):
        """The images that the values of a chart pin."""
        if isinstance(node, yaml.SequenceNode):
            for index, item in enumerate(node.value):
                self.values(item, chart, (*keys, index))
        if not isinstance(node, yaml.MappingNode):
            return
        tag, digest = get(node, "tag"), get(node, "digest")
        if isinstance(tag, yaml.ScalarNode):
            if TAGGED.fullmatch(tag.value):
                self.add("value", chart, "", tag, tag, keys)
            elif isinstance(digest, yaml.ScalarNode) and re.fullmatch(DIGEST, digest.value):
                self.add("value", chart, "", tag, digest, keys)
            else:
                self.problem("this tag has no digest", tag)
        for key, value in node.value:
            self.values(value, chart, (*keys, scalar(key)))

    def patch(self, node):
        """The images of a patch, which is a text for the one that holds it."""
        for match in re.finditer(r"(?m)^\s*(?:- )?image: (\S+)", self.text[node.start_mark.index : node.end_mark.index]):
            read = IMAGE.fullmatch(match[1])
            if read is None or Tag.parse(read["tag"]) is None:
                self.problem(f"the image {match[1]} is not written name:tag@sha256:...", node)
                continue
            start = node.start_mark.index + match.start(1)
            tag, digest = (Spot(self.path, start + read.start(part), start + read.end(part)) for part in ("tag", "digest"))
            name = read["repository"].rsplit("/", 1)[-1]
            pin = Pin("image", self.path, name, read["repository"], read["tag"], read["digest"], (tag,), (digest,))
            self.found.pins.append(pin)

    def walk(self, node, kind):
        """Every image, once: an alias is the same node as its anchor."""
        if id(node) in self.seen:
            return
        self.seen.add(id(node))
        if isinstance(node, yaml.ScalarNode):
            read = IMAGE.fullmatch(node.value)
            if read:
                self.add("image", read["repository"].rsplit("/", 1)[-1], read["repository"], node, node)
        if isinstance(node, yaml.SequenceNode):
            for item in node.value:
                self.walk(item, kind)
        if isinstance(node, yaml.MappingNode):
            for key, value in node.value:
                name = scalar(key) or ""
                if name in FOREIGN_KEYS and kind in ("Kustomization", "OCIRepository", "GitRepository", "HelmRelease", None):
                    self.problem(f"{name} is not understood", key)
                if isinstance(value, yaml.ScalarNode) and re.fullmatch(r"image|\w*Image|imageName", name):
                    if value.value and not IMAGE.fullmatch(value.value):
                        self.problem(f"the image {value.value} is not written name:tag@sha256:...", value)
                if name == "resources" and isinstance(value, yaml.SequenceNode):
                    for item in value.value:
                        if isinstance(item, yaml.ScalarNode) and re.search(r"://|\.git\b|\?ref=|^github\.com", item.value):
                            self.problem(f"{item.value} is downloaded without a digest", item)
                if name == "patch" and isinstance(value, yaml.ScalarNode):
                    self.patch(value)
                self.walk(value, kind)


def scalar(node):
    return node.value if isinstance(node, yaml.ScalarNode) else None


def get(node, *keys):
    for key in keys:
        if not isinstance(node, yaml.MappingNode):
            return None
        node = next((value for name, value in node.value if scalar(name) == key), None)
    return node


def find(root=ROOT):
    """Every pin of kubernetes/, and what is not understood."""
    found = Found()
    for path in sorted((root / "kubernetes").rglob("*")):
        # The changelogs name commits.
        if path.is_file() and path.suffix != ".md":
            File(root, str(path.relative_to(root)), found).read()
    charts = {pin.name for pin in found.pins if pin.kind == "chart"}
    for pin in found.pins:
        if pin.kind == "value" and pin.name not in charts:
            found.problems.append(f"{pin.path}: no OCIRepository is named {pin.name}")
    return found


def replace(root, changes):
    """The new content of the files, by path. changes: {old digest: (old tag, new tag, new digest)}."""
    edits = {}
    for pin in find(root).pins:
        if pin.digest not in changes:
            continue
        old, tag, digest = changes[pin.digest]
        if pin.tag != old:
            raise ValueError(f"{pin.path}: {pin.digest} is {pin.tag}, not {old}")
        for spots, value in ((pin.tags, tag), (pin.digests, digest)):
            for spot in spots:
                edits.setdefault(spot.path, set()).add((spot.start, spot.end, value))
    found = {}
    for path, spots in edits.items():
        text = (root / path).read_text()
        for start, end, value in sorted(spots, reverse=True):
            text = text[:start] + value + text[end:]
        found[path] = text
    return found


def main():
    found = find()
    for pin in found.pins:
        print(f"{pin.component}: {pin.kind} {pin.repository or f'an image of {pin.name}'} {pin.tag}")
    for problem in found.problems:
        print(f"::error::{problem}")
    sys.exit(bool(found.problems))


if __name__ == "__main__":
    main()
