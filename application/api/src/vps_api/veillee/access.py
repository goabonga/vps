# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The secrets of the private links. There are no accounts.

A secret holds 256 random bits: its hash needs no salt, and nobody can guess it. It is shown
once, travels in the Authorization header, and is never written anywhere.
"""

import hashlib
import secrets

# So that people, and the tools that look for leaked secrets, know what they see.
PREFIX = "veillee_"


def new_secret() -> str:
    return PREFIX + secrets.token_urlsafe(32)


def hash_of(secret: str) -> bytes:
    return hashlib.sha256(secret.encode()).digest()


def bearer(header: str | None) -> bytes | None:
    """The hash of the secret of an Authorization header, when it can be one of ours."""
    scheme, _, secret = (header or "").partition(" ")
    secret = secret.strip()
    if scheme.lower() != "bearer" or not secret.startswith(PREFIX) or len(secret) > 80:
        return None
    return hash_of(secret)
