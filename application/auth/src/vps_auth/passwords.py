# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The passwords: Argon2id, with the memory that the server can give."""

import threading
import unicodedata

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError

SHORTEST, LONGEST = 12, 128
# RFC 9106 wants at least one pass over the memory; OWASP, 19 MiB with two. Each hash takes
# 32 MiB while it lasts, so only some run at the same time.
MEMORY_KIB, PASSES, LANES = 32 * 1024, 3, 1
AT_ONCE = 2
SERIES = "abcdefghijklmnopqrstuvwxyz 01234567890123456789"
WAIT = 10
# How many wait for their turn. The others are told to come back: each one that waits holds a
# thread, and the applications need the threads too.
LINE = 16


class Busy(Exception):
    """Too many passwords are being checked. It says nothing about any of them."""


def normalize(password: str) -> str:
    """The same characters give the same password on every keyboard (NIST SP 800-63B)."""
    return unicodedata.normalize("NFKC", password)


def refusal(password: str, email: str) -> str | None:
    """Why a password cannot be chosen, nothing when it can. No rule of composition."""
    password = normalize(password)
    if len(password) < SHORTEST:
        return f"Use at least {SHORTEST} characters."
    if len(password) > LONGEST:
        return f"Use at most {LONGEST} characters."
    folded = password.casefold()
    if len(set(folded)) < 5 or folded in SERIES:
        return "This password is too easy to guess."
    name = email.partition("@")[0].casefold()
    if folded in email.casefold() or (len(name) > 3 and name in folded):
        return "Do not use your email address."
    if "password" in folded and len(folded) < 20:
        return "This password is too easy to guess."
    return None


class Passwords:
    def __init__(self) -> None:
        self.hasher = PasswordHasher(
            time_cost=PASSES, memory_cost=MEMORY_KIB, parallelism=LANES
        )
        self.places = threading.BoundedSemaphore(AT_ONCE)
        self.line = threading.BoundedSemaphore(AT_ONCE + LINE)
        # What an unknown account is compared with, to take the same time.
        self.nobody = self.hasher.hash("nobody has this password")

    def hash(self, password: str) -> str:
        with self.place():
            return self.hasher.hash(normalize(password))

    def matches(self, password: str, known: str | None) -> bool:
        """known is None for an account that does not exist, or that has no password."""
        if len(password) > LONGEST * 4:
            password = ""
        with self.place():
            try:
                self.hasher.verify(known or self.nobody, normalize(password))
            except (Argon2Error, InvalidHashError):
                return False
        return known is not None

    def place(self) -> "Place":
        return Place(self.places, self.line)

    def outdated(self, known: str) -> bool:
        return self.hasher.check_needs_rehash(known)


class Place:
    def __init__(
        self, places: threading.BoundedSemaphore, line: threading.BoundedSemaphore
    ) -> None:
        self.places, self.line = places, line

    def __enter__(self) -> None:
        if not self.line.acquire(blocking=False):
            raise Busy
        if not self.places.acquire(timeout=WAIT):
            self.line.release()
            raise Busy

    def __exit__(self, *_: object) -> None:
        self.places.release()
        self.line.release()
