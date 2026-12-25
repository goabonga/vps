# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The rules of the Spaces, on a real PostgreSQL: the money, the leases, and a storm."""

import random
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from vps_bdd import spaces
from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.chevetre import Account
from vps_bdd.models.inference import Space, Spending, Ticket
from vps_bdd.spaces import Budget, Refused, Rules

START = datetime(2027, 3, 10, 9, 0, tzinfo=UTC)
# A dollar an hour, in periods of ten minutes.
PAID = Rules("photo", price=1_000_000, slots=1, idle=300, start=600, lease=180)
PERIOD = spaces.cost(PAID.price, PAID.period)
RICH = Budget(*[100_000_000] * 4)


@pytest.fixture
def sessions(database_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine({"DATABASE_URL": database_url})
    made = create_sessions(engine)
    with made.begin() as session:
        spaces.register(session, ["photo", "chat"])
    yield made
    engine.dispose()


@pytest.fixture
def customers(sessions: sessionmaker[Session]) -> list[UUID]:
    accounts = [uuid4() for _ in range(4)]
    with sessions.begin() as session:
        for number, account in enumerate(accounts):
            session.add(Account(id=account, email=f"{number}@customer.example"))
    return accounts


class World:
    """A Space, its keeper, and a clock that the test moves."""

    def __init__(self, sessions: sessionmaker[Session], budget: Budget = RICH) -> None:
        self.sessions = sessions
        self.budget = budget
        self.now = START

    def after(self, seconds: float) -> "World":
        self.now += timedelta(seconds=seconds)
        return self

    def enter(self, account: UUID, rules: Rules = PAID) -> UUID:
        with self.sessions.begin() as session:
            return spaces.enter(session, rules, account, self.budget, self.now)

    def ask(self, ticket: UUID, rules: Rules = PAID) -> spaces.Turn:
        with self.sessions.begin() as session:
            return spaces.ask(session, rules, ticket, self.budget, self.now)

    def leave(self, ticket: UUID) -> None:
        with self.sessions.begin() as session:
            spaces.leave(session, "photo", ticket, self.now)

    def decide(self, rules: Rules = PAID) -> str:
        with self.sessions.begin() as session:
            spaces.claim(session, rules.name, "keeper", self.now)
            return spaces.decide(session, rules, self.budget, self.now)

    def answered(self, rules: Rules = PAID) -> None:
        with self.sessions.begin() as session:
            assert spaces.answered(session, rules, self.now)

    def paused(self, rules: Rules = PAID) -> None:
        with self.sessions.begin() as session:
            spaces.paused(session, rules, self.now)

    def abandoned(self) -> bool:
        with self.sessions.begin() as session:
            return spaces.abandoned(session, "photo", PAID.price, self.now)

    @property
    def space(self) -> Space:
        with self.sessions() as session:
            space = session.get(Space, "photo")
            assert space
            return space

    @property
    def spent(self) -> int:
        with self.sessions() as session:
            return spaces.spent(session, self.now)[1]

    def running(self, account: UUID) -> UUID:
        """A request that runs on a Space that has just started."""
        ticket = self.enter(account)
        assert self.decide() == "start"
        self.after(60).answered()
        assert self.ask(ticket).lease_until
        return ticket


@pytest.fixture
def world(sessions: sessionmaker[Session]) -> World:
    return World(sessions)


def test_a_space_starts_for_a_request_and_stops_after_it(
    world: World, customers: list[UUID]
) -> None:
    assert world.decide() == "check"
    ticket = world.enter(customers[0])
    assert (world.ask(ticket).state, world.ask(ticket).position) == ("stopped", 1)
    assert world.decide() == "start"
    assert world.ask(ticket).lease_until is None
    assert world.after(10).decide() == "look"
    world.after(50).answered()
    lease = world.ask(ticket).lease_until
    assert lease == world.now + timedelta(seconds=PAID.lease)
    assert world.space.start_seconds == 60
    world.after(100).leave(ticket)
    assert world.after(PAID.idle - 1).decide() != "pause"
    assert world.after(1).decide() == "pause"
    world.after(5).paused()
    assert world.space.state == "stopped"
    # 466 seconds are billed as 8 minutes, not as the period that was set aside.
    assert world.spent == spaces.cost(PAID.price, timedelta(minutes=8))


def test_a_space_does_not_stop_under_a_request(
    world: World, customers: list[UUID]
) -> None:
    world.running(customers[0])
    for _ in range(PAID.lease // 10 - 1):
        assert world.after(10).decide() != "pause"
    assert world.space.state == "ready"


def test_the_requests_run_in_their_order(world: World, customers: list[UUID]) -> None:
    first = world.enter(customers[0])
    second = world.after(1).enter(customers[1])
    world.decide()
    world.after(1).answered()
    assert world.ask(second).position == 2
    assert world.ask(first).lease_until
    assert world.ask(second).lease_until is None
    world.leave(first)
    assert world.ask(second).lease_until


def test_the_queue_has_an_end(world: World, customers: list[UUID]) -> None:
    rules = Rules("photo", queue=2)
    world.enter(customers[0], rules)
    world.enter(customers[1], rules)
    with pytest.raises(Refused, match="busy"):
        world.enter(customers[2], rules)
    # The ones that gave up without a word leave their place.
    world.after(20).enter(customers[2], rules)


def test_nothing_paid_starts_by_default(world: World, customers: list[UUID]) -> None:
    world.budget = Budget()
    with pytest.raises(Refused, match="budget"):
        world.enter(customers[0])
    assert world.enter(customers[0], Rules("chat"))


@pytest.mark.parametrize("limit", ["day", "month", "customer_day", "customer_month"])
def test_each_limit_stops_a_start(
    world: World, customers: list[UUID], limit: str
) -> None:
    values = {
        name: 100 * PERIOD
        for name in ("day", "month", "customer_day", "customer_month")
    }
    world.budget = Budget(**{**values, limit: PERIOD - 1})
    with pytest.raises(Refused, match="budget"):
        world.enter(customers[0])
    world.budget = Budget(**{**values, limit: PERIOD})
    world.running(customers[0])


def test_the_limit_of_a_customer_is_not_the_one_of_another(
    world: World, customers: list[UUID]
) -> None:
    world.budget = Budget(100 * PERIOD, 100 * PERIOD, PERIOD, PERIOD)
    world.leave(world.running(customers[0]))
    # The second period is for the customer who comes, not for the one who is over.
    second = world.after(290).enter(customers[1])
    for _ in range(10):
        world.after(10).ask(second)
        assert world.decide() != "pause"
    assert world.ask(second).lease_until


def test_without_money_the_request_ends_and_the_space_stops(
    world: World, customers: list[UUID]
) -> None:
    world.budget = Budget(*[PERIOD] * 4)
    ticket = world.running(customers[0])
    world.leave(ticket)
    # The period ends at 600: a request of 180 seconds may still begin at 420.
    last = world.after(350).enter(customers[0])
    assert world.ask(last).lease_until
    late = world.after(20).enter(customers[0])
    assert world.decide() != "pause"
    assert world.space.state == "draining"
    assert world.ask(late).lease_until is None
    world.after(100).leave(last)
    assert world.decide() == "pause"
    world.paused()
    with pytest.raises(Refused, match="budget"):
        world.enter(customers[0])
    assert world.spent <= PERIOD


def test_two_spaces_do_not_spend_the_same_money(
    sessions: sessionmaker[Session], customers: list[UUID]
) -> None:
    world = World(sessions, Budget(*[PERIOD] * 4))
    chat = Rules("chat", price=PAID.price)
    world.enter(customers[0])
    world.enter(customers[1], chat)
    found: list[str] = []
    threads = [
        threading.Thread(target=lambda rules=rules: found.append(world.decide(rules)))
        for rules in (PAID, chat)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert found.count("start") == 1
    assert world.spent == PERIOD


def test_a_space_that_does_not_start_is_stopped_and_tried_later(
    world: World, customers: list[UUID]
) -> None:
    ticket = world.enter(customers[0])
    world.decide()
    for _ in range(59):
        world.after(10).ask(ticket)
        assert world.decide() == "look"
    assert world.after(10).decide() == "pause"
    world.paused()
    with pytest.raises(Refused, match="failed"):
        world.ask(ticket)
    world.leave(ticket)
    world.after(31).enter(customers[0])
    assert world.decide() == "start"
    assert world.space.failures == 1


def test_what_was_billed_after_a_stop_is_counted(
    world: World, customers: list[UUID]
) -> None:
    world.leave(world.running(customers[0]))
    world.after(PAID.idle).decide()
    # Hugging Face does not answer for an hour.
    world.after(3600)
    assert world.decide() == "pause"
    world.paused()
    assert world.spent == spaces.cost(PAID.price, timedelta(seconds=3960))


def test_a_space_that_runs_by_itself_is_stopped_and_counted(world: World) -> None:
    world.decide()
    world.paused()
    with world.after(120).sessions.begin() as session:
        assert spaces.found_running(session, PAID, world.now)
    assert world.decide() == "pause"
    world.paused()
    assert world.spent == spaces.cost(PAID.price, timedelta(minutes=2))


def test_the_watchdog_leaves_what_is_looked_after(
    world: World, customers: list[UUID]
) -> None:
    world.running(customers[0])
    world.decide()
    assert not world.after(50).abandoned()


def test_the_watchdog_stops_what_a_dead_gateway_left(
    world: World, customers: list[UUID]
) -> None:
    """The process that kept the Space and the one of the request are dead."""
    world.running(customers[0])
    world.decide()
    # The lease may be the one of another process, which is alive.
    assert not world.after(100).abandoned()
    assert world.after(100).abandoned()
    assert world.space.state == "stopping"
    assert world.decide() == "pause"


def test_the_watchdog_stops_what_is_not_paid(
    world: World, customers: list[UUID]
) -> None:
    world.running(customers[0])
    world.after(PAID.period.total_seconds())
    with world.sessions.begin() as session:
        spaces.claim(session, "photo", "keeper", world.now)
    assert world.abandoned()


def test_another_keeper_takes_over(world: World) -> None:
    def claim(name: str) -> bool:
        with world.sessions.begin() as session:
            return spaces.claim(session, "photo", name, world.now)

    assert claim("one")
    assert not claim("two")
    world.after(20)
    assert claim("one")
    world.after(25)
    assert not claim("two")
    world.after(6)
    assert claim("two")
    assert not claim("one")


class Machine:
    """What Hugging Face would run. It knows when it is paused under a request."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.on = False
        self.starts = 0
        self.leases: dict[UUID, datetime] = {}
        self.wrong: list[str] = []

    def start(self) -> None:
        with self.lock:
            if self.on:
                self.wrong.append("started twice")
            self.on = True
            self.starts += 1

    def pause(self, now: datetime) -> None:
        with self.lock:
            if any(until > now for until in self.leases.values()):
                self.wrong.append("paused under a request")
            self.on = False

    def run(self, ticket: UUID, until: datetime) -> None:
        with self.lock:
            if not self.on:
                self.wrong.append("a request on a machine that is off")
            self.leases[ticket] = until

    def end(self, ticket: UUID) -> None:
        with self.lock:
            self.leases.pop(ticket, None)


def test_a_storm_of_requests_and_of_crashes(
    sessions: sessionmaker[Session], customers: list[UUID]
) -> None:
    """Two keepers, three clients that sometimes die, and a clock two hundred times faster."""
    rules = Rules("photo", price=1_000_000, slots=2, idle=30, start=600, lease=120)
    began = time.monotonic()
    machine = Machine()
    over, quiet = threading.Event(), threading.Event()
    failures: list[BaseException] = []

    def now() -> datetime:
        return START + timedelta(seconds=200 * (time.monotonic() - began))

    def client(seed: int) -> None:
        chance = random.Random(seed)  # noqa: S311
        while not over.is_set():
            if quiet.is_set():
                time.sleep(0.01)
                continue
            account = chance.choice(customers)
            try:
                with sessions.begin() as session:
                    ticket = spaces.enter(session, rules, account, RICH, now())
                while True:
                    with sessions.begin() as session:
                        turn = spaces.ask(session, rules, ticket, RICH, now())
                        if turn.lease_until:
                            # Under the lock, as nothing is lost between the two.
                            machine.run(ticket, turn.lease_until)
                    if turn.lease_until or over.is_set():
                        break
                    time.sleep(0.01)
            except Refused:
                continue
            time.sleep(chance.random() / 10)
            if chance.random() < 0.2:
                # It dies: its lease ends by itself.
                continue
            machine.end(ticket)
            with sessions.begin() as session:
                spaces.leave(session, "photo", ticket, now())
            time.sleep(chance.random() / 3)

    def keeper(name: str) -> None:
        chance = random.Random(name)  # noqa: S311
        while not (over.is_set() and not machine.on):
            with sessions.begin() as session:
                if not spaces.claim(session, "photo", name, now()):
                    continue
                action = spaces.decide(session, rules, RICH, now())
            if chance.random() < 0.05:
                # It dies after the commit, before it calls Hugging Face.
                time.sleep(0.2)
                continue
            with sessions.begin() as session:
                if action == "start":
                    machine.start()
                elif action == "look":
                    if not machine.on:
                        machine.start()
                    spaces.answered(session, rules, now())
                elif action == "pause":
                    machine.pause(now())
                    spaces.paused(session, rules, now())
            time.sleep(0.005)

    def watched(work: threading.Thread) -> threading.Thread:
        work.start()
        return work

    def guard(target: object, argument: object) -> None:
        try:
            target(argument)  # type: ignore[operator]
        except BaseException as error:
            failures.append(error)

    threads = [
        watched(threading.Thread(target=guard, args=one))
        for one in [
            *((client, seed) for seed in range(3)),
            *((keeper, name) for name in ("one", "two")),
        ]
    ]
    for _ in range(4):
        time.sleep(1)
        # Long enough for the leases of the dead to end, and for the Space to stop.
        quiet.set()
        time.sleep(1)
        quiet.clear()
    over.set()
    for thread in threads:
        thread.join(30)
        assert not thread.is_alive()
    assert not failures
    assert machine.wrong == []
    assert machine.starts >= 2
    assert not machine.on
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Ticket)) is not None
        periods = session.scalars(select(Spending)).all()
        assert len({period.run_id for period in periods}) == machine.starts
