# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The secrets of the links and of the pipelines. There are no accounts.

A secret holds 256 random bits, so its hash needs no salt. It is shown once, travels in the
Authorization header, and only its hash is kept.
"""

import hashlib
import secrets

# So that people, and the tools that look for leaked secrets, know what they see.
LINK = "accroc_link_"
PIPELINE = "accroc_push_"


def new_secret(prefix: str) -> str:
    return prefix + secrets.token_urlsafe(32)


def hash_of(secret: str) -> bytes:
    return hashlib.sha256(secret.encode()).digest()


def bearer(header: str | None, prefix: str) -> bytes | None:
    """The hash of the secret of an Authorization header, when it can be one of ours."""
    scheme, _, secret = (header or "").partition(" ")
    secret = secret.strip()
    if scheme.lower() != "bearer" or len(secret) > 100 or not secret.isascii():
        return None
    return hash_of(secret) if secret.startswith(prefix) else None
