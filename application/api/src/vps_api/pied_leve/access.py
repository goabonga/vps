# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The secrets of the links. There are no accounts.

The coordinator has 256 random bits, shown once. The secret of a volunteer is computed from them
and from the volunteer: the coordinator can always find it again, nobody can go back from it, and
the database only keeps the hash of both.
"""

import hashlib
import hmac
import secrets
from uuid import UUID

# So that people, and the tools that look for leaked secrets, know what they see.
COORDINATOR = "piedleve_coordinator_"
VOLUNTEER = "piedleve_volunteer_"


def new_secret() -> str:
    return COORDINATOR + secrets.token_urlsafe(32)


def secret_of(volunteer: UUID, coordinator: str) -> str:
    code = hmac.new(coordinator.encode(), volunteer.bytes, hashlib.sha256)
    return VOLUNTEER + code.hexdigest()


def hash_of(secret: str) -> bytes:
    """The secret cannot be guessed, so its hash needs no salt."""
    return hashlib.sha256(secret.encode()).digest()


def bearer(header: str | None, prefix: str) -> str | None:
    """The secret of an Authorization header, when it can be one of ours."""
    scheme, _, secret = (header or "").partition(" ")
    secret = secret.strip()
    if scheme.lower() != "bearer" or len(secret) > 100 or not secret.isascii():
        return None
    return secret if secret.startswith(prefix) else None
