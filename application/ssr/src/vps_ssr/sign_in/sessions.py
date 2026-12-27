# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The sessions, in Redis.

Another service uses the same Redis, and its memory is small. So who reads it learns neither an
identifier nor a token, who writes in it cannot make a session nor move one, and the number and
the size of the sessions are bounded. Only somebody who has an account can add one.
"""

import json
import re
import secrets
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from redis.asyncio import BlockingConnectionPool, Redis
from redis.asyncio.connection import Connection, SSLConnection
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from vps_ssr.sign_in import Invalid, Unavailable
from vps_ssr.sign_in.sealing import Sealer, digest
from vps_ssr.sign_in.settings import SignInSettings

PREFIX = "vps-ssr:"
# Seconds. The session of the accounts lasts for longer, 7 days without a visit and 30 in all,
# and asks for nothing when it is still there: coming back is one click. An ended one ends the
# session here too.
IDLE = 3600
LONGEST = 12 * 3600
# At most 8 kB each, about 2 in fact: 16 MB of the 64 of Redis, that a queue also uses.
MOST = 2000
LARGEST = 8192
# For one person: the oldest one ends.
MOST_FOR_ONE = 10
# How long one request may renew the tokens of a session. The others wait.
TURN = 10
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{43}")


@dataclass(frozen=True)
class Session:
    person: str
    # The one of the accounts: they name it when it ends.
    sid: str
    access_token: str = field(repr=False)
    # None while it is used: it works once.
    refresh_token: str | None = field(repr=False)
    expires_at: float
    created_at: float
    renewed_at: float


class Renewing(SSLConnection):
    """Reads its files again each time it connects: cert-manager renews them."""

    def _connection_arguments(self) -> Any:
        self.ssl_context.context = None
        return super()._connection_arguments()


def connect(settings: SignInSettings) -> Redis:
    """It connects when it is first used, not before."""
    files = settings.internal
    options: dict[str, Any] = {"connection_class": Connection}
    if files:
        options = {
            "connection_class": Renewing,
            "ssl_ca_certs": files.ca,
            "ssl_certfile": files.certificate,
            "ssl_keyfile": files.key,
            "ssl_cert_reqs": "required",
            "ssl_check_hostname": True,
        }
    pool = BlockingConnectionPool.from_url(
        settings.sessions,
        max_connections=10,
        timeout=1,
        socket_timeout=1,
        socket_connect_timeout=1,
        # Once, for a connection that Redis closed meanwhile.
        retry=Retry(NoBackoff(), 1),
        **options,
    )
    return Redis.from_pool(pool)


def key(kind: str, name: str = "") -> str:
    return f"{PREFIX}{kind}:{digest(name)}" if name else f"{PREFIX}{kind}"


@dataclass(frozen=True)
class Sessions:
    redis: Redis
    keys_file: Path
    clock: Callable[[], float] = time.time

    @asynccontextmanager
    async def asked(self) -> AsyncIterator[None]:
        try:
            yield
        except (RedisError, OSError) as error:
            raise Unavailable(f"the sessions: {type(error).__name__}") from error

    def sealer(self) -> Sealer:
        """Read each time: another key needs no restart."""
        return Sealer.read(self.keys_file)

    def write(self, identifier: str, session: Session) -> bytes:
        content = json.dumps(asdict(session)).encode()
        sealed = self.sealer().seal(content, "session", identifier)
        if len(sealed) > LARGEST:
            raise Unavailable("the tokens are too large to be kept")
        return sealed

    def left(self, session: Session) -> int:
        """Seconds before it ends when nobody comes back."""
        end = min(session.renewed_at + IDLE, session.created_at + LONGEST)
        return int(end - self.clock())

    async def create(self, session: Session) -> str:
        """Keeps a session under a new identifier, and gives it."""
        identifier, now = secrets.token_urlsafe(32), self.clock()
        name, everybody = digest(identifier), key("all")
        person, sid = key("person", session.person), key("sid", session.sid)
        sealed, left = self.write(identifier, session), self.left(session)
        async with self.asked():
            async with self.redis.pipeline() as pipe:
                pipe.zremrangebyscore(everybody, "-inf", now)
                pipe.zremrangebyscore(person, "-inf", now - LONGEST)
                pipe.zcard(everybody)
                pipe.zrange(person, 0, -MOST_FOR_ONE)
                *_, count, oldest = await pipe.execute()
            for one in oldest:
                await self.forget(one.decode(), session.person)
            if count - len(oldest) >= MOST:
                raise Unavailable("there are too many sessions")
            async with self.redis.pipeline() as pipe:
                pipe.set(f"{PREFIX}session:{name}", sealed, ex=left)
                pipe.zadd(everybody, {name: now + left})
                pipe.zadd(person, {name: now})
                pipe.expire(person, LONGEST)
                pipe.sadd(sid, name)
                pipe.expire(sid, LONGEST)
                await pipe.execute()
        return identifier

    async def find(self, identifier: str) -> Session | None:
        if not IDENTIFIER.fullmatch(identifier):
            return None
        async with self.asked():
            sealed = await self.redis.get(key("session", identifier))
        if not isinstance(sealed, bytes):
            return None
        try:
            content = self.sealer().open(sealed, "session", identifier)
        except Invalid:
            # Damaged, written by somebody else, or its key was replaced.
            await self.end(identifier)
            return None
        session = Session(**json.loads(content))
        # Redis removes it at that time, unless somebody wrote there.
        if self.left(session) <= 0:
            await self.end(identifier, session.person)
            return None
        return session

    async def replace(self, identifier: str, session: Session) -> bool:
        """False when it ended meanwhile: it does not come back."""
        left = self.left(session)
        if left <= 0:
            return False
        name, sealed = digest(identifier), self.write(identifier, session)
        async with self.asked():
            kept = await self.redis.set(
                f"{PREFIX}session:{name}", sealed, ex=left, xx=True
            )
            if kept:
                await self.redis.zadd(key("all"), {name: self.clock() + left}, xx=True)
        return bool(kept)

    async def end(self, identifier: str, person: str = "") -> None:
        async with self.asked():
            await self.forget(digest(identifier), person)

    async def forget(self, name: str, person: str = "") -> None:
        async with self.redis.pipeline() as pipe:
            pipe.delete(f"{PREFIX}session:{name}")
            pipe.zrem(key("all"), name)
            if person:
                pipe.zrem(key("person", person), name)
            await pipe.execute()

    async def end_named(self, name: str) -> None:
        """Ends a session by its name in Redis, that opens nothing."""
        async with self.asked():
            await self.forget(name)

    async def end_all(self, sid: str, person: str) -> int:
        """Ends what a session of the accounts opened here."""
        async with self.asked():
            names = await self.redis.smembers(key("sid", sid))
            for name in names:
                if isinstance(name, bytes):
                    await self.forget(name.decode(), person)
            await self.redis.delete(key("sid", sid))
        return len(names)

    async def first_time(self, identifier: str, lasts: int) -> bool:
        """Whether this message of the accounts was never read."""
        async with self.asked():
            told = await self.redis.set(
                key("told", identifier), b"1", nx=True, ex=lasts
            )
        return bool(told)

    async def take_turn(self, identifier: str) -> bool:
        async with self.asked():
            turn = key("turn", identifier)
            return bool(await self.redis.set(turn, b"1", nx=True, ex=TURN))

    async def give_turn(self, identifier: str) -> None:
        async with self.asked():
            await self.redis.delete(key("turn", identifier))


def used(session: Session) -> Session:
    """The same, once its refresh token went to the accounts."""
    return replace(session, refresh_token=None)
