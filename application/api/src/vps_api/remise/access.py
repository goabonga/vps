# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The secrets of the links. There are no accounts.

A secret holds 256 bits: its hash needs no salt, and nobody can guess it. It travels in the
Authorization header, and is never written anywhere.
"""

import hashlib
import secrets

# So that the tools that look for leaked secrets, and people, know what they see.
KEY = "remise_key_"


def new_key() -> str:
    return KEY + secrets.token_urlsafe(32)


def hash_of(secret: str) -> bytes:
    return hashlib.sha256(secret.encode()).digest()


def bearer(header: str | None, prefix: str) -> str | None:
    """The secret of an Authorization header, when it can be one of ours."""
    scheme, _, secret = (header or "").partition(" ")
    secret = secret.strip()
    if scheme.lower() != "bearer" or len(secret) > 100 or not secret.isascii():
        return None
    return secret if secret.startswith(prefix) else None
