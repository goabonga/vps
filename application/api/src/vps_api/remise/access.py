# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The secrets of the links and of the QR codes. There are no accounts.

A secret holds 256 bits: its hash needs no salt, and nobody can guess it. It travels in the
Authorization header, and is never written anywhere.
"""

import hashlib
import hmac
import secrets
from base64 import urlsafe_b64encode
from uuid import UUID

# So that the tools that look for leaked secrets, and people, know what they see.
KEY = "remise_key_"
CRATE = "remise_crate_"


def new_key() -> str:
    return KEY + secrets.token_urlsafe(32)


def tag_of(key: str, crate: UUID) -> str:
    """The secret of the QR code of a crate.

    It comes from the key of the shed, which the database does not have: a label can be printed
    again without keeping its secret. It does not say anything of the key.
    """
    digest = hmac.digest(key.encode(), b"crate:" + crate.bytes, "sha256")
    return CRATE + urlsafe_b64encode(digest).decode().rstrip("=")


def hash_of(secret: str) -> bytes:
    return hashlib.sha256(secret.encode()).digest()


def bearer(header: str | None, prefix: str) -> str | None:
    """The secret of an Authorization header, when it can be one of ours."""
    scheme, _, secret = (header or "").partition(" ")
    secret = secret.strip()
    if scheme.lower() != "bearer" or len(secret) > 100 or not secret.isascii():
        return None
    return secret if secret.startswith(prefix) else None
