# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the advisories mean for a version: one line for each vulnerability.

The same vulnerability has several names: the ones of GitHub, of PyPI, a CVE... The
advisories that name each other are one vulnerability.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime

SEVERITIES = ("critical", "high", "medium", "low", "none", "unknown")
# What the vendor settled: the others are still open.
SETTLED = frozenset({"not_affected", "fixed"})
_ORIGINS = ("malicious", "source", "cvss", "")


@dataclass(frozen=True)
class Known:
    """An advisory, as it is kept."""

    id: str
    aliases: Sequence[str]
    source: str
    licence: str
    summary: str
    severity: str
    severity_origin: str
    score: float | None
    vector: str
    published: datetime | None
    fixed: dict[str, list[str]]
    previous_severity: str | None
    severity_changed_at: datetime | None


@dataclass
class Vulnerability:
    key: str
    # Every name, the ones of the advisories first.
    identifiers: list[str]
    advisories: list[Known]
    # The advisory that gives the severity.
    rated: Known
    # The advisory that gives the text.
    told: Known

    @property
    def severity(self) -> str:
        return self.rated.severity

    @property
    def published(self) -> datetime | None:
        return min(
            (one.published for one in self.advisories if one.published), default=None
        )


def _rank(advisory: Known) -> tuple[int, int, str]:
    """The severity that a source gives comes before the ones that are computed."""
    origin = _ORIGINS.index(advisory.severity_origin)
    return origin, SEVERITIES.index(advisory.severity), advisory.id


def _name_rank(identifier: str) -> tuple[int, str]:
    prefixes = ("CVE-", "GHSA-")
    for rank, prefix in enumerate(prefixes):
        if identifier.startswith(prefix):
            return rank, identifier
    return len(prefixes), identifier


def merge(advisories: Iterable[Known]) -> dict[str, Vulnerability]:
    """The vulnerability of each advisory, by the identifier of the advisory."""
    parents: dict[str, str] = {}

    def root(name: str) -> str:
        parents.setdefault(name, name)
        while parents[name] != name:
            parents[name] = parents[parents[name]]
            name = parents[name]
        return name

    known = sorted(advisories, key=lambda one: one.id)
    for advisory in known:
        for alias in advisory.aliases:
            parents[root(alias)] = root(advisory.id)
    groups: dict[str, list[Known]] = {}
    for advisory in known:
        groups.setdefault(root(advisory.id), []).append(advisory)

    vulnerabilities = {}
    for group in groups.values():
        own = {advisory.id for advisory in group}
        others = {alias for advisory in group for alias in advisory.aliases} - own
        names = sorted(own, key=_name_rank) + sorted(others, key=_name_rank)
        rated = min(group, key=_rank)
        told = min(group, key=lambda one: (not one.summary, _rank(one)))
        vulnerability = Vulnerability(
            min(names, key=_name_rank), names, group, rated, told
        )
        for advisory in group:
            vulnerabilities[advisory.id] = vulnerability
    return vulnerabilities


@dataclass(frozen=True)
class Affected:
    """A component that a vulnerability touches."""

    id: int
    ecosystem: str
    package: str
    version: str


@dataclass(frozen=True)
class Found:
    """An advisory about a component of a version."""

    component: Affected
    advisory: str
    found_at: datetime
    gone_at: datetime | None = None


@dataclass(frozen=True)
class Choice:
    """A decision of the vendor."""

    id: int
    vulnerability: str
    status: str
    justification: str
    detail: str
    fixed_in: str
    author: str
    created_at: datetime


@dataclass
class Finding:
    """A vulnerability in a version."""

    vulnerability: Vulnerability
    components: list[Affected]
    found_at: datetime
    # When OSV withdrew it.
    gone_at: datetime | None
    # The decisions, the last one first.
    history: list[Choice] = field(default_factory=list)

    @property
    def status(self) -> str:
        return self.history[0].status if self.history else "undecided"

    @property
    def is_open(self) -> bool:
        return self.gone_at is None and self.status not in SETTLED

    def fixes(self, component: Affected) -> list[str]:
        """The versions of a component that fix it, as the advisories tell."""
        key = f"{component.ecosystem}/{component.package.lower()}"
        fixed: dict[str, None] = {}
        for advisory in self.vulnerability.advisories:
            fixed.update(dict.fromkeys(advisory.fixed.get(key, ())))
        return list(fixed)


def find(
    found: Iterable[Found],
    vulnerabilities: dict[str, Vulnerability],
    choices: Iterable[Choice],
) -> list[Finding]:
    """The vulnerabilities of a version, the worst ones first."""
    groups: dict[str, list[Found]] = {}
    for item in found:
        groups.setdefault(vulnerabilities[item.advisory].key, []).append(item)
    # A vulnerability may get a CVE after a decision was taken on its first name.
    by_name: dict[str, list[Choice]] = {}
    for choice in sorted(choices, key=lambda one: one.id, reverse=True):
        by_name.setdefault(choice.vulnerability, []).append(choice)

    findings = []
    for items in groups.values():
        vulnerability = vulnerabilities[items[0].advisory]
        active = [item for item in items if item.gone_at is None]
        gone = [item.gone_at for item in items if item.gone_at]
        shown = active or items
        components = {item.component.id: item.component for item in shown}
        history = [
            choice
            for name in vulnerability.identifiers
            for choice in by_name.get(name, ())
        ]
        findings.append(
            Finding(
                vulnerability,
                sorted(components.values(), key=lambda one: (one.package, one.version)),
                min(item.found_at for item in shown),
                None if active else max(gone),
                sorted(history, key=lambda one: one.id, reverse=True),
            )
        )
    return sorted(
        findings,
        key=lambda one: (
            SEVERITIES.index(one.vulnerability.severity),
            -(one.vulnerability.rated.score or 0),
            one.vulnerability.key,
        ),
    )
