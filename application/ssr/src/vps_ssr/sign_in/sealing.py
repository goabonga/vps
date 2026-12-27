# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What is kept out of this server, in Redis and in the browser, is encrypted here."""

import base64
import hashlib
import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from vps_ssr.sign_in import Invalid, Unavailable

KEY, SALT, NONCE = 32, 16, 12


def digest(text: str) -> str:
    """The name of something in Redis: who reads it does not learn the thing itself."""
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


@dataclass(frozen=True)
class Sealer:
    """AES-256-GCM. The first key encrypts, the others still read what they encrypted.

    Each content has a key of its own, derived from ours, from what it is for, and from what it
    belongs to. That last part is not kept with it: without the identifier of a session, that
    only its browser has, not even our key opens what it holds.
    """

    keys: Sequence[bytes]

    @classmethod
    def read(cls, path: Path) -> Self:
        """One key of 32 bytes in base64 on each line, the newest first."""
        try:
            text = path.read_text()
            keys = [base64.b64decode(line, validate=True) for line in text.split()]
        except (OSError, ValueError) as error:
            raise Unavailable("the key of the sessions cannot be read") from error
        if not keys or any(len(key) != KEY for key in keys):
            raise Unavailable("the key of the sessions has 32 bytes in base64")
        return cls(keys)

    @staticmethod
    def derived(key: bytes, salt: bytes, use: str, owner: str) -> AESGCM:
        info = f"vps-ssr {use}\0{owner}".encode()
        return AESGCM(HKDF(SHA256(), KEY, salt, info).derive(key))

    def seal(self, content: bytes, use: str, owner: str = "") -> bytes:
        salt, nonce = secrets.token_bytes(SALT), secrets.token_bytes(NONCE)
        key = self.derived(self.keys[0], salt, use, owner)
        return salt + nonce + key.encrypt(nonce, content, use.encode())

    def open(self, sealed: bytes, use: str, owner: str = "") -> bytes:
        salt, nonce = sealed[:SALT], sealed[SALT : SALT + NONCE]
        for one in self.keys:
            try:
                key = self.derived(one, salt, use, owner)
                return key.decrypt(nonce, sealed[SALT + NONCE :], use.encode())
            except (InvalidTag, ValueError):
                continue
        raise Invalid(f"the {use} was changed, moved, or its key is gone")
