# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Signs the heads of the log: https://c2sp.org/tlog-checkpoint, in a signed note.

The key is written as the ones of golang.org/x/mod/sumdb/note, and holds the name of the log.
To make one, and the public one that goes with it:

    python -m vps_run.greffier.note example.com/greffier
"""

import re
import sys
from base64 import b64decode, b64encode
from binascii import Error
from collections.abc import Mapping
from functools import cache
from hashlib import sha256
from typing import Self

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ED25519 = b"\x01"
PREFIX = "PRIVATE+KEY+"
TEMPORARY_NAME = "greffier.invalid/temporary"


class SigningKey:
    """An Ed25519 key and the name of the log that it signs."""

    def __init__(self, name: str, seed: bytes, temporary: bool = False) -> None:
        if not re.fullmatch(r"[^\s+]+", name):
            raise ValueError("the name of a log has neither a space nor a +")
        self.name = name
        self.temporary = temporary
        self.private = Ed25519PrivateKey.from_private_bytes(seed)
        self.public = ED25519 + self.private.public_key().public_bytes_raw()
        self.id = sha256(f"{name}\n".encode() + self.public).digest()[:4]

    @classmethod
    def generate(cls, name: str, temporary: bool = False) -> Self:
        return cls(name, Ed25519PrivateKey.generate().private_bytes_raw(), temporary)

    @classmethod
    def parse(cls, text: str) -> Self:
        """Reads a private key. An error never shows it."""
        try:
            name, id_, key = text.strip().removeprefix(PREFIX).split("+", 2)
            secret = b64decode(key, validate=True)
            if not text.startswith(PREFIX) or secret[:1] != ED25519:
                raise ValueError
            parsed = cls(name, secret[1:])
        except (ValueError, Error):
            raise ValueError("this is not a private key of a signed note") from None
        if parsed.id.hex() != id_:
            raise ValueError("this private key was changed: its number is wrong")
        return parsed

    @property
    def verifier(self) -> str:
        """The public key."""
        return f"{self.name}+{self.id.hex()}+{b64encode(self.public).decode()}"

    @property
    def secret(self) -> str:
        key = b64encode(ED25519 + self.private.private_bytes_raw()).decode()
        return f"{PREFIX}{self.name}+{self.id.hex()}+{key}"

    def checkpoint(self, size: int, root: bytes) -> str:
        """The signed head of a log of this size."""
        text = f"{self.name}\n{size}\n{b64encode(root).decode()}\n"
        signature = b64encode(self.id + self.private.sign(text.encode())).decode()
        return f"{text}\n— {self.name} {signature}\n"


@cache
def temporary_key() -> SigningKey:
    """A key of this process, for development: nobody can check what it signs later."""
    return SigningKey.generate(TEMPORARY_NAME, temporary=True)


def signing_key(environment: Mapping[str, str]) -> SigningKey:
    """The key of GREFFIER_SIGNING_KEY, or one that is thrown away."""
    text = environment.get("GREFFIER_SIGNING_KEY")
    return SigningKey.parse(text) if text else temporary_key()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m vps_run.greffier.note <name of the log>")
    made = SigningKey.generate(sys.argv[1])
    print(f"private, for GREFFIER_SIGNING_KEY: {made.secret}")
    print(f"public, to publish:                {made.verifier}")
