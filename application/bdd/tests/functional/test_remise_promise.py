# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: PostgreSQL never promises the same equipment twice."""

import random
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, delete, func, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.remise import PROMISE, Hold, Item, Line, Loan, Shed

Sessions = sessionmaker[Session]
FAR = date(9999, 1, 1)


@pytest.fixture
def engine(database_url: str) -> Iterator[Engine]:
    engine = create_engine({"DATABASE_URL": database_url})
    yield engine
    engine.dispose()


@pytest.fixture
def sessions(engine: Engine) -> Sessions:
    return create_sessions(engine)


@pytest.fixture
def today(sessions: Sessions) -> date:
    with sessions() as session:
        found = session.scalars(select(func.remise_today())).one()
    assert isinstance(found, date)
    return found


def day(today: date, number: int) -> date:
    return today + timedelta(days=number)


def add_item(sessions: Sessions, stock: int) -> UUID:
    with sessions.begin() as session:
        shed = Shed(name="Shed", key_hash=uuid4().bytes)
        session.add(shed)
        session.flush()
        item = Item(shed_id=shed.id, name="Chairs", stock=stock)
        session.add(item)
        session.flush()
        return item.id


def promise(
    session: Session,
    items: dict[UUID, int],
    first: date,
    last: date,
    gone: bool = False,
) -> UUID:
    """Writes a loan, already gone or not."""
    shed_id = session.scalars(select(Item.shed_id).where(Item.id.in_(items))).first()
    loan = Loan(
        id=uuid4(), shed_id=shed_id, borrower="B", first_day=first, last_day=last
    )
    session.add(loan)
    session.flush()
    for item, count in items.items():
        session.add(
            Line(
                loan_id=loan.id,
                item_id=item,
                first_day=first,
                last_day=last,
                asked=count,
                held=count,
                went=count if gone else None,
            )
        )
    session.flush()
    return loan.id


def hold(item: UUID, quantity: int, since: date, until: date | None = None) -> Hold:
    return Hold(
        id=uuid4(),
        item_id=item,
        quantity=quantity,
        reason="dirty",
        since=since,
        until=until,
    )


def refused(error: DBAPIError) -> bool:
    diagnostic = getattr(error.orig, "diag", None)
    return getattr(diagnostic, "constraint_name", None) == PROMISE


def fits(sessions: Sessions, item: UUID, count: int, first: date, last: date) -> bool:
    """Whether a promise is accepted. It is kept."""
    try:
        with sessions.begin() as session:
            promise(session, {item: count}, first, last)
    except IntegrityError as error:
        assert refused(error), error
        return False
    return True


def test_periods_that_share_a_day_share_the_stock(
    sessions: Sessions, today: date
) -> None:
    item = add_item(sessions, 100)

    assert fits(sessions, item, 80, day(today, 1), day(today, 4))
    # The day of the return is still taken.
    assert not fits(sessions, item, 21, day(today, 4), day(today, 6))
    assert fits(sessions, item, 20, day(today, 4), day(today, 6))
    assert fits(sessions, item, 80, day(today, 5), day(today, 6))


def test_the_worst_day_counts_and_not_the_sum(sessions: Sessions, today: date) -> None:
    item = add_item(sessions, 100)
    assert fits(sessions, item, 60, day(today, 1), day(today, 2))
    assert fits(sessions, item, 70, day(today, 4), day(today, 5))

    # 130 are promised during this week, but never more than 70 on the same day.
    assert not fits(sessions, item, 31, day(today, 1), day(today, 7))
    assert fits(sessions, item, 30, day(today, 1), day(today, 7))


def test_what_is_late_stays_taken_until_it_is_back(
    sessions: Sessions, today: date
) -> None:
    item = add_item(sessions, 10)
    with sessions.begin() as session:
        loan = promise(session, {item: 4}, day(today, -5), day(today, -1), gone=True)

    assert not fits(sessions, item, 7, day(today, 300), day(today, 301))
    with sessions.begin() as session:
        session.execute(update(Line).where(Line.loan_id == loan).values(held=0, good=4))
    assert fits(sessions, item, 7, day(today, 300), day(today, 301))


def test_a_promise_that_nobody_took_ends_with_its_days(
    sessions: Sessions, today: date
) -> None:
    item = add_item(sessions, 10)
    with sessions.begin() as session:
        promise(session, {item: 10}, day(today, -5), day(today, -1))

    assert fits(sessions, item, 10, today, today)


@pytest.mark.parametrize(
    ("until", "later"), [(3, True), (None, False), (-1, False)], ids=str
)
def test_a_hold_lasts_until_its_day_or_until_it_is_lifted(
    sessions: Sessions, today: date, until: int | None, later: bool
) -> None:
    item = add_item(sessions, 10)
    with sessions.begin() as session:
        last = None if until is None else day(today, until)
        session.add(hold(item, 5, day(today, -9), last))

    assert not fits(sessions, item, 6, today, today)
    assert fits(sessions, item, 6, day(today, 4), day(today, 4)) is later


