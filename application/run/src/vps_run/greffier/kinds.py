# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Tells the tags that are made to move from the ones of an exact version.

This is read in the name of the tag, by convention: only the owner of the action knows. So it
is not written in the log.
"""

import re
from collections.abc import Collection

LABELS = {
    *("latest", "stable", "main", "master", "nightly", "edge", "canary", "next"),
    *("beta", "alpha", "dev", "release", "current", "lts"),
}
VERSION = re.compile(r"(?:.*?[/@_-])?[vV]?(\d+(?:\.\d+)*)(?:[-+.](.+))?")


def kind_of(tag: str, tags: Collection[str]) -> str:
    """`floating` (v4, v4.2 when there is a v4.2.1, latest), `exact` (v4.2.1) or `other`."""
    if tag.lower() in LABELS:
        return "floating"
    version = VERSION.fullmatch(tag)
    if not version:
        return "other"
    numbers = version[1].count(".") + 1
    if numbers >= 3 or version[2]:
        return "exact"
    if numbers == 1:
        return "floating"
    # Some projects release v1.2, others move it at each v1.2.x.
    longer = f"{tag}."
    return "floating" if any(name.startswith(longer) for name in tags) else "exact"
