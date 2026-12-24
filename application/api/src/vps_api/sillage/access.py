# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The secrets of the links and of the pipelines. There are no accounts.

A secret holds 256 random bits: its hash needs no salt, and nobody can guess it. It is only
shown once, travels in the Authorization header, and is never written anywhere.
"""

import hashlib
import secrets

# So that the tools that look for leaked secrets, and people, know what they see.
LINK = "sillage_key_"
PIPELINE = "sillage_push_"


def new_secret(prefix: str) -> str:
    return prefix + secrets.token_urlsafe(32)


def hash_of(secret: str) -> bytes:
    return hashlib.sha256(secret.encode()).digest()


def bearer(header: str | None, *prefixes: str) -> bytes | None:
    """The hash of the secret of an Authorization header, when it can be one of ours."""
    scheme, _, secret = (header or "").partition(" ")
    secret = secret.strip()
    if scheme.lower() != "bearer" or len(secret) > 100:
        return None
    return hash_of(secret) if secret.startswith(prefixes) else None
