# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Versions, and what the tag of an image says of them."""

import re
from dataclasses import dataclass
from functools import total_ordering
from itertools import zip_longest
from typing import Self

NUMBERS = re.compile(r"\d{1,8}(?:\.\d{1,8}){0,3}")
TAG = re.compile(
    r"(?P<prefix>v?)(?P<version>\d{1,8}(?:\.\d{1,8}){0,3})(?P<suffix>(?:[-+].*)?)"
)
PRERELEASE = re.compile(
    r"[-+.]?(?:alpha|beta|rc|dev|preview|pre|nightly|next)(?![a-z])"
)


@total_ordering
@dataclass(frozen=True)
class Version:
    """Numbers, compared one by one: 9.10 comes after 9.9, and 3.0 is 3."""

    parts: tuple[int, ...]

    @classmethod
    def parse(cls, text: str) -> Self:
        if not NUMBERS.fullmatch(text):
            raise ValueError(f"{text!r} is not a version such as 1.2.3")
        return cls(tuple(int(part) for part in text.split(".")))

    def __str__(self) -> str:
        return ".".join(map(str, self.parts))

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Version) and self._key() == other._key()

    def __lt__(self, other: "Version") -> bool:
        pairs = zip_longest(self.parts, other.parts, fillvalue=0)
        return next((left < right for left, right in pairs if left != right), False)

    def __hash__(self) -> int:
        return hash(self._key())

    def _key(self) -> tuple[int, ...]:
        parts = list(self.parts)
        while len(parts) > 1 and parts[-1] == 0:
            parts.pop()
        return tuple(parts)

    @property
    def major(self) -> int:
        return self.parts[0]

    def line(self, size: int) -> "Version":
        """The release line: its first numbers, 18.2 for 18.2.8 when size is 2."""
        return Version((*self.parts, *(0,) * size)[:size])


@dataclass(frozen=True)
class Tag:
    """The tag of an image. It has no version when it moves (latest) or is unusual."""

    text: str
    version: Version | None = None
    prefix: str = ""
    suffix: str = ""
    prerelease: bool = False

    def moved_to(self, version: Version) -> str | None:
        """The same tag for another version: as precise, with the same variant."""
        if self.version is None or self.prerelease:
            return None
        if f"{self.prefix}{self.version}{self.suffix}" != self.text:
            # What else it says would be wrong for another version.
            return None
        size = len(self.version.parts)
        if size > len(version.parts):
            return None
        return f"{self.prefix}{Version(version.parts[:size])}{self.suffix}"


def read_tag(text: str, pattern: str | None = None) -> Tag:
    """Reads a tag, such as v4.0.1 or 29.0.4-fpm-alpine.

    An image with tags of its own gives a pattern, whose groups are prefix, version and
    suffix.
    """
    found = re.fullmatch(pattern, text) if pattern else TAG.fullmatch(text)
    if not found:
        return Tag(text)
    groups = found.groupdict(default="")
    suffix = groups.get("suffix", "")
    return Tag(
        text=text,
        version=Version.parse(groups["version"]),
        prefix=groups.get("prefix", ""),
        suffix=suffix,
        prerelease=bool(PRERELEASE.match(suffix)),
    )
