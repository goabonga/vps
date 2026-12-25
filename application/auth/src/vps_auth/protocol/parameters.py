# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Reads the parameters of a request."""

from collections.abc import Iterable
from urllib.parse import parse_qsl

from vps_auth.protocol.errors import ProtocolError

# What a request may hold in all, and how many parameters.
LONGEST = 8192
MOST = 40


def read(pairs: Iterable[tuple[str, str]], most: int = MOST) -> dict[str, str]:
    """The parameters, each given once.

    RFC 6749, 3.1 and 3.2: one without a value is as if it was absent, and one that is
    repeated is an error. The unknown ones are ignored by who reads the result.
    """
    found: dict[str, str] = {}
    seen: set[str] = set()
    for name, value in pairs:
        if name in seen:
            raise ProtocolError("invalid_request", "a parameter is repeated")
        seen.add(name)
        if len(seen) > most:
            raise ProtocolError("invalid_request", "too many parameters")
        if "\x00" in name or "\x00" in value:
            raise ProtocolError("invalid_request", "a parameter holds a null character")
        if value:
            found[name] = value
    return found


def decode(content: str, most: int = MOST) -> dict[str, str]:
    """The parameters of a query, or of a body in application/x-www-form-urlencoded."""
    if len(content) > LONGEST:
        raise ProtocolError("invalid_request", "the request is too long")
    try:
        pairs = parse_qsl(content, keep_blank_values=True, errors="strict")
    except ValueError as error:
        raise ProtocolError("invalid_request", "the request cannot be read") from error
    return read(pairs, most)
