# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""Keeps what the public service answered, and asks it again when a copy gets old.

A reader never waits for the service: the answer says how far the question is. The copies are
shared, so a town that a thousand people read is asked once, and when the service is away its
last answer stays readable, with its date.
"""

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from vps_api.carafe.hubeau import HubEau, SourceError, Step
from vps_api.carafe.sheet import READING
from vps_bdd.models.carafe import CarafeCopy

logger = logging.getLogger("uvicorn.error")

# The service publishes once a month.
FRESH = timedelta(days=7)
# After a failure, and when a question stopped without an end.
AGAIN = timedelta(minutes=10)
STUCK = timedelta(minutes=3)
# The questions at the same time, the ones that wait, and all of them in an hour.
WORKERS = 2
WAITING = 10
HOURLY = 300
# The copies that are kept, the last read first.
KEPT = 1500
UNREAD = timedelta(days=90)

State = Literal["ready", "pending", "failed", "off", "busy"]
Body = dict[str, Any] | None
Make = Callable[[HubEau, Step], Body]


@dataclass(frozen=True)
class Copy:
    """state is the one of the last question: an older body may come with any of them."""

    state: State
    body: Body = None
    fetched_at: datetime | None = None
    done: int = 0
    total: int = 0


class Stopped(Exception):
    """The api stops: the question will be asked again."""


class Copies:
    def __init__(
        self, sessions: sessionmaker[Session], source: Callable[[], HubEau] | None
    ) -> None:
        """source: opens the service, None to never ask it."""
        self.sessions = sessions
        self.source = source
        self.workers = ThreadPoolExecutor(WORKERS, thread_name_prefix="carafe")
        self.places = threading.BoundedSemaphore(WORKERS + WAITING)
        self.lock = threading.Lock()
        self.asked: list[datetime] = []
        self.stopping = threading.Event()

    def stop(self) -> None:
        self.stopping.set()
        self.workers.shutdown(wait=False, cancel_futures=True)

    def read(self, key: str, make: Make) -> Copy:
        """The copy of a key. make asks for it in the background when it is needed."""
        now = datetime.now(UTC)
        with self.sessions.begin() as session:
            row = session.get(CarafeCopy, key)
            if row is None:
                known = Copy("off")
            else:
                known = Copy(
                    "failed" if row.state == "failed" else "ready",
                    row.body,
                    row.fetched_at,
                )
                if row.used_on != now.date():
                    row.used_on = now.date()
                if row.state == "pending" and row.moved_at > now - STUCK:
                    return Copy(
                        "pending", row.body, row.fetched_at, row.done, row.total
                    )
                if row.state == "failed" and row.moved_at > now - AGAIN:
                    return known
                if (
                    row.state == "ready"
                    and row.reading == READING
                    and row.fetched_at
                    and row.fetched_at > now - FRESH
                ):
                    return known
        if self.source is None:
            return Copy("off", known.body, known.fetched_at)
        if not self.places.acquire(blocking=False):
            return Copy("busy", known.body, known.fetched_at)
        if not self.allowed(now):
            self.places.release()
            return Copy("busy", known.body, known.fetched_at)
        if not self.claim(key, now):
            # Somebody else has just asked.
            self.places.release()
            return Copy("pending", known.body, known.fetched_at)
        future = self.workers.submit(self.ask, key, make, self.source)
        # Also when it never starts, because the api stops.
        future.add_done_callback(lambda _: self.places.release())
        return Copy("pending", known.body, known.fetched_at)

    def allowed(self, now: datetime) -> bool:
        with self.lock:
            hour = now - timedelta(hours=1)
            self.asked = [moment for moment in self.asked if moment > hour]
            if len(self.asked) >= HOURLY:
                return False
            self.asked.append(now)
            return True

    def claim(self, key: str, now: datetime) -> bool:
        """Only one of the readers, and of the replicas, asks the question."""
        start = {"state": "pending", "moved_at": now, "done": 0, "total": 0}
        statement = (
            insert(CarafeCopy)
            .values(key=key, **start)
            .on_conflict_do_update(
                index_elements=[CarafeCopy.key],
                set_=start,
                where=or_(
                    CarafeCopy.state != "pending", CarafeCopy.moved_at < now - STUCK
                ),
            )
            .returning(CarafeCopy.key)
        )
        with self.sessions.begin() as session:
            return session.scalar(statement) is not None

    def ask(self, key: str, make: Make, source: Callable[[], HubEau]) -> None:
        def step(done: int, total: int) -> None:
            if self.stopping.is_set():
                raise Stopped
            self.note(key, done=done, total=total)

        client = source()
        try:
            body = make(client, step)
            self.note(
                key,
                state="ready",
                body=body,
                reading=READING,
                fetched_at=datetime.now(UTC),
            )
            self.clean()
        except Stopped:
            pass
        except SourceError as error:
            logger.warning("carafe: %s: %s", key, error)
            self.fail(key)
        except Exception:
            # A thread has nobody to tell: without this, the page would wait for nothing.
            logger.exception("carafe: %s", key)
            self.fail(key)
        finally:
            client.close()

    def note(self, key: str, **values: Any) -> None:
        statement = update(CarafeCopy).where(CarafeCopy.key == key)
        with self.sessions.begin() as session:
            session.execute(statement.values(moved_at=datetime.now(UTC), **values))

    def fail(self, key: str) -> None:
        try:
            self.note(key, state="failed")
        except SQLAlchemyError as error:
            logger.warning("carafe: %s: %s", key, error)

    def clean(self) -> None:
        """Deletes what nobody reads, and what is over the number to keep."""
        ranked = select(
            CarafeCopy.key,
            func.row_number()
            .over(order_by=(CarafeCopy.used_on.desc(), CarafeCopy.moved_at.desc()))
            .label("rank"),
        ).subquery()
        extra = select(ranked.c.key).where(ranked.c.rank > KEPT)
        old = CarafeCopy.used_on < date.today() - UNREAD
        with self.sessions.begin() as session:
            session.execute(
                delete(CarafeCopy)
                .where(or_(old, CarafeCopy.key.in_(extra)))
                .execution_options(synchronize_session=False)
            )
