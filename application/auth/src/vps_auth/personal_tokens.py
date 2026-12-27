# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The personal access tokens: what a person gives to a program of theirs, for one service.

A service must accept them in its declaration. They only mean something to introspection, that
looks at the account each time: neither the pages, nor /userinfo, nor /token accept them.
"""

import re
import secrets
import uuid
import zlib
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from vps_auth import factors
from vps_auth.accounts import has_second_factor
from vps_auth.groups import roles_of
from vps_auth.models import Account, PersonalToken
from vps_auth.protocol.clients import Client, digest
from vps_auth.protocol.tokens import MULTIPLE
from vps_auth.service import Service
from vps_auth.sign_ins import SEEN_EVERY

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
PREFIX = "vps_pat_"
# 43 characters of 62 are 256 bits. The 6 last ones are a checksum: a program that looks for
# secrets left in a file knows one from a random text, and a mistyped one asks nothing here.
FORM = re.compile(rf"{PREFIX}([0-9A-Za-z]{{43}})([0-9A-Za-z]{{6}})")
MOST = 20
LONGEST_NAME = 60


def checksum(secret: str) -> str:
    number, text = zlib.crc32(secret.encode()), ""
    for _ in range(6):
        number, digit = divmod(number, len(ALPHABET))
        text = ALPHABET[digit] + text
    return text


def new() -> str:
    secret = "".join(secrets.choice(ALPHABET) for _ in range(43))
    return PREFIX + secret + checksum(secret)


def is_one(token: str) -> bool:
    found = FORM.fullmatch(token)
    return found is not None and checksum(found[1]) == found[2]


@dataclass(frozen=True)
class Wanted:
    """What the person chose for a new token."""

    name: str
    audience: str
    scopes: frozenset[str]
    roles: frozenset[str]
    days: int


def accepting(service: Service) -> list[Client]:
    """The services that accept these tokens."""
    return [c for c in service.settings.clients.values() if c.personal_tokens]


def refusal(service: Service, db: Session, account: Account, wanted: Wanted) -> str:
    """Why this token cannot be made, nothing when it can."""
    client = service.settings.clients.get(wanted.audience)
    if client is None or not client.personal_tokens:
        return "Choose one of the services that accept tokens."
    if not 0 < len(wanted.name) <= LONGEST_NAME or not wanted.name.isprintable():
        return f"Give a name of {LONGEST_NAME} characters at most."
    if not 0 < wanted.days <= service.settings.personal_token_days:
        return f"A token lasts {service.settings.personal_token_days} days at most."
    if not wanted.scopes | wanted.roles:
        return "Choose what the token can do."
    # Never more than what the person has.
    if wanted.scopes - client.token_scopes:
        return "This service does not have this right."
    if wanted.roles - set(roles_of(service, db, account.id, client.id)):
        return "You do not have this role."
    needed = factors.by_account(service, account) or factors.by_client(service, client)
    if needed and not has_second_factor(db, account):
        return f"{client.name} needs a second factor: add one first."
    count = select(func.count()).where(PersonalToken.account_id == account.id)
    if (db.scalar(count) or 0) >= MOST:
        return f"You have {MOST} tokens already: remove one first."
    return ""


def create(service: Service, db: Session, account: Account, wanted: Wanted) -> str:
    """The token, that nobody sees again. The caller holds the account."""
    token, now = new(), service.now()
    db.add(
        PersonalToken(
            account_id=account.id,
            digest=digest(token),
            name=wanted.name,
            audience=wanted.audience,
            scopes=sorted(wanted.scopes),
            roles=sorted(wanted.roles),
            created_at=now,
            expires_at=now + timedelta(days=wanted.days),
        )
    )
    service.record(db, "personal-token-made", account.id, wanted.audience)
    return token


def list_of(db: Session, account: uuid.UUID, now: datetime) -> list[PersonalToken]:
    query = select(PersonalToken).where(
        PersonalToken.account_id == account, PersonalToken.expires_at > now
    )
    return list(db.scalars(query.order_by(PersonalToken.created_at)))


def remove(
    service: Service, db: Session, account: uuid.UUID, token: uuid.UUID | None = None
) -> None:
    """One, or all of them."""
    query = delete(PersonalToken).where(PersonalToken.account_id == account)
    if token is not None:
        query = query.where(PersonalToken.id == token)
    for audience in db.scalars(query.returning(PersonalToken.audience)).all():
        service.record(db, "personal-token-removed", account, audience)


def introspect(
    service: Service, db: Session, token: str, caller: Client
) -> dict[str, Any]:
    """RFC 7662, 2.2, for the one service that the token is for.

    Everything is of now: the account, its roles, what the service declares, and the second
    factor when it is required. The token gives the part of it that was chosen.
    """
    inactive = {"active": False}
    if not is_one(token) or not caller.personal_tokens:
        return inactive
    query = select(PersonalToken).where(PersonalToken.digest == digest(token))
    found, now = db.scalar(query), service.now()
    if found is None or found.audience != caller.id or now >= found.expires_at:
        return inactive
    account = db.get(Account, found.account_id)
    if account is None or account.disabled_at is not None:
        return inactive
    # It was made in a session with the factor: what matters now is that there is still one.
    if not factors.enough(service, db, account, caller, [MULTIPLE]):
        return inactive
    if found.used_at is None or now - found.used_at >= SEEN_EVERY:
        touch(db, found.id, now)
    return {
        "active": True,
        "token_type": "Bearer",
        "iss": service.settings.issuer,
        "sub": str(account.id),
        "aud": [caller.id],
        "scope": " ".join(both(found.scopes, caller.token_scopes)),
        "roles": both(found.roles, roles_of(service, db, account.id, caller.id)),
        "iat": int(found.created_at.timestamp()),
        "exp": int(found.expires_at.timestamp()),
        "jti": str(found.id),
        # For a service that wants a person in front of it for some things.
        "personal_token": True,
    }


def both(chosen: Collection[str], allowed: Collection[str]) -> list[str]:
    return sorted(set(chosen) & set(allowed))


def touch(db: Session, token: uuid.UUID, now: datetime) -> None:
    """The date of the last use. Never waits, as for a session."""
    free = select(PersonalToken.id).where(PersonalToken.id == token)
    query = update(PersonalToken).values(used_at=now)
    query = query.where(PersonalToken.id.in_(free.with_for_update(skip_locked=True)))
    db.execute(query, execution_options={"synchronize_session": False})
