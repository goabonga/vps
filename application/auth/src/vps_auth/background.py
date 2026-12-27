# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What is done without a request: cleaning, keys, and telling the applications."""

import json
import threading
import uuid
from collections import deque
from datetime import timedelta

import httpx
from prometheus_client import Gauge
from sqlalchemy import and_, case, delete, or_, select, update
from sqlalchemy.orm import Session

from vps_auth import accounts
from vps_auth.addresses import REGRET
from vps_auth.keyring import Keyring
from vps_auth.models import (
    Address,
    Attempt,
    Code,
    DeviceRequest,
    Event,
    Grant,
    Link,
    LogoutNotice,
    PersonalToken,
    RefreshToken,
    SignIn,
    Throttle,
)
from vps_auth.service import Service, logger
from vps_auth.sign_ins import IDLE, LONGEST, end
from vps_auth.watch import MOST_CHANGES, PASSWORD_KNOWN, SIGNS, Change

EVERY = 5.0
CLEAN_EVERY = timedelta(minutes=5)
# The audit log has addresses: it is not kept for longer than what it is for.
EVENTS_LAST = timedelta(days=90)
# What an administrator or a command did is asked later: a year, without the address.
ACTIONS_LAST = timedelta(days=365)
MOST_TRIES = 8
WARNED_TOGETHER = 3
ATTACKS = Gauge("vps_auth_attacks", "Attacks that last, by what shows them", ["sign"])
TIMEOUT = 5.0


def clean(service: Service, keyring: Keyring) -> None:
    # Each part in a transaction of its own: the requests wait for the lines that it holds. The
    # key first: nothing else that fails must keep it from changing.
    now = service.now()
    with service.sessions.begin() as db:
        keyring.rotate(db)
    with service.sessions.begin() as db:
        db.execute(delete(Attempt).where(Attempt.expires_at <= now))
        db.execute(delete(Link).where(Link.expires_at <= now))
        db.execute(delete(Address).where(Address.left_at <= now - REGRET))
        db.execute(delete(PersonalToken).where(PersonalToken.expires_at <= now))
        old, action = Event.at <= now - EVENTS_LAST, Event.source.is_not(None)
        gone = Event.at <= now - ACTIONS_LAST
        db.execute(delete(Event).where(old, or_(~action, gone)))
        # A part of the address of who was invited is in the detail.
        invited = and_(Event.kind == "invited", Event.detail.is_not(None))
        detail = case((Event.kind == "invited", None), else_=Event.detail)
        located = or_(Event.address.is_not(None), invited)
        forget = update(Event).where(old, action, located)
        db.execute(forget.values(address=None, detail=detail))
        # A device that was accepted, and never came for its tokens: its session goes too.
        # The session is locked before the request, as when the tokens are given.
        late = select(DeviceRequest.grant_id).where(DeviceRequest.expires_at <= now)
        given = select(Grant.sign_in_id).where(Grant.id.in_(late))
        waiting = select(SignIn).where(SignIn.id.in_(given))
        for sign_in in list(db.scalars(waiting.with_for_update(skip_locked=True))):
            end(service, db, sign_in)
        db.execute(
            delete(DeviceRequest).where(
                DeviceRequest.expires_at <= now, DeviceRequest.grant_id.is_(None)
            )
        )
        # A code that nobody used leaves nothing behind.
        unused = select(Code.grant_id).where(
            Code.used_at.is_(None), Code.expires_at <= now
        )
        db.execute(
            delete(Grant).where(
                Grant.id.in_(unused),
                Grant.id.not_in(select(RefreshToken.grant_id)),
            )
        )
        over = or_(SignIn.seen_at <= now - IDLE, SignIn.created_at <= now - LONGEST)
        query = select(SignIn).where(over).with_for_update(skip_locked=True)
        for sign_in in list(db.scalars(query)):
            end(service, db, sign_in)
    with service.sessions.begin() as db:
        ended = select(Throttle.key).where(Throttle.ends_at <= now)
        free = ended.with_for_update(skip_locked=True)
        db.execute(delete(Throttle).where(Throttle.key.in_(free)))


