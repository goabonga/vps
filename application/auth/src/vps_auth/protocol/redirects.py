# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The addresses where a browser is sent back."""

import re
from collections.abc import Collection, Mapping
from urllib.parse import quote, urlencode, urlsplit

LOOPBACK = {"localhost", "127.0.0.1"}
# RFC 3986: what an address is written with. No space, control character nor backslash, that
# two programs read in two ways.
WRITTEN = re.compile(r"[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+")


def check_registered(uri: str) -> str:
    """An address that a client may declare.

    RFC 6749, 3.1.2: absolute and without a fragment. RFC 9700, 2.1: no pattern. HTTPS,
    unless it stays on this machine, for development.
    """
    try:
        parts = urlsplit(uri)
        host, _ = parts.hostname, parts.port
    except ValueError as error:
        raise ValueError(f"{uri!r} is not an address") from error
    if not WRITTEN.fullmatch(uri) or not host or parts.username is not None:
        raise ValueError(f"{uri!r} is not an absolute address")
    if parts.scheme != "https" and not (parts.scheme == "http" and host in LOOPBACK):
        raise ValueError(f"{uri!r} must start with https://")
    if "#" in uri or "*" in uri:
        raise ValueError(f"{uri!r} must be one exact address")
    return uri


def is_registered(uri: str, registered: Collection[str]) -> bool:
    """RFC 9700, 4.1.3: exact comparison, character by character. Nothing is normalised."""
    return uri in registered


def add_parameters(uri: str, parameters: Mapping[str, str]) -> str:
    """The address with more parameters, its own query being kept (RFC 6749, 3.1.2)."""
    separator = "&" if "?" in uri else "?"
    return f"{uri}{separator}{urlencode(parameters, quote_via=quote)}"


def origin(uri: str) -> str:
    parts = urlsplit(uri)
    return f"{parts.scheme}://{parts.netloc}"
