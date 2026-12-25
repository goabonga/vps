# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The secrets of the links. There are no accounts.

A secret holds 256 random bits: its hash needs no salt, and nobody can guess it. It is shown
once, travels in the Authorization header, and is never written anywhere.
"""

import hashlib
import re
import secrets
from typing import Literal

# owner does everything, reader only looks, sender only sends reports.
Role = Literal["owner", "reader", "sender"]

SECRET = re.compile(r"reprise_(?:owner|reader|sender)_[A-Za-z0-9_-]{43}")


def new_secret(role: Role) -> str:
    """The prefix tells people, and the tools that look for leaked secrets, what it is."""
    return f"reprise_{role}_{secrets.token_urlsafe(32)}"


def hash_of(secret: str) -> bytes:
    return hashlib.sha256(secret.encode()).digest()


def bearer(header: str | None) -> bytes | None:
    """The hash of the secret of an Authorization header, when it can be one of ours."""
    scheme, _, secret = (header or "").partition(" ")
    if scheme.lower() != "bearer" or not SECRET.fullmatch(secret):
        return None
    return hash_of(secret)