def tell(service: Service, keyring: Keyring, client: httpx.Client) -> int:
    """Sends the logout tokens (OpenID Connect Back-Channel Logout, 2.5).

    An application that does not answer is asked again, later and later. The next date is
    written before the call: two processes do not send the same one.
    """
    now = service.now()
    with service.sessions.begin() as db:
        query = (
            select(LogoutNotice)
            .where(LogoutNotice.next_at <= now)
            .order_by(LogoutNotice.next_at)
            .limit(20)
            .with_for_update(skip_locked=True)
        )
        found = []
        for notice in list(db.scalars(query)):
            if notice.tries >= MOST_TRIES:
                db.delete(notice)
                continue
            notice.tries += 1
            notice.next_at = now + timedelta(seconds=10 * 3**notice.tries)
            subject, session = str(notice.subject), str(notice.session)
            found.append((notice.id, notice.client_id, subject, session))
    for identifier, name, subject, session in found:
        if tell_one(service, keyring, client, name, subject, session):
            with service.sessions.begin() as db:
                db.execute(delete(LogoutNotice).where(LogoutNotice.id == identifier))
    return len(found)


def tell_one(
    service: Service,
    keyring: Keyring,
    client: httpx.Client,
    name: str,
    subject: str,
    session: str,
) -> bool:
    known = service.settings.clients.get(name)
    if known is None or not known.backchannel_logout_uri:
        return True
    token = keyring.get().logout_token(
        subject=subject,
        client_id=name,
        session=session,
        identifier=str(uuid.uuid4()),
        now=int(service.now().timestamp()),
    )
    try:
        answer = client.post(
            known.backchannel_logout_uri, data={"logout_token": token}, timeout=TIMEOUT
        )
    except httpx.HTTPError as error:
        why = type(error).__name__
    else:
        if answer.status_code in {200, 204}:
            return True
        why = str(answer.status_code)
    logger.warning(json.dumps({"event": "logout-not-told", "client": name, "why": why}))
    return False


def report(service: Service) -> list[Change]:
    """Writes the attacks that began and ended, once each, and gives them. When PostgreSQL
    does not answer, they wait for the next turn."""
    watch = service.watch
    watch.sweep(service.times, service.clock())
    for sign in SIGNS:
        if sign.written:
            ATTACKS.labels(sign.name).set(watch.attacks(sign))
    done = []
    while watch.changes:
        change = watch.changes.popleft()
        try:
            with service.sessions.begin() as db:
                # Before the line of the log: it is not written twice.
                db.connection()
                record_change(service, db, change)
        except Exception:
            watch.changes.appendleft(change)
            raise
        done.append(change)
    return done


def record_change(service: Service, db: Session, change: Change) -> None:
    service.record(
        db,
        "attack-began" if change.began else "attack-ended",
        uuid.UUID(change.account) if change.account else None,
        address=change.address,
        detail=change.sign.name,
    )


def warn(service: Service, changes: deque[Change]) -> None:
    """Tells some of the owners of the accounts that are attacked. Not all at once: a slow
    server of emails would keep the applications waiting for the end of a session."""
    sent = 0
    while changes and sent < WARNED_TOGETHER:
        change = changes.popleft()
        if change.began and change.account:
            sent += 1
            known = change.sign == PASSWORD_KNOWN
            accounts.warn_attacked(service, uuid.UUID(change.account), known)


class Worker(threading.Thread):
    """Runs until it is stopped. An error is written, and the next turn tries again."""

    def __init__(self, service: Service, keyring: Keyring) -> None:
        super().__init__(name="background", daemon=True)
        self.service, self.keyring = service, keyring
        self.stopping = threading.Event()

    def run(self) -> None:
        cleaned = None
        changes: deque[Change] = deque(maxlen=MOST_CHANGES)
        with httpx.Client(follow_redirects=False) as client:
            while not self.stopping.wait(EVERY):
                try:
                    changes.extend(report(self.service))
                    now = self.service.now()
                    if cleaned is None or now - cleaned >= CLEAN_EVERY:
                        clean(self.service, self.keyring)
                        cleaned = now
                    tell(self.service, self.keyring, client)
                    warn(self.service, changes)
                except Exception as error:
                    why = type(error).__name__
                    logger.error(json.dumps({"event": "background-failed", "why": why}))

    def stop(self) -> None:
        self.stopping.set()
        self.join(timeout=10)
