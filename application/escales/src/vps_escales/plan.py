# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The plan of a whole stack: the route of each service, in an order that works."""

from collections import Counter, deque
from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from typing import Literal

from vps_escales.route import Hop, Road
from vps_escales.rules import (
    Action,
    Application,
    Backup,
    Constraint,
    Model,
    Requirement,
    VersionText,
)
from vps_escales.versions import Tag, Version, read_tag

# A rule that nobody read again for this long is shown as old.
OLD = timedelta(days=180)

Status = Literal[
    "route",  # there is something to do
    "up-to-date",
    "needs-version",  # the tag does not say it: latest, v4
    "prerelease",
    "too-old",  # from before the first version whose notes were read
    "ahead",  # newer than every known version
    "backwards",  # the target is older
    "no-route",  # the rules leave no way
    "not-covered",  # known, but without any rule
]
Choice = Literal["asked", "newest", "kept", "needed", "end-of-life"]
State = Literal["met", "unmet", "absent", "ambiguous"]


class Service(Model):
    """A service of the stack, as its user describes it."""

    image: str
    tag: str
    # What the tag does not say.
    version: VersionText | None = None
    target: VersionText | None = None


class Need(Model):
    """Another service that a step asks for."""

    rule: Requirement
    state: State
    found: VersionText | None = None


class Step(Model):
    # Made of the lines, not of the versions: a new patch does not lose what was ticked.
    id: str
    service: int
    start: VersionText
    to: VersionText
    new_tag: str | None
    new_line: bool
    reasons: list[Constraint]
    backup: Backup
    before: list[Action]
    upgrade: list[Action]
    after: list[Action]
    needs: list[Need]
    # This service and the one it needs cannot go one after the other.
    conflict: bool = False


class Destination(Model):
    application: str
    status: Status
    version: VersionText | None = None
    target: VersionText | None = None
    choice: Choice | None = None
    # The versions one may ask for.
    choices: list[VersionText] = []
    # Newer lines whose notes nobody read: the route ends before them.
    unread: list[VersionText] = []


class Plan(Model):
    services: list[Destination]
    steps: list[Step]


def is_old(verified_on: date, today: date) -> bool:
    return today - verified_on > OLD


def _given[T](value: T | None) -> T:
    """What is known at this point of the plan; None is an error of the engine."""
    if value is None:
        raise ValueError("a route was planned without what it needs")
    return value


class _Traveller:
    """A service on its way."""

    def __init__(
        self, index: int, service: Service, application: Application, road: Road
    ) -> None:
        self.index = index
        self.service = service
        self.application = application
        self.road = road
        image = application.image(service.image)
        self.tag: Tag = read_tag(service.tag, image.pattern if image else None)
        self.key = application.id
        self.version = service.version or self._version_of_tag()
        self.target: Version | None = None
        self.choice: Choice | None = None
        self.hops: deque[Hop] = deque()
        self.status = self._first_status()

    def _version_of_tag(self) -> Version | None:
        version = self.tag.version
        if version is None or len(version.parts) < self.application.line_size:
            return None
        return version

    def _first_status(self) -> Status:
        if not self.application.covered:
            return "not-covered"
        if self.version is None:
            return "needs-version"
        if self.tag.prerelease and self.service.version is None:
            return "prerelease"
        first = self.application.documented_from
        if first is not None and self.version < first:
            return "too-old"
        if self.version > self.road.newest[-1] or not self.road.read:
            return "ahead"
        if self.road.line(self.version) > self.road.line(self.road.read[-1]):
            return "ahead"
        return "route"

    @property
    def follows(self) -> bool:
        """Whether it only names a line, as postgres:17 whose image gets the patches."""
        size = self.application.line_size
        return self.version is not None and len(self.version.parts) <= size

    @property
    def moves(self) -> bool:
        return self.status == "route"

    def go(self, target: Version, choice: Choice) -> None:
        version = _given(self.version)
        self.target, self.choice = target, choice
        same_line = self.road.line(target) == self.road.line(version)
        if target < version:
            self.status = "backwards"
        elif target == version or (self.follows and same_line):
            self.status = "up-to-date"
        else:
            hops = self.road.hops(version, target)
            if hops is None:
                self.status = "no-route"
            else:
                self.hops = deque(hops)

    def requirements(self, version: Version | None) -> list[Requirement]:
        """What this version asks to the others."""
        if version is None:
            return []
        return [
            rule
            for rule in self.application.requires
            if rule.at <= version and (rule.until is None or version < rule.until)
        ]

    def destination(self) -> Destination:
        return Destination(
            application=self.application.id,
            status=self.status,
            version=self.version,
            target=self.target,
            choice=self.choice,
            choices=[v for v in self.road.read if not self.version or v > self.version],
            unread=list(self.road.unread),
        )


