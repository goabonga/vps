# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the routes, the commands and the background work share."""

import ipaddress
import json
import logging
import secrets
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from prometheus_client import Counter, Histogram
from sqlalchemy import case, delete, event, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from vps_auth.models import DEFAULT_DATABASE, Event, Throttle
from vps_auth.passwords import Passwords
from vps_auth.protocol.clients import digest
from vps_auth.settings import Settings
from vps_auth.vault import Unreadable
from vps_auth.watch import SLOW_DATABASE, Sign, Watch
from vps_bdd.engine import create_engine, create_sessions

logger = logging.getLogger("vps_auth")
# The applications ask about a token at each request: they never wait for a connection that a
# page holds. Nor does who is known here behind strangers. Together, no more than another
# service.
PUBLIC_CONNECTIONS, KEPT_CONNECTIONS, INTERNAL_CONNECTIONS = 2, 1, 2
# One more, only when there is a console: a change that waits delays the other pages of the
# administrators, and nobody else.
CONSOLE_CONNECTIONS = 1
EVENTS = Counter("vps_auth_events", "Events of the audit log", ["kind"])
COUNTED = Histogram(
    "vps_auth_count_seconds",
    "Time that PostgreSQL takes for the count of a limit",
    buckets=(0.005, 0.025, 0.1, 0.5, 1, 5),
)
# Seconds. More is a database that does not follow.
SLOW = 1.0


class TooMany(Exception):
    """Tried too many times: the answer is the same for every account, known or not."""


class Refusal(Exception):
    """A change that cannot be made, in words for who asked for it."""


@dataclass(frozen=True)
class Limit:
    name: str
    most: int
    lasts: timedelta
    # The one of the settings that replaces most.
    setting: str = ""


# How many times a limit of one /64 a whole /48 has.
WIDE = 10
# The same on one account, that few people share.
WIDE_PAIR = 2
# Of PostgreSQL. The first one is under the time that a request waits for a connection.
BOUNDS = {
    "lock_timeout": "2s",
    "statement_timeout": "15s",
    "idle_in_transaction_session_timeout": "30s",
}
# For what one program does at a time: a key takes some seconds to be made.
TURN_LASTS = "10s"
# Seconds.
REFUSED_LASTS = 10
QUARTER, HOUR, DAY = timedelta(minutes=15), timedelta(hours=1), timedelta(days=1)
# From one address, on one account: guessing stops here first, and only for who guesses.
SIGN_IN_PAIR = Limit("sign-in pair", 10, QUARTER)
SIGN_IN_ADDRESS = Limit("sign-in address", 50, QUARTER, "sign_ins_of_one_address")
# From everywhere, on one account. Whoever reaches it closes the password of the account for an
# hour, but not in a browser where its owner signed in before: that one has a count of its own.
SIGN_IN_ACCOUNT = Limit("sign-in account", 100, HOUR)
SIGN_IN_BROWSER = Limit("sign-in browser", 20, HOUR)
# Only who has the password gets there. The second one is for who tries every day.
SECOND_FACTOR = Limit("second factor", 10, QUARTER)
SECOND_FACTOR_DAY = Limit("second factor day", 50, DAY)
# A recovery starts them again, for an owner whose password was used to reach them. Not each
# time: who only reads the emails would have as many tries as they want.
SECOND_FACTOR_AGAIN = Limit("second factor again", 1, DAY)
# Whoever attacks an account does not fill the mailbox of its owner: for each kind of attack.
WARNED = Limit("warned of an attack", 1, DAY)
# For each reason to write: asking for one email does not stop another one.
MAIL_TO = Limit("mail to", 3, HOUR)
# For an address that somebody adds to an account, whichever account it is.
MAILBOX = Limit("mailbox", 10, HOUR)
MAIL_ADDRESS = Limit("mail address", 20, HOUR, "emails_of_one_address")
LINK_ADDRESS = Limit("link address", 60, HOUR)
PASSKEY_ADDRESS = Limit("passkey address", 100, QUARTER)
CLIENT_ADDRESS = Limit("client address", 100, QUARTER, "client_errors_of_one_address")
# Tokens that are worth nothing. A server that calls for everybody has some that just ended.
TOKEN_ADDRESS = Limit("token address", 300, QUARTER)
# While an attack lasts, for who shows nothing that proves they were here before. None closes
# an account: each one counts what one address does.
ATTACKED_SIGN_IN = Limit("attacked sign-in address", 10, QUARTER)
ATTACKED_PAIR = Limit("attacked sign-in pair", 3, QUARTER)
ATTACKED_FACTOR = Limit("attacked second factor", 3, QUARTER)
ATTACKED_MAIL = Limit("attacked mail address", 5, HOUR)
ATTACKED_DEVICE = Limit("attacked device start", 5, QUARTER)
ATTACKED_CLIENT = Limit("attacked client address", 20, QUARTER)