def test_a_fact_is_never_refused_nor_blocks_what_goes_on(
    sessions: Sessions, today: date
) -> None:
    item = add_item(sessions, 10)
    with sessions.begin() as session:
        loan = promise(session, {item: 10}, today, day(today, 2))
    with sessions.begin() as session:
        session.add(hold(item, 3, today))
        session.execute(update(Item).values(stock=9))

    # There are 4 too few: 6 go, and come back.
    with sessions.begin() as session:
        session.execute(update(Line).where(Line.loan_id == loan).values(held=6, went=6))
    assert not fits(sessions, item, 1, today, today)
    with sessions.begin() as session:
        session.execute(update(Line).where(Line.loan_id == loan).values(held=0, good=6))
    assert fits(sessions, item, 6, today, today)


def test_a_loan_only_grows_over_days_that_are_free(
    sessions: Sessions, today: date
) -> None:
    item = add_item(sessions, 10)
    with sessions.begin() as session:
        loan = promise(session, {item: 6}, day(today, 2), day(today, 3))
        promise(session, {item: 5}, day(today, 5), day(today, 6))
        promise(session, {item: 5}, today, today)
    days = {-1: Loan.first_day, 1: Loan.last_day}

    def move(side: int, number: int) -> None:
        with sessions.begin() as session:
            session.execute(
                update(Loan)
                .where(Loan.id == loan)
                .values({days[side]: day(today, number)})
            )

    move(1, 4)
    move(-1, 1)
    for side, number in ((1, 5), (-1, 0)):
        with pytest.raises(IntegrityError, match="not enough"):
            move(side, number)
    with sessions() as session:
        line = session.scalars(select(Line).where(Line.loan_id == loan)).one()
    assert (line.first_day, line.last_day) == (day(today, 1), day(today, 4))


@pytest.mark.parametrize("isolation", ["READ COMMITTED", "REPEATABLE READ"])
def test_requests_at_the_same_time_never_get_the_same_equipment(
    engine: Engine, sessions: Sessions, today: date, isolation: str
) -> None:
    """25 people ask for 7 chairs of 50, five at once: 7 of them get some, and no one more."""
    item = add_item(sessions, 50)
    together = create_sessions(engine.execution_options(isolation_level=isolation))
    start = threading.Barrier(5)
    outcomes: list[str] = []

    def ask(number: int) -> None:
        first = day(today, 1 + number % 3)
        for _ in range(5):
            start.wait(timeout=30)
            while True:
                try:
                    with together.begin() as session:
                        # A transaction that already saw the stock, as a careless one does.
                        session.execute(select(func.sum(Line.held))).all()
                        promise(session, {item: 7}, first, day(today, 4))
                    outcomes.append("promised")
                except IntegrityError as error:
                    assert refused(error), error
                    outcomes.append("refused")
                except DBAPIError as error:
                    state = getattr(error.orig, "sqlstate", None)
                    assert isolation == "REPEATABLE READ" and state == "40001", error
                    continue
                break

    with ThreadPoolExecutor(5) as pool:
        list(pool.map(ask, range(5)))

    assert sorted(outcomes) == ["promised"] * 7 + ["refused"] * 18
    with sessions() as session:
        assert session.scalar(select(func.sum(Line.held))) == 49


def test_the_peak_is_the_one_of_a_count_day_by_day(
    sessions: Sessions, today: date
) -> None:
    """Against the simplest count, over many random calendars."""
    chance = random.Random(8220)  # noqa: S311
    for _ in range(40):
        stock = chance.randint(5, 30)
        item = add_item(sessions, stock)
        taken: list[tuple[int, date, date]] = []
        with sessions.begin() as session:
            for _ in range(chance.randint(0, 3)):
                since = day(today, chance.randint(-5, 10))
                last = chance.choice([None, since + timedelta(chance.randint(0, 9))])
                count = chance.randint(1, 3)
                session.add(hold(item, count, since, last))
                over = last is None or last < today
                taken.append((count, since, FAR if over or not last else last))
        for _ in range(12):
            first = day(today, chance.randint(0, 20))
            last = first + timedelta(chance.randint(0, 8))
            count = chance.randint(1, stock)
            length = (last - first).days + 1
            worst = max(
                sum(q for q, a, b in taken if a <= first + timedelta(n) <= b)
                for n in range(length)
            )
            with sessions() as session:
                peak = session.scalars(
                    select(func.remise_peak(item, first, last))
                ).one()
            assert peak == worst
            accepted = fits(sessions, item, count, first, last)
            assert accepted == (worst + count <= stock)
            if accepted:
                taken.append((count, first, last))


def test_a_shed_takes_its_loans_with_it_but_a_lent_item_stays(
    sessions: Sessions, today: date
) -> None:
    item = add_item(sessions, 10)
    assert fits(sessions, item, 1, today, today)

    fails = pytest.raises(IntegrityError, match="fk_remise_line_item_id")
    with fails, sessions.begin() as session:
        session.execute(delete(Item).where(Item.id == item))
    with sessions.begin() as session:
        session.execute(delete(Shed))
        assert session.scalar(select(func.count(Line.id))) == 0


def test_the_trigger_is_what_refuses(sessions: Sessions, today: date) -> None:
    """Without it, the same test lets too much through."""
    item = add_item(sessions, 10)
    with sessions.begin() as session:
        session.execute(text("ALTER TABLE remise_line DISABLE TRIGGER remise_check"))

    assert fits(sessions, item, 10, today, today)
    assert fits(sessions, item, 10, today, today)
