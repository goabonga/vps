# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The rules: one file for each application, in data/, checked when it is read.

Every rule names the official page that says it, quotes the sentence, and says when someone
last read it. data/README.md describes the format for the ones who write it.
"""

import tomllib
from collections.abc import Iterator
from datetime import date
from functools import cache
from importlib.resources import files
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    WithJsonSchema,
    model_validator,
)

from vps_escales.versions import Version


def _version(value: object) -> object:
    return Version.parse(value) if isinstance(value, str) else value


VersionText = Annotated[
    Version,
    BeforeValidator(_version),
    PlainSerializer(str, return_type=str),
    WithJsonSchema({"type": "string", "examples": ["18.2.8"]}),
]
Slug = Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=60)]
Text = Annotated[str, Field(min_length=1)]


class Model(BaseModel):
    """A field that is not known is a mistake, and nothing changes once it is read."""

    model_config = ConfigDict(extra="forbid", frozen=True, arbitrary_types_allowed=True)


class Evidence(Model):
    """Who says it. The quote is copied from the page, word for word."""

    source: str = Field(pattern=r"^https://[^\s]+$")
    quote: str = Field(min_length=10, max_length=400)
    verified_on: date


class Rule(Evidence):
    id: Slug
    # documented: the page says it. interpreted: the page implies it, and why says how.
    confidence: Literal["documented", "interpreted"] = "documented"
    why: Text | None = None

    @model_validator(mode="after")
    def explain_an_interpretation(self) -> Self:
        if (self.confidence == "interpreted") != (self.why is not None):
            raise ValueError("why explains an interpreted rule, and only that")
        return self


class Stops(Rule):
    """Lines that no upgrade may jump over."""

    kind: Literal["stops"]
    text: Text
    at: list[VersionText] = Field(min_length=1)
    # Who needs the stop, when it is not everyone.
    condition: Text | None = None


class Sequence(Rule):
    """One major, or one line, after the other."""

    kind: Literal["sequence"]
    text: Text
    unit: Literal["major", "line"]
    since: VersionText | None = None
    until: VersionText | None = None
    # The newest patch of the current one comes first.
    finish: bool = False


class Minimum(Rule):
    """to is only reached from start, or later."""

    kind: Literal["minimum"]
    text: Text
    to: VersionText
    start: VersionText


class OnlyFrom(Rule):
    """to is only reached from some lines."""

    kind: Literal["only-from"]
    text: Text
    to: VersionText
    lines: list[VersionText] = Field(min_length=1)


class Finish(Rule):
    """to is only reached from the newest patch of the current line."""

    kind: Literal["finish"]
    text: Text
    to: VersionText


Constraint = Annotated[
    Stops | Sequence | Minimum | OnlyFrom | Finish,
    Field(discriminator="kind"),
]


class Variable(Model):
    """A setting that changed its name, or that is gone, or that is new."""

    old: str | None = None
    new: str | None = None


class Action(Rule):
    """Something to do by hand, when an upgrade goes through at."""

    # upgrade replaces the usual way: a new tag, then docker compose pull and up.
    phase: Literal["before", "upgrade", "after"]
    title: Text
    text: Text
    # The first version that needs it. Else it comes back, at each step or at each new line.
    at: VersionText | None = None
    every: Literal["step", "line"] | None = None
    since: VersionText | None = None
    condition: Text | None = None
    variables: list[Variable] = []
    command: str | None = None

    @model_validator(mode="after")
    def once_or_often(self) -> Self:
        if (self.at is None) == (self.every is None):
            raise ValueError("an action has either at or every")
        if self.since is not None and self.every is None:
            raise ValueError("since goes with every")
        return self


class Requirement(Rule):
    """Which versions of another service this application works with, from at on."""

    at: VersionText
    until: VersionText | None = None
    service: Slug
    minimum: VersionText | None = None
    maximum: VersionText | None = None
    # Versions in between that do not work.
    broken: list[VersionText] = []
    # Only one service of a choice is needed: PostgreSQL, or MariaDB.
    choice: Slug | None = None

    @model_validator(mode="after")
    def at_least_one_limit(self) -> Self:
        if self.minimum is None and self.maximum is None:
            raise ValueError("a requirement has a minimum or a maximum")
        return self


class Avoid(Rule):
    """Versions where a route never stops."""

    versions: list[VersionText] = Field(min_length=1)
    text: Text


class Backup(Evidence):
    text: Text
    command: str | None = None


class Image(Model):
    name: str = Field(pattern=r"^[a-z0-9.-]+(/[a-z0-9._-]+)+$")
    # For the tags that do not start with the version of the application.
    pattern: str | None = None


class Feed(Model):
    """Where the project publishes its releases."""

    kind: Literal["github-releases", "gitlab-tags", "postgresql", "mongodb"]
    # The project, for the first two.
    project: str | None = Field(default=None, pattern=r"^[\w.-]+/[\w.-]+$")
    prefix: str = ""


class Releases(Model):
    """The newest version of each line, on checked_on."""

    source: str = Field(pattern=r"^https://[^\s]+$")
    checked_on: date
    latest: list[VersionText] = Field(min_length=1)


class Application(Model):
    id: Slug
    name: str
    role: Literal["application", "database"]
    homepage: str = Field(pattern=r"^https://[^\s]+$")
    # What the other applications ask for: a PostgreSQL has several images.
    provides: Slug | None = None
    # How many numbers name a line of releases: 1 for PostgreSQL 18, 2 for GitLab 18.2.
    line_size: Literal[1, 2]
    images: list[Image] = Field(min_length=1)
    # The hosts of the project, the only ones that a source may use.
    hosts: list[str] = []
    # Nothing is said of an upgrade from before documented_from, nor to after reviewed_to:
    # nobody read these notes.
    documented_from: VersionText | None = None
    reviewed_to: VersionText | None = None
    releases: Releases | None = None
    feed: Feed | None = None
    backup: Backup | None = None
    # When the project stops to maintain a line.
    ends: dict[str, date] = {}
    constraints: list[Constraint] = []
    actions: list[Action] = []
    requires: list[Requirement] = []
    avoid: list[Avoid] = []

    @property
    def covered(self) -> bool:
        """False for a service that is only known because others need it."""
        return self.reviewed_to is not None

    def rules(self) -> Iterator[Rule]:
        yield from (*self.constraints, *self.actions, *self.requires, *self.avoid)

    @model_validator(mode="after")
    def check(self) -> Self:
        parts = (self.documented_from, self.reviewed_to, self.releases, self.backup)
        if any(part is None for part in parts) and any(parts):
            raise ValueError(
                "documented_from, reviewed_to, releases and backup go together"
            )
        ids = [rule.id for rule in self.rules()]
        if twice := {name for name in ids if ids.count(name) > 1}:
            raise ValueError(f"ids used twice: {', '.join(sorted(twice))}")
        if ids and not self.covered:
            raise ValueError("rules need documented_from and reviewed_to")
        evidence: list[Evidence] = list(self.rules())
        if self.backup:
            evidence.append(self.backup)
        for item in evidence:
            if urlsplit(item.source).hostname not in self.hosts:
                raise ValueError(f"{item.source} is not on a host of the project")
        for image in self.images:
            if image.pattern and "(?P<version>" not in image.pattern:
                raise ValueError(f"the pattern of {image.name} has no version")
        return self

    def image(self, name: str) -> Image | None:
        return next((image for image in self.images if image.name == name), None)


def full_name(image: str) -> str:
    """The whole name of an image, as Docker reads it: postgres is on docker.io."""
    first, slash, _ = image.partition("/")
    if not slash:
        return f"docker.io/library/{image}"
    if "." in first or ":" in first or first == "localhost":
        if first in ("index.docker.io", "registry-1.docker.io"):
            return full_name(image.partition("/")[2])
        return image
    return f"docker.io/{image}"


def parse(text: str) -> Application:
    return Application.model_validate(tomllib.loads(text))


@cache
def catalogue() -> dict[str, Application]:
    """Every application, by its id."""
    folder = files("vps_escales") / "data"
    found: dict[str, Application] = {}
    images: set[str] = set()
    for file in sorted(folder.iterdir(), key=lambda file: file.name):
        if not file.name.endswith(".toml"):
            continue
        application = parse(file.read_text(encoding="utf-8"))
        if file.name != f"{application.id}.toml":
            raise ValueError(f"{file.name} describes {application.id}")
        names = {image.name for image in application.images}
        if images & names:
            raise ValueError(f"{file.name}: an image belongs to another application")
        images |= names
        found[application.id] = application
    return found


def find(image: str, applications: dict[str, Application]) -> Application | None:
    """The application of an image, by the name that a Compose file gives it."""
    name = full_name(image)
    return next((app for app in applications.values() if app.image(name)), None)