def _too_old(rule: Requirement, version: Version) -> bool:
    # A tag such as postgres:14 gets the patches: it is not the broken 14.0.
    exact = len(version.parts) > 1
    below = rule.minimum is not None and version < rule.minimum
    return below or (exact and version in rule.broken)


def _accepts(rule: Requirement, version: Version) -> bool:
    """A limit such as 16 speaks of every 16.x."""
    if _too_old(rule, version):
        return False
    if rule.maximum is None:
        return True
    return version.line(len(rule.maximum.parts)) <= rule.maximum


def _database_target(
    database: _Traveller, others: list[_Traveller], alone: bool, today: date
) -> tuple[Version, Choice]:
    """Where to take a database that others use: only as far as they need.

    A newer one may be too new for them, and they rarely say so. It moves when one of them
    needs it, or when its line is not maintained any more.
    """
    road, version = database.road, _given(database.version)
    if alone:
        return road.read[-1], "newest"

    def maintained(line: Version, days: int = 0) -> bool:
        end = database.application.ends.get(str(line))
        return end is None or end > today + timedelta(days=days)

    provided = database.application.provides
    rules = [
        rule
        for other in others
        for rule in other.requirements(other.target or other.version)
        if rule.service == provided
    ]
    here = road.newest_of(version) or version
    stay = version if database.follows else max(here, version)
    needed = any(_too_old(rule, stay) for rule in rules)
    if not needed and maintained(road.line(version)):
        return stay, "kept"
    fits = [
        v
        for v in road.read
        if v > version
        and maintained(road.line(v))
        and all(_accepts(rule, v) for rule in rules)
    ]
    if not fits:
        return stay, "kept"
    if not any(rule.maximum for rule in rules):
        # Nobody says how new it may be: the first one that will last a year.
        lasting = [v for v in fits if maintained(road.line(v), days=365)]
        return (lasting or fits)[0], "needed" if needed else "end-of-life"
    return fits[-1], "needed" if needed else "end-of-life"