def mail_failed(why: str, kind: str = "mail-failed") -> None:
    """Neither the address nor the link is in the log.

    kind: "mail-failed" when nobody tries again, "mail-late" when it takes long.
    """
    EVENTS.labels(kind).inc()
    logger.error(json.dumps({"event": kind, "why": why}))


@dataclass(frozen=True)
class Actor:
    """Who changes something that is not their own account."""

    source: str
    account: uuid.UUID | None = None
    address: str | None = None


# Whoever runs a command already administers the cluster: it has no account here.
COMMAND = Actor("command")


@dataclass(frozen=True)
class Service:
    settings: Settings
    sessions: sessionmaker[Session]
    clock: Callable[[], float] = time.time
    passwords: Passwords = field(default_factory=Passwords)
    # Until when each caller that was just refused is refused again.
    refused: dict[tuple[str, str], float] = field(default_factory=dict)
    watch: Watch = field(default_factory=Watch)
    # Set once an email was written in the database: nobody waits for the next look.
    mail_waits: threading.Event = field(default_factory=threading.Event)
    # Written in each line of the audit log. None for what people do themselves.
    actor: Actor | None = None

    @classmethod
    def from_environment(cls, environment: Mapping[str, str]) -> "Service":
        return cls(
            settings=Settings.from_environment(environment),
            sessions=connect(environment, PUBLIC_CONNECTIONS),
        )

    def with_connections(
        self, environment: Mapping[str, str], connections: int
    ) -> "Service":
        """The same service, with connections of its own."""
        return replace(self, sessions=connect(environment, connections))

    def now(self) -> datetime:
        return datetime.fromtimestamp(self.clock(), UTC)

    def times(self, sign: Sign) -> int:
        """How many of them are an attack."""
        if sign.setting:
            return int(getattr(self.settings.limits, sign.setting))
        return sign.times

    def saw(
        self,
        sign: Sign,
        key: str = "",
        other: str = "",
        account: str | None = None,
        address: str | None = None,
    ) -> None:
        times, now = self.times(sign), self.clock()
        self.watch.saw(sign, times, now, key, other, account, address)

    def throttle(self, limit: Limit, *key: str) -> None:
        """Counts one more try, then says whether it is one too many.

        In a transaction of its own, before the try: many requests at the same time are all
        counted. It is in PostgreSQL, that the service cannot do without: when the count
        cannot be written, nothing is tried.
        """
        now = self.now()
        values = {
            "key": digest("\n".join([limit.name, *key])),
            "count": 1,
            "ends_at": now + limit.lasts,
        }
        over = Throttle.ends_at <= now
        query = (
            insert(Throttle)
            .values(values)
            .on_conflict_do_update(
                index_elements=[Throttle.key],
                set_={
                    "count": case((over, 1), else_=Throttle.count + 1),
                    "ends_at": case((over, values["ends_at"]), else_=Throttle.ends_at),
                },
            )
            .returning(Throttle.count)
        )
        since = time.monotonic()
        try:
            count = self.write_count(query)
        finally:
            lasted = time.monotonic() - since
            COUNTED.observe(lasted)
            if lasted > SLOW:
                self.saw(SLOW_DATABASE)
        if count is None or count > limit.most:
            EVENTS.labels("throttled").inc()
            raise TooMany

    def write_count(self, query: Any) -> int | None:
        with self.sessions.begin() as db:
            # Every request of one caller waits for the same line, each with a connection.
            # And none waits for the disk: a crash of PostgreSQL loses the counts of the last
            # second, nothing else.
            quick = (
                "SET LOCAL lock_timeout = '500ms'; SET LOCAL synchronous_commit = off"
            )
            db.execute(text(quick))
            count: int | None = db.scalar(query)
            return count

    def throttle_pair(self, limit: Limit, address: str, account: str) -> None:
        """What one address does to one account. A /48 has twice as much: its many /64 do not
        try a password each, and one neighbour does not stop the others."""
        self.throttle(limit, address, account)
        if (network := network_of(address)) != address:
            self.throttle(wider(limit, WIDE_PAIR), network, account)

    def forget_pair(self, limit: Limit, address: str, account: str) -> None:
        self.forget(limit, address, account)
        if (network := network_of(address)) != address:
            self.forget(wider(limit, WIDE_PAIR), network, account)

    def throttle_address(self, limit: Limit, address: str) -> None:
        """The same for who calls. A /64 of IPv6 counts for one, and its /48 for ten.

        Who has a /48, as many hosts give, has 65536 of the first. But some providers give one
        to many people: they must not be cut for a single one.
        """
        if limit.setting:
            limit = replace(limit, most=getattr(self.settings.limits, limit.setting))
        self.throttle_caller(limit, address)
        if (network := network_of(address)) != address:
            self.throttle_caller(wider(limit, WIDE), network)

    def throttle_caller(self, limit: Limit, caller: str) -> None:
        """Who was refused is refused again for some seconds, without the database."""
        key, now = (limit.name, caller), self.clock()
        if self.refused.get(key, 0) > now:
            raise TooMany
        try:
            self.throttle(limit, caller)
        except TooMany:
            if len(self.refused) >= 5000:
                self.refused.clear()
            self.refused[key] = now + REFUSED_LASTS
            raise

    def forget(self, limit: Limit, *key: str) -> None:
        """After a success: the next errors start from zero.

        Never waits: when somebody else holds the count, it stays, and the success too.
        """
        kept = select(Throttle.key).where(
            Throttle.key == digest("\n".join([limit.name, *key]))
        )
        free = kept.with_for_update(skip_locked=True)
        with self.sessions.begin() as db:
            db.execute(delete(Throttle).where(Throttle.key.in_(free)))

    def unseal(self, sealed: bytes, kind: str, name: object) -> bytes:
        """The content of what the vault sealed. Unreadable is told, and never means "none"."""
        try:
            return self.settings.vault.open(sealed, f"{kind} {name}")
        except Unreadable:
            EVENTS.labels("unreadable").inc()
            line = {"event": "unreadable", "what": kind, "of": str(name)}
            logger.error(json.dumps(line))
            raise

    def record(
        self,
        db: Session,
        kind: str,
        account: uuid.UUID | None = None,
        client: str | None = None,
        address: str | None = None,
        detail: str | None = None,
        changes: Mapping[str, tuple[Any, Any]] | None = None,
    ) -> None:
        """Adds a line to the audit log, in the transaction of what happened.

        changes: the name of each value, with what it was and what it is.
        """
        actor = self.actor
        db.add(
            Event(
                at=self.now(),
                kind=kind,
                account_id=account,
                client_id=client,
                address=address or (actor.address if actor else None),
                detail=detail,
                source=actor.source if actor else None,
                actor_id=actor.account if actor else None,
                changes={k: list(v) for k, v in changes.items()} if changes else None,
            )
        )
        EVENTS.labels(kind).inc()
        line = {"event": kind, "account": account and str(account), "client": client}
        line["detail"] = detail
        if actor:
            line |= {"by": actor.source, "actor": actor.account and str(actor.account)}
        logger.info(json.dumps({k: v for k, v in line.items() if v}))


