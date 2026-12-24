# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The way from a version of one application to another, stop by stop.

Pure: it reads the rules and the known releases, and asks nothing to anyone. It never
invents a way: when no rule was read for a part of it, the route ends before that part.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cached_property

from vps_escales.rules import (
    Application,
    Constraint,
    Finish,
    Minimum,
    OnlyFrom,
    Sequence,
    Stops,
)
from vps_escales.versions import Version


@dataclass(frozen=True)
class Hop:
    """One upgrade. reasons are the rules that forbid to go further at once."""

    start: Version
    to: Version
    reasons: tuple[Constraint, ...] = ()


@dataclass(frozen=True)
class Road:
    """The releases of an application, and what may follow what."""

    application: Application
    # The newest version of each line, read by people or not.
    newest: tuple[Version, ...]
    avoided: frozenset[Version] = field(default=frozenset())

    @classmethod
    def of(cls, application: Application, found: Iterable[Version] = ()) -> "Road":
        """found: the releases that came after the ones of the file."""
        file = application.releases.latest if application.releases else []
        avoided = frozenset(
            version for rule in application.avoid for version in rule.versions
        )
        newest: dict[Version, Version] = {}
        for version in (*file, *found):
            line = version.line(application.line_size)
            if version not in avoided and version > newest.get(line, Version((-1,))):
                newest[line] = version
        return cls(application, tuple(newest[line] for line in sorted(newest)), avoided)

    def line(self, version: Version) -> Version:
        return version.line(self.application.line_size)

    @cached_property
    def read(self) -> tuple[Version, ...]:
        """The releases of the lines whose notes were read."""
        last = self.application.reviewed_to
        return tuple(v for v in self.newest if last and self.line(v) <= last)

    @cached_property
    def unread(self) -> tuple[Version, ...]:
        return tuple(version for version in self.newest if version not in self.read)

    def newest_of(self, version: Version) -> Version | None:
        """The newest version of the same line."""
        line = self.line(version)
        return next((v for v in self.newest if self.line(v) == line), None)

    def _follows(self, start: Version, to: Version, unit: str) -> bool:
        """Whether nothing was released between their lines, or their majors."""
        if unit == "major":
            majors = {version.major for version in self.newest}
            return not any(start.major < major < to.major for major in majors)
        return not any(
            self.line(start) < self.line(version) < self.line(to)
            for version in self.newest
        )

    def _is_newest(self, version: Version, unit: str) -> bool:
        if unit == "line":
            return version >= (self.newest_of(version) or version)
        # The ones of the major whose line nobody read do not count.
        same = [v for v in self.read or self.newest if v.major == version.major]
        return all(version >= other for other in same)

    def _breaks(self, rule: Constraint, start: Version, to: Version) -> bool:
        here, there = self.line(start), self.line(to)
        if isinstance(rule, Stops):
            return any(here < self.line(stop) < there for stop in rule.at)
        if isinstance(rule, Minimum):
            return start < rule.start and start < rule.to <= to
        if isinstance(rule, OnlyFrom):
            lines = {self.line(line) for line in rule.lines}
            return start < rule.to <= to and here not in lines
        if isinstance(rule, Finish):
            return start < rule.to <= to and not self._is_newest(start, "line")
        if isinstance(rule, Sequence):
            same = here == there if rule.unit == "line" else start.major == to.major
            if same or self._outside(rule, start, to):
                return False
            if not self._follows(start, to, rule.unit):
                return True
            return rule.finish and not self._is_newest(start, rule.unit)
        return False

    def _outside(self, rule: Sequence, start: Version, to: Version) -> bool:
        if rule.since is not None and to < rule.since:
            return True
        return rule.until is not None and start >= rule.until

    def broken(self, start: Version, to: Version) -> tuple[Constraint, ...]:
        """The rules that forbid to go from start to to at once."""
        return tuple(
            rule
            for rule in self.application.constraints
            if self._breaks(rule, start, to)
        )

    def hops(self, start: Version, target: Version) -> list[Hop] | None:
        """The fewest upgrades that respect every rule, None when there is no way."""
        # A rule may name a version that is not the newest of its line.
        named = {
            rule.start
            for rule in self.application.constraints
            if isinstance(rule, Minimum)
        }
        between = {v for v in {*self.newest, *named} if start < v < target}
        places = [start, *sorted(between), target]
        # How many upgrades are left from each place, from the last one back.
        left: dict[Version, int] = {target: 0}
        for place in reversed(places[:-1]):
            counts = [
                left[to]
                for to in places
                if to > place and to in left and not self.broken(place, to)
            ]
            if counts:
                left[place] = min(counts) + 1
        if start not in left:
            return None
        stops = [start]
        while stops[-1] != target:
            here = stops[-1]
            # As far as possible: what is old is left behind.
            stops.append(
                max(
                    to
                    for to in places
                    if to > here
                    and left.get(to) == left[here] - 1
                    and not self.broken(here, to)
                )
            )
        # A stop is there because its previous place does not lead to the next one.
        return [
            Hop(here, to, self.broken(here, after) if after != to else ())
            for here, to, after in zip(
                stops, stops[1:], [*stops[2:], target], strict=False
            )
        ]
