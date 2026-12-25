# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Package URLs (https://github.com/package-url/purl-spec), as far as OSV needs them."""

import re
from dataclasses import dataclass
from typing import Self
from urllib.parse import quote, unquote

# The types that OSV finds by their package URL alone. It answers "nothing known" for the
# others, which would read as "nothing wrong". The packages of the systems (deb, rpm, apk)
# are left out: their answer depends on the release of the distribution.
COVERED = frozenset(
    [
        "cargo",
        "composer",
        "cran",
        "gem",
        "golang",
        "hackage",
        "hex",
        "maven",
        "npm",
        "nuget",
        "pub",
        "pypi",
        "swift",
    ]
)
MAX_LENGTH = 512

_TYPE = re.compile(r"[a-z][a-z0-9.+-]*")
# Neither a space nor a control character: OSV refuses a whole batch for one bad query.
_TEXT = re.compile(r"[!-~]+")
_LOWERCASE = frozenset({"composer", "hex", "pypi", "swift"})


@dataclass(frozen=True)
class Purl:
    """A package in one version, without the qualifiers, which OSV does not need."""

    type: str
    namespace: str
    name: str
    version: str

    @classmethod
    def parse(cls, text: str) -> Self | None:
        """The package of a package URL, nothing when it is not a valid one."""
        if len(text) > MAX_LENGTH or not text.lower().startswith("pkg:"):
            return None
        rest = text[4:].lstrip("/").partition("#")[0].partition("?")[0]
        kind, _, path = rest.partition("/")
        kind = kind.lower()
        # The version is in the last segment: the @ of a npm scope, in the first one, may not
        # be encoded.
        folder, _, last = path.rstrip("/").rpartition("/")
        name, _, version = last.partition("@")
        namespace = "/".join(unquote(part) for part in folder.split("/") if part)
        name, version = unquote(name), unquote(version)
        if not _TYPE.fullmatch(kind) or not name:
            return None
        if any(not _TEXT.fullmatch(part) for part in (namespace, version) if part):
            return None
        if not _TEXT.fullmatch(name):
            return None
        if kind in _LOWERCASE:
            namespace, name = namespace.lower(), name.lower()
        if kind == "pypi":
            name = re.sub(r"[-_.]+", "-", name)
        return cls(kind, namespace, name, version)

    @property
    def package(self) -> str:
        """The name that the developers of its ecosystem use."""
        if not self.namespace:
            return self.name
        separator = ":" if self.type == "maven" else "/"
        return f"{self.namespace}{separator}{self.name}"

    def __str__(self) -> str:
        parts = [part for part in (*self.namespace.split("/"), self.name) if part]
        path = "/".join(quote(part, safe="") for part in parts)
        version = f"@{quote(self.version, safe='')}" if self.version else ""
        return f"pkg:{self.type}/{path}{version}"