def connect(environment: Mapping[str, str], connections: int) -> sessionmaker[Session]:
    database = {"DATABASE_URL": DEFAULT_DATABASE, **environment}
    engine = create_engine(database, connections)
    # An error of the database never shows the values: addresses, and hashes of passwords.
    engine.hide_parameters = True

    @event.listens_for(engine, "connect")
    def bound(connection: Any, _: Any) -> None:
        """Nobody keeps one of so few connections for long: the request is refused."""
        for name, value in BOUNDS.items():
            connection.execute(f"SET {name} = '{value}'")
        connection.commit()

    return create_sessions(engine)


def wider(limit: Limit, times: int) -> Limit:
    return replace(limit, name=f"{limit.name} /48", most=limit.most * times)


def network_of(address: str) -> str:
    """The /48 of an IPv6: who has it can choose any address in it."""
    if ":" not in address:
        return address
    return str(ipaddress.IPv6Network(address).supernet(new_prefix=48))


def new_secret() -> str:
    """256 random bits."""
    return secrets.token_urlsafe(32)


def lock(db: Session, number: int) -> None:
    """Until the end of the transaction, one program at a time."""
    db.execute(text(f"SET LOCAL lock_timeout = '{TURN_LASTS}'"))
    db.execute(select(func.pg_advisory_xact_lock(number)))
