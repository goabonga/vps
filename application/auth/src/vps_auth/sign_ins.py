# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The sessions of the browsers."""

import uuid
from collections.abc import Collection
from datetime import datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from vps_auth.models import Account, Grant, LogoutNotice, SignedInto, SignIn
from vps_auth.protocol.clients import digest
from vps_auth.service import Service, new_secret

IDLE = timedelta(days=7)
LONGEST = timedelta(days=30)
# How long a proof is worth for what is sensitive: password, factors, email, removal.
RECENT = timedelta(minutes=10)
# The date of the last visit is not written at each request.
SEEN_EVERY = timedelta(minutes=5)
# In the place of the hash of a token: no token has it.
ELSEWHERE = "elsewhere "


def is_over(sign_in: SignIn, now: datetime) -> bool:
    return now >= sign_in.seen_at + IDLE or now >= sign_in.created_at + LONGEST


def alive(db: Session, sign_in: SignIn | None, now: datetime) -> SignIn | None:
    """The session, unless it is over or its account was disabled."""
    if sign_in is None or is_over(sign_in, now):
        return None
    account = db.get(Account, sign_in.account_id)
    if account is None or account.disabled_at is not None:
        return None
    if now - sign_in.seen_at >= SEEN_EVERY:
        # Never waits: when somebody else holds the session, the date can be written later.
        free = select(SignIn.id).where(SignIn.id == sign_in.id)
        free = free.with_for_update(skip_locked=True)
        query = update(SignIn).where(SignIn.id.in_(free)).values(seen_at=now)
        db.execute(query, execution_options={"synchronize_session": False})
    return sign_in


def lock_grant(db: Session, grant: uuid.UUID) -> Grant | None:
    """The grant, once its session is locked.

    Everything that ends or uses what a session gave locks the session first: two of them
    wait for one another, and never each for the other.
    """
    owner = select(Grant.sign_in_id).where(Grant.id == grant).scalar_subquery()
    db.execute(select(SignIn.id).where(SignIn.id == owner).with_for_update())
    return db.get(Grant, grant, populate_existing=True)


def find(db: Session, token: str | None, now: datetime) -> SignIn | None:
    if not token:
        return None
    query = select(SignIn).where(SignIn.digest == digest(token))
    return alive(db, db.scalar(query), now)


def start(
    service: Service,
    db: Session,
    account: Account,
    methods: Collection[str],
    address: str,
    browser: str,
    previous: str | None = None,
) -> str:
    """Opens a session, and gives its token. A new one each time: none can be fixed before.

    When the same person proves again who they are, the session goes on: what it gave to the
    applications stays. Somebody else's session ends.
    """
    now, token = service.now(), new_secret()
    known = find(db, previous, now)
    if known and known.account_id == account.id:
        known.digest = digest(token)
        known.authenticated_at = known.seen_at = now
        known.methods = sorted(methods)
    else:
        if known:
            end(service, db, known)
        db.add(
            SignIn(
                account_id=account.id,
                digest=digest(token),
                authenticated_at=now,
                methods=sorted(methods),
                created_at=now,
                seen_at=now,
                address=address,
                browser=browser,
            )
        )
    service.record(db, "sign-in", account.id, address=address)
    return token


def start_elsewhere(
    service: Service,
    db: Session,
    account: Account,
    methods: Collection[str],
    address: str,
    browser: str,
    client: str,
) -> SignIn:
    """The session of somebody who signed in on the page of an application of ours.

    It has no token: no browser opens anything here with it. It is only what the tokens of the
    application depend on, and what the person sees in the list of their sessions.
    """
    now, name = service.now(), uuid.uuid4()
    sign_in = SignIn(
        id=name,
        account_id=account.id,
        digest=f"{ELSEWHERE}{name}",
        authenticated_at=now,
        methods=sorted(methods),
        created_at=now,
        seen_at=now,
        address=address,
        browser=browser,
    )
    db.add(sign_in)
    db.flush()
    service.record(db, "sign-in", account.id, client, address)
    return sign_in


def is_elsewhere(sign_in: SignIn) -> bool:
    return sign_in.digest.startswith(ELSEWHERE)


def end(service: Service, db: Session, sign_in: SignIn) -> None:
    """Ends a session, with what it gave, and prepares what the applications are told."""
    db.execute(select(SignIn.id).where(SignIn.id == sign_in.id).with_for_update())
    clients = set(
        db.scalars(
            select(SignedInto.client_id).where(SignedInto.sign_in_id == sign_in.id)
        )
    )
    for name in sorted(clients):
        prepare_notice(service, db, sign_in, name)
    db.delete(sign_in)
    db.flush()


def remember_application(db: Session, grant: Grant) -> None:
    """OpenID Connect Back-Channel Logout, 2.3."""
    values = {"sign_in_id": grant.sign_in_id, "client_id": grant.client_id}
    db.execute(insert(SignedInto).values(values).on_conflict_do_nothing())


def prepare_notice(service: Service, db: Session, sign_in: SignIn, name: str) -> None:
    """The application will be told that this session is over for it."""
    client = service.settings.clients.get(name)
    if client and client.backchannel_logout_uri:
        db.add(
            LogoutNotice(
                client_id=name,
                subject=sign_in.account_id,
                session=sign_in.id,
                next_at=service.now(),
            )
        )


def take_back(service: Service, db: Session, account: uuid.UUID, name: str) -> None:
    """Everything that one application has from the sessions of an account."""
    query = select(SignIn).where(SignIn.account_id == account)
    for sign_in in db.scalars(query.order_by(SignIn.id).with_for_update()).all():
        db.execute(
            delete(Grant).where(Grant.sign_in_id == sign_in.id, Grant.client_id == name)
        )
        known = delete(SignedInto).where(
            SignedInto.sign_in_id == sign_in.id, SignedInto.client_id == name
        )
        if db.scalars(known.returning(SignedInto.client_id)).all():
            prepare_notice(service, db, sign_in, name)


def end_all(
    service: Service,
    db: Session,
    account: uuid.UUID,
    but: uuid.UUID | None = None,
    without: str | None = None,
) -> int:
    """Every session of an account, but the one that asks when it is given.

    Or only the ones that were opened without a method.
    """
    query = select(SignIn).where(SignIn.account_id == account)
    query = query.order_by(SignIn.id).with_for_update()
    ended = [
        sign_in
        for sign_in in db.scalars(query)
        if sign_in.id != but and without not in sign_in.methods
    ]
    for sign_in in ended:
        end(service, db, sign_in)
    return len(ended)
