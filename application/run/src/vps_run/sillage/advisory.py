# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What is kept of an advisory of OSV: where it comes from, how bad it is, what fixes it.

OSV gathers databases that have their own licence
(https://google.github.io/osv.dev/data/). The text of an advisory is only kept when the
licence of its source is known and allows it. The others are shown by their identifier.
"""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from vps_run.sillage.cvss import base_score, rating
from vps_run.sillage.osv import is_identifier

MAX_SUMMARY = 300
MAX_ALIASES = 20
MAX_FIXES = 12


@dataclass(frozen=True)
class Source:
    name: str
    licence: str


# By what their identifiers start with. Checked on 2026-12-24.
SOURCES = {
    "GHSA": Source("GitHub Advisory Database", "CC-BY-4.0"),
    "PYSEC": Source("PyPI Advisory Database", "CC-BY-4.0"),
    "PSF": Source("Python Software Foundation Database", "CC-BY-4.0"),
    "GO": Source("Go Vulnerability Database", "CC-BY-4.0"),
    "RUSTSEC": Source("Rust Advisory Database", "CC0-1.0"),
    "HSEC": Source("Haskell Security Advisories", "CC0-1.0"),
    "RSEC": Source("RConsortium Advisory Database", "Apache-2.0"),
    "MAL": Source("OpenSSF Malicious Packages", "Apache-2.0"),
    "OSV": Source("OSS-Fuzz", "CC-BY-4.0"),
    "EEF": Source("Erlang Ecosystem Foundation CNA", "CC-BY-4.0"),
    "DRUPAL": Source("Drupal Advisory Database", "MIT"),
}
UNKNOWN = Source("OSV.dev", "")

# The names that OSV gives to the ecosystems, and the types of the package URLs.
_ECOSYSTEMS = {
    "crates.io": "cargo",
    "Packagist": "composer",
    "CRAN": "cran",
    "RubyGems": "gem",
    "Go": "golang",
    "Hackage": "hackage",
    "Hex": "hex",
    "Maven": "maven",
    "npm": "npm",
    "NuGet": "nuget",
    "Pub": "pub",
    "PyPI": "pypi",
    "SwiftURL": "swift",
}
_WORDS = {
    "critical": "critical",
    "high": "high",
    "moderate": "medium",
    "medium": "medium",
    "low": "low",
}


@dataclass(frozen=True)
class Advisory:
    identifier: str
    aliases: list[str]
    source: Source
    summary: str
    severity: str
    # Who says so: "source" for the word of the source, "cvss" when it is computed from its
    # vector, "malicious" for a package that is an attack, empty when nobody does.
    severity_origin: str
    score: float | None
    vector: str
    published: datetime | None
    # The versions that fix each package, by package_key.
    fixed: dict[str, list[str]] = field(default_factory=dict)


def package_key(ecosystem: str, package: str) -> str:
    """How a package is named in Advisory.fixed."""
    name = re.sub(r"[-_.]+", "-", package) if ecosystem == "pypi" else package
    return f"{ecosystem}/{name.lower()}"


def _text(value: object, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    line = " ".join(value[: limit * 4].split())
    line = "".join(character for character in line if character.isprintable())
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"


def _date(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        date = datetime.fromisoformat(value)
    except ValueError:
        return None
    return date if date.tzinfo else date.replace(tzinfo=UTC)


def _objects(value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _severity(
    record: dict[str, Any], prefix: str
) -> tuple[str, str, float | None, str]:
    """The severity, who says so, the score and the vector."""
    entries = _objects(record.get("severity"))
    for affected in _objects(record.get("affected")):
        entries += _objects(affected.get("severity"))
    vectors = [_text(entry.get("score"), 200) for entry in entries]
    vectors = [vector for vector in vectors if vector.startswith("CVSS:")]
    scores: dict[str, float] = {}
    for vector in vectors:
        score = base_score(vector)
        if score is not None:
            scores[vector] = score
    worst = max(scores, key=lambda item: scores[item], default="")
    best = scores.get(worst)
    shown = worst or (vectors[0] if vectors else "")
    if prefix == "MAL":
        return "critical", "malicious", best, shown
    specific = record.get("database_specific")
    word = specific.get("severity") if isinstance(specific, dict) else None
    if isinstance(word, str) and word.lower() in _WORDS:
        return _WORDS[word.lower()], "source", best, shown
    if best is not None:
        return rating(best), "cvss", best, shown
    return "unknown", "", None, shown


def _fixed(record: dict[str, Any]) -> dict[str, list[str]]:
    fixed: dict[str, list[str]] = {}
    for affected in _objects(record.get("affected")):
        package = affected.get("package")
        if not isinstance(package, dict):
            continue
        ecosystem = _ECOSYSTEMS.get(str(package.get("ecosystem")).partition(":")[0])
        name = _text(package.get("name"), 200)
        if not ecosystem or not name:
            continue
        versions = fixed.setdefault(package_key(ecosystem, name), [])
        for span in _objects(affected.get("ranges")):
            if span.get("type") == "GIT":
                continue
            for event in _objects(span.get("events")):
                version = _text(event.get("fixed"), 60)
                if version and version not in versions and len(versions) < MAX_FIXES:
                    versions.append(version)
    return {name: versions for name, versions in fixed.items() if versions}


def read_advisory(record: dict[str, Any]) -> Advisory | None:
    """What is kept of a record of OSV, nothing when it has no valid identifier."""
    identifier = record.get("id")
    if not isinstance(identifier, str) or not is_identifier(identifier):
        return None
    prefix = identifier.partition("-")[0]
    source = SOURCES.get(prefix, UNKNOWN)
    listed = record.get("aliases")
    aliases = {
        alias
        for alias in (listed if isinstance(listed, list) else [])
        if is_identifier(alias)
    }
    summary = ""
    if source is not UNKNOWN:
        summary = _text(record.get("summary") or record.get("details"), MAX_SUMMARY)
    severity, origin, score, vector = _severity(record, prefix)
    return Advisory(
        identifier=identifier,
        aliases=sorted(aliases)[:MAX_ALIASES],
        source=source,
        summary=summary,
        severity=severity,
        severity_origin=origin,
        score=score,
        vector=vector,
        published=_date(record.get("published")),
        fixed=_fixed(record),
    )
