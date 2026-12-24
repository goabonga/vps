# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The keys that sign the tokens: made here, kept encrypted, changed before they are old."""

import threading
from datetime import datetime, timedelta

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from vps_auth.models import StoredKey
from vps_auth.protocol.tokens import Issuer, SigningKey
from vps_auth.service import Service, lock

LASTS = timedelta(days=90)
# Published before it signs, for the applications that keep the keys for some time.
AHEAD = timedelta(days=2)
# Published after it signed, for the tokens that are not over and for id_token_hint.
AFTER = timedelta(days=7)
# How long a process keeps what it read.
KEPT = timedelta(minutes=1)
LOCK = 8_227_747


class Keyring:
    def __init__(self, service: Service) -> None:
        self.service = service
        self.issuer: Issuer | None = None
        self.read_at: datetime | None = None
        self.reading = threading.Lock()

    def get(self) -> Issuer:
        """The keys of now. The first ones are made when they are first needed.

        Never called in a transaction: it needs a connection, and requests that each hold one
        while they wait for another would wait for each other. One thread reads for all.
        """
        with self.reading:
            return self.read()

    def read(self) -> Issuer:
        now = self.service.now()
        if not self.issuer or not self.read_at or now - self.read_at >= KEPT:
            with self.service.sessions.begin() as db:
                stored = self.published(db, now)
                if not stored:
                    self.rotate(db)
                    stored = self.published(db, now)
                keys = [(row.starts_at, self.open(row)) for row in stored]
            # The newest that has started. The first one may start in an instant: it was just
            # made, here or by a process whose clock is a little ahead.
            started = [key for starts_at, key in keys if starts_at <= now]
            current = started[-1] if started else keys[0][1]
            public = [key.private.public_key() for _, key in keys]
            url = self.service.settings.issuer
            self.issuer, self.read_at = Issuer(url, current, public), now
        return self.issuer

    def published(self, db: Session, now: datetime) -> list[StoredKey]:
        """In their order, without the ones whose successor started long enough ago."""
        keys = list(db.scalars(select(StoredKey).order_by(StoredKey.starts_at)))
        while len(keys) > 1 and keys[1].starts_at + AFTER <= now:
            keys.pop(0)
        return keys

    def rotate(self, db: Session) -> None:
        """Prepares the next key when the last one gets old, and removes the old ones."""
        lock(db, LOCK)
        now = self.service.now()
        keys = self.published(db, now)
        if not keys:
            return self.add(db, now)
        db.execute(delete(StoredKey).where(StoredKey.starts_at < keys[0].starts_at))
        if keys[-1].starts_at + LASTS - AHEAD <= now:
            self.add(db, now + AHEAD)

    def replace(self, db: Session) -> None:
        """After a leak: every key goes away at once, with the tokens that they signed."""
        lock(db, LOCK)
        db.execute(delete(StoredKey))
        self.add(db, self.service.now())
        self.issuer = None

    def add(self, db: Session, starts_at: datetime) -> None:
        key = SigningKey.generate()
        content = key.private.private_bytes(
            serialization.Encoding.DER,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        sealed = self.service.settings.vault.seal(content, f"signing key {key.id}")
        db.add(StoredKey(id=key.id, sealed=sealed, starts_at=starts_at))
        db.flush()

    def open(self, stored: StoredKey) -> SigningKey:
        vault = self.service.settings.vault
        content = vault.open(stored.sealed, f"signing key {stored.id}")
        private = serialization.load_der_private_key(content, None)
        if not isinstance(private, RSAPrivateKey):
            raise TypeError(f"{stored.id} is not an RSA key")
        return SigningKey(private)
