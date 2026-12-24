# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Reads the components of a CycloneDX or SPDX file, which is never trusted.

Only the names, the versions and the package URLs are kept. Nothing of the file is ever
fetched, run, or used as a path.
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, NoReturn

from vps_api.sillage.purl import COVERED, Purl

MAX_BYTES = 5 * 1024 * 1024
MAX_COMPONENTS = 5000
MAX_TEXT = 200


class SbomError(ValueError):
    """The file is refused; code tells the interface why."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class Reason(StrEnum):
    """Why a component is not checked."""

    NO_PURL = "no_purl"
    NO_VERSION = "no_version"
    NOT_COVERED = "not_covered"
    PRIVATE = "private"


@dataclass(frozen=True)
class Component:
    package: str
    version: str
    ecosystem: str
    purl: str


@dataclass(frozen=True)
class Skipped:
    name: str
    version: str
    reason: Reason


@dataclass
class Sbom:
    format: str
    components: list[Component] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)


def clean(value: object, limit: int = MAX_TEXT) -> str:
    """A text of the file, without the characters that a database or a page dislikes."""
    if not isinstance(value, str):
        return ""
    kept = (character for character in value[: limit * 2] if character.isprintable())
    return "".join(kept).strip()[:limit]


def _refuse_constant(name: str) -> NoReturn:
    raise ValueError(f"{name} is not JSON")


def _load(content: bytes) -> dict[str, Any]:
    if len(content) > MAX_BYTES:
        raise SbomError("too_large", f"the file is larger than {MAX_BYTES} bytes")
    try:
        document = json.loads(content, parse_constant=_refuse_constant)
    except RecursionError as error:
        raise SbomError("invalid_json", "the file is nested too deeply") from error
    except ValueError as error:
        raise SbomError("invalid_json", "the file is not valid JSON") from error
    if not isinstance(document, dict):
        raise SbomError("unknown_format", "the file is not a JSON object")
    return document


def _objects(value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _cyclonedx(document: dict[str, Any]) -> Iterator[tuple[str, str, str]]:
    """The components, and the ones that they contain."""
    pending = _objects(document.get("components"))
    while pending:
        component = pending.pop()
        pending.extend(_objects(component.get("components")))
        # "excluded" ones, such as test tools, are not in what is shipped.
        if component.get("scope") == "excluded" or component.get("type") == "file":
            continue
        name = "/".join(
            part for key in ("group", "name") if (part := clean(component.get(key)))
        )
        purl = component.get("purl")
        yield (
            name,
            clean(component.get("version")),
            purl if isinstance(purl, str) else "",
        )


def _spdx(document: dict[str, Any]) -> Iterator[tuple[str, str, str]]:
    """The packages, but the product that the file describes."""
    listed = document.get("documentDescribes")
    described = {
        item
        for item in (listed if isinstance(listed, list) else [])
        if isinstance(item, str)
    }
    for relation in _objects(document.get("relationships")):
        related = relation.get("relatedSpdxElement")
        if relation.get("relationshipType") == "DESCRIBES" and isinstance(related, str):
            described.add(related)
    for package in _objects(document.get("packages")):
        purl = ""
        for reference in _objects(package.get("externalRefs")):
            locator = reference.get("referenceLocator")
            if reference.get("referenceType") == "purl" and isinstance(locator, str):
                purl = locator
        if package.get("SPDXID") in described and not purl:
            continue
        yield clean(package.get("name")), clean(package.get("versionInfo")), purl


def read_sbom(content: bytes, private_prefixes: tuple[str, ...] = ()) -> Sbom:
    """The components of a file, sorted, each one once.

    The packages whose name starts with one of private_prefixes are kept aside: their name
    must not reach another service.
    """
    document = _load(content)
    if document.get("bomFormat") == "CycloneDX":
        sbom = Sbom(f"CycloneDX {clean(document.get('specVersion'), 10)}".strip())
        entries = _cyclonedx(document)
    elif str(document.get("spdxVersion", "")).startswith("SPDX-2."):
        sbom = Sbom(clean(document["spdxVersion"], 20).replace("-", " "))
        entries = _spdx(document)
    else:
        raise SbomError(
            "unknown_format", "the file is neither CycloneDX JSON nor SPDX 2 JSON"
        )

    private = tuple(prefix.lower() for prefix in private_prefixes if prefix)
    components: dict[str, Component] = {}
    skipped: dict[Skipped, None] = {}
    count = 0
    for name, version, text in entries:
        count += 1
        if count > MAX_COMPONENTS:
            raise SbomError(
                "too_many", f"the file has more than {MAX_COMPONENTS} components"
            )
        purl = Purl.parse(text) if text else None
        reason = None
        if private and (purl.package if purl else name).lower().startswith(private):
            reason = Reason.PRIVATE
        elif purl is None:
            reason = Reason.NO_PURL
        elif purl.type not in COVERED:
            reason = Reason.NOT_COVERED
        elif not purl.version:
            # Without a version, OSV would answer with every vulnerability of the package.
            reason = Reason.NO_VERSION
        if reason or purl is None:
            shown = purl.package if purl else name
            shown_version = version or (purl.version if purl else "")
            skipped[
                Skipped(
                    shown[:MAX_TEXT] or "?", shown_version, reason or Reason.NO_PURL
                )
            ] = None
            continue
        components[str(purl)] = Component(
            purl.package, purl.version, purl.type, str(purl)
        )
    if not components and not skipped:
        raise SbomError("empty", "the file lists no component")
    sbom.components = [components[key] for key in sorted(components)]
    sbom.skipped = sorted(skipped, key=lambda item: (item.reason, item.name.lower()))
    return sbom
