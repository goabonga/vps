# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Encrypts what the database must not show: private keys and secrets of authenticators."""

import base64
import hashlib
import hmac
import secrets
from collections.abc import Sequence
from typing import Self

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NONCE = 12


class Unreadable(Exception):
    """What was encrypted was damaged, moved, or its key is gone."""


class Vault:
    """AES-256-GCM. The first key encrypts, the others still read what they encrypted."""

    def __init__(self, keys: Sequence[bytes]) -> None:
        if not keys or any(len(key) != 32 for key in keys):
            raise ValueError("a key of encryption has 32 bytes")
        self.keys = [AESGCM(key) for key in keys]
        # Not the same key for two uses.
        self.macs = [hmac.digest(key, b"vps-auth mac", "sha256") for key in keys]

    @classmethod
    def read(cls, text: str) -> Self:
        """One key in base64 on each line, the newest first."""
        try:
            keys = [base64.b64decode(line, validate=True) for line in text.split()]
        except ValueError as error:
            raise ValueError("a key of encryption is in base64") from error
        return cls(keys)

    def seal(self, content: bytes, context: str) -> bytes:
        """context says what it is and whose: the content does not open anywhere else."""
        nonce = secrets.token_bytes(NONCE)
        return nonce + self.keys[0].encrypt(nonce, content, context.encode())

    def open(self, sealed: bytes, context: str) -> bytes:
        for key in self.keys:
            try:
                return key.decrypt(sealed[:NONCE], sealed[NONCE:], context.encode())
            except (InvalidTag, ValueError):
                continue
        raise Unreadable(context)

    def mac(self, content: str) -> str:
        """For a secret that a person types: too short for a hash that anybody can compute."""
        return hmac.new(self.macs[0], content.encode(), hashlib.sha256).hexdigest()

    def all_macs(self, content: str) -> list[str]:
        """With the previous keys too, for what was kept before the last one."""
        return [
            hmac.new(key, content.encode(), hashlib.sha256).hexdigest()
            for key in self.macs
        ]