class _Convoy:
    """The services, that leave one after the other."""

    def __init__(self, travellers: list[_Traveller]) -> None:
        self.travellers = travellers
        self.position = {t.index: t.version for t in travellers}
        self.names: Counter[str] = Counter()
        self.providers: dict[str, list[_Traveller]] = {}
        for traveller in travellers:
            if provided := traveller.application.provides:
                self.providers.setdefault(provided, []).append(traveller)

    def need(self, rule: Requirement) -> Need:
        providers = self.providers.get(rule.service, [])
        found = [self.position[provider.index] for provider in providers]
        only = found[0] if len(found) == 1 else None
        if not providers:
            return Need(rule=rule, state="absent")
        if all(version and _accepts(rule, version) for version in found):
            return Need(rule=rule, state="met", found=only)
        if only is None:
            return Need(rule=rule, state="ambiguous")
        return Need(rule=rule, state="unmet", found=only)

    def _waits_for(self, traveller: _Traveller) -> bool:
        """Whether a service that it needs has to move first."""
        return any(
            self.need(rule).state == "unmet" and self.providers[rule.service][0].hops
            for rule in traveller.requirements(traveller.hops[0].to)
        )

    def _held_by(self, database: _Traveller) -> bool:
        """Whether an application that is still old would not work with it."""
        provided = database.application.provides
        if provided is None or len(self.providers[provided]) > 1:
            return False
        here, there = self.position[database.index], database.hops[0].to
        return any(
            rule.service == provided
            and not _accepts(rule, there)
            # It was already too new for it: waiting changes nothing.
            and here is not None
            and _accepts(rule, here)
            for other in self.travellers
            for rule in other.requirements(self.position[other.index])
        )

    def steps(self) -> Iterable[Step]:
        order = sorted(
            self.travellers, key=lambda t: (t.application.role == "database", t.index)
        )
        while waiting := [traveller for traveller in order if traveller.hops]:
            free = [
                traveller
                for traveller in waiting
                if not self._waits_for(traveller) and not self._held_by(traveller)
            ]
            traveller = (free or waiting)[0]
            yield self._step(traveller, conflict=not free)

    def _step(self, traveller: _Traveller, conflict: bool) -> Step:
        hop = traveller.hops.popleft()
        application = traveller.application
        backup = _given(application.backup)
        new_line = traveller.road.line(hop.start) != traveller.road.line(hop.to)

        def concerns(action: Action) -> bool:
            if action.at is not None:
                return hop.start < action.at <= hop.to
            recent = action.since is None or hop.to >= action.since
            return recent and (action.every == "step" or new_line)

        every = [self.need(rule) for rule in traveller.requirements(hop.to)]
        present = {need.rule.choice for need in every if need.state != "absent"}
        needs = [
            need
            for need in every
            if need.state in ("unmet", "ambiguous")
            # What did not change was said at an earlier step.
            or hop.start < need.rule.at
            and not (need.state == "absent" and need.rule.choice in present - {None})
        ]
        actions = [action for action in application.actions if concerns(action)]
        self.position[traveller.index] = hop.to
        lines = f"{traveller.road.line(hop.start)}>{traveller.road.line(hop.to)}"
        name = f"{traveller.key}:{lines}"
        self.names[name] += 1
        return Step(
            id=name if self.names[name] == 1 else f"{name}-{self.names[name]}",
            service=traveller.index,
            start=hop.start,
            to=hop.to,
            new_tag=traveller.tag.moved_to(hop.to),
            new_line=new_line,
            reasons=list(hop.reasons),
            backup=backup,
            before=[action for action in actions if action.phase == "before"],
            upgrade=[action for action in actions if action.phase == "upgrade"],
            after=[action for action in actions if action.phase == "after"],
            needs=needs,
            conflict=conflict,
        )


def make_plan(
    services: Iterable[Service],
    applications: Mapping[str, Application],
    today: date,
    found: Mapping[str, Iterable[Version]] | None = None,
) -> Plan:
    """The plan for services whose images are all in applications.

    found: the releases that the worker saw, by application.
    """
    images = {
        image.name: application
        for application in applications.values()
        for image in application.images
    }
    travellers = []
    keys: Counter[str] = Counter()
    for index, service in enumerate(services):
        application = images[service.image]
        road = Road.of(application, (found or {}).get(application.id, ()))
        traveller = _Traveller(index, service, application, road)
        keys[traveller.key] += 1
        if keys[traveller.key] > 1:
            traveller.key += f"-{keys[traveller.key]}"
        travellers.append(traveller)

    def is_database(traveller: _Traveller) -> bool:
        return traveller.application.role == "database"

    # The applications choose first, the databases follow them.
    for traveller in sorted(travellers, key=is_database):
        if not traveller.moves:
            continue
        if asked := traveller.service.target:
            last = traveller.road.read[-1]
            traveller.go(min(asked, last), "asked")
        elif is_database(traveller):
            others = [t for t in travellers if not is_database(t)]
            traveller.go(
                *_database_target(traveller, others, len(travellers) == 1, today)
            )
        else:
            last = traveller.road.read[-1]
            traveller.go(max(last, _given(traveller.version)), "newest")
    steps = list(_Convoy(travellers).steps())
    return Plan(services=[t.destination() for t in travellers], steps=steps)
