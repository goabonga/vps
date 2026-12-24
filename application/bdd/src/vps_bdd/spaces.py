# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Who may use a Space, when it starts and when it stops: the rules, without the network.

Every decision is taken under the lock of the row of the Space, in one transaction:

- a request only runs with a lease, which is only given while the Space is ready;
- the Space only leaves this state for its stop when no lease is left;
- what a machine costs is counted before it is used, by periods of a few minutes. Without
  money for the next one, nothing more is served and the machine stops.

A process that dies leaves leases that end by themselves. The caller commits, and calls Hugging
Face after the commit: what is written comes before what is done.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import ceil
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from vps_bdd.models.inference import Space, Spending, Ticket

# A request that waits says it every second or so.
SILENCE = timedelta(seconds=15)
# How long a process is believed to be alive after its last sign.
KEEPER_LASTS = timedelta(seconds=30)
# Between the end of a lease and the end of what is paid.
MARGIN = timedelta(seconds=60)
# How often Hugging Face is asked about a Space that should not run, or that runs well.
CHECK = timedelta(seconds=60)
# Any number, the same for all who spend.
BUDGET_LOCK = 7_203_317

Action = Literal["start", "look", "pause", "check", "none"]


@dataclass(frozen=True)
class Rules:
    """A Space, as the settings describe it."""

    name: str
    # What an hour costs, in millionths of a dollar. Zero for free hardware.
    price: int = 0
    # How many requests at the same time.
    slots: int = 1
    # How many may wait.
    queue: int = 20
    # In seconds: without request before it stops, to start, and at most for a request.
    idle: int = 300
    start: int = 900
    lease: int = 180

    @property
    def period(self) -> timedelta:
        """What is paid at once: enough for a request that would come right away."""
        return max(timedelta(minutes=10), 2 * (timedelta(seconds=self.lease) + MARGIN))


@dataclass(frozen=True)
class Budget:
    """In millionths of a dollar. Zero, the default: nothing that is billed ever starts."""

    day: int = 0
    month: int = 0
    customer_day: int = 0
    customer_month: int = 0


class Refused(Exception):
    """Why a request is not served:

    - busy: too many wait already, or it was silent for too long;
    - budget: no money is left for a machine that is billed;
    - failed: the Space did not start, and is not tried again yet.
    """

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Turn:
    """Where a request is."""

    state: str
    # Its rank among the ones that wait, from 1. Zero once it runs.
    position: int
    lease_until: datetime | None = None
    # Whether this request answers for the start of the machine.
    woke: bool = False


def register(session: Session, names: Sequence[str]) -> None:
    """The rows that the locks are taken on."""
    for name in names:
        session.execute(insert(Space).values(name=name).on_conflict_do_nothing())


def locked(session: Session, name: str) -> Space:
    """The row of a Space, that nobody else changes until the end of the transaction."""
    query = select(Space).where(Space.name == name).with_for_update()
    options = {"populate_existing": True}
    space = session.scalars(query, execution_options=options).one_or_none()
    if space:
        return space
    # Its first request came before its keeper.
    register(session, [name])
    return session.scalars(query, execution_options=options).one()


def closed(
    session: Session,
    rules: Rules,
    space: Space,
    account: UUID,
    budget: Budget,
    now: datetime,
) -> str | None:
    """Why a stopped Space will not start for this customer, None when it will."""
    off = space.state in ("stopped", "stopping")
    if off and space.retry_at and space.retry_at > now:
        return "failed"
    if off and not affordable(session, rules, account, budget, now):
        return "budget"
    return None


def show(session: Session, name: str) -> Space | None:
    return session.get(Space, name)


def state_of(session: Session, name: str) -> str:
    return session.scalar(select(Space.state).where(Space.name == name)) or "stopped"


def busy(session: Session) -> set[str]:
    """The Spaces that somebody waits for, or that may run: their keepers must look now."""
    waited = select(Ticket.space_name)
    running = select(Space.name).where(Space.state != "stopped")
    return set(session.scalars(waited.union(running)))


def move(space: Space, state: str, now: datetime, detail: str = "") -> None:
    space.state = state
    space.state_since = now
    space.detail = detail[:200]


def tickets(
    session: Session, space: Space, now: datetime
) -> tuple[list[Ticket], list[Ticket]]:
    """The requests that run and the ones that wait. The dead ones are forgotten."""
    running, waiting = [], []
    query = select(Ticket).where(Ticket.space_name == space.name)
    for ticket in session.scalars(query.order_by(Ticket.created_at, Ticket.id)):
        if ticket.lease_until:
            if ticket.lease_until > now:
                running.append(ticket)
                continue
        elif ticket.beat_at > now - SILENCE:
            waiting.append(ticket)
            continue
        session.delete(ticket)
    session.flush()
    return running, waiting


# What a request asks.


def enter(
    session: Session, rules: Rules, account: UUID, budget: Budget, now: datetime
) -> UUID:
    """Takes a place in the queue of a Space."""
    space = locked(session, rules.name)
    _, waiting = tickets(session, space, now)
    if len(waiting) >= rules.queue:
        raise Refused("busy")
    if reason := closed(session, rules, space, account, budget, now):
        raise Refused(reason)
    ticket = Ticket(
        id=uuid4(),
        space_name=rules.name,
        account_id=account,
        created_at=now,
        beat_at=now,
    )
    session.add(ticket)
    session.flush()
    return ticket.id


def ask(
    session: Session, rules: Rules, ticket_id: UUID, budget: Budget, now: datetime
) -> Turn:
    """The turn of a request that waits. It runs when the answer holds a lease.

    One that is refused must leave.
    """
    space = locked(session, rules.name)
    ticket = session.get(Ticket, ticket_id, populate_existing=True)
    if ticket is None:
        # It was silent for too long, and lost its place.
        raise Refused("busy")
    if ticket.lease_until:
        return Turn(space.state, 0, ticket.lease_until)
    ticket.beat_at = now
    running, waiting = tickets(session, space, now)
    position = [one.id for one in waiting].index(ticket_id) + 1
    until = now + timedelta(seconds=rules.lease)
    if (
        space.state == "ready"
        and position <= rules.slots - len(running)
        and (not rules.price or (space.paid_until and space.paid_until >= until))
    ):
        ticket.lease_until = until
        space.used_at = now
        space.used_by = ticket.account_id
        woke = space.woken_by == ticket.account_id
        if woke:
            space.woken_by = None
        return Turn(space.state, 0, until, woke)
    if reason := closed(session, rules, space, ticket.account_id, budget, now):
        raise Refused(reason)
    return Turn(space.state, position)


def leave(session: Session, name: str, ticket_id: UUID, now: datetime) -> None:
    """The request ended, or was given up."""
    space = locked(session, name)
    ticket = session.get(Ticket, ticket_id, populate_existing=True)
    if ticket:
        if ticket.lease_until:
            space.used_at = now
            space.used_by = ticket.account_id
        session.delete(ticket)


# The money.


def cost(price: int, lasts: timedelta) -> int:
    """Hugging Face bills by the minute: one that began is counted."""
    return ceil(price * ceil(lasts.total_seconds() / 60) / 60)


def spent(
    session: Session, now: datetime, account: UUID | None = None
) -> tuple[int, int]:
    """What was counted today and this month (UTC), for all or for one customer."""
    day = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    query = select(
        func.coalesce(func.sum(Spending.micros).filter(Spending.starts_at >= day), 0),
        func.coalesce(func.sum(Spending.micros), 0),
    ).where(Spending.starts_at >= day.replace(day=1))
    if account:
        query = query.where(Spending.account_id == account)
    today, month = session.execute(query).one()
    return int(today), int(month)


def affordable(
    session: Session,
    rules: Rules,
    account: UUID | None,
    budget: Budget,
    now: datetime,
) -> bool:
    """Whether one more period fits in the four limits."""
    if not rules.price:
        return True
    more = cost(rules.price, rules.period)
    today, month = spent(session, now)
    if today + more > budget.day or month + more > budget.month:
        return False
    if account is None:
        return True
    today, month = spent(session, now, account)
    return today + more <= budget.customer_day and month + more <= budget.customer_month


def pay(
    session: Session,
    rules: Rules,
    space: Space,
    account: UUID | None,
    budget: Budget,
    now: datetime,
) -> bool:
    """Counts one more period, unless it does not fit. Two Spaces at once wait here."""
    if not rules.price:
        return True
    session.execute(select(func.pg_advisory_xact_lock(BUDGET_LOCK)))
    if not affordable(session, rules, account, budget, now):
        return False
    starts_at = max(now, space.paid_until or now)
    assert space.run_id  # noqa: S101 - only a Space that started spends
    session.add(
        Spending(
            space_name=rules.name,
            run_id=space.run_id,
            account_id=account,
            starts_at=starts_at,
            ends_at=starts_at + rules.period,
            micros=cost(rules.price, rules.period),
        )
    )
    space.paid_until = starts_at + rules.period
    session.flush()
    return True


def settle(session: Session, rules: Rules, space: Space, now: datetime) -> None:
    """Once stopped, counts what was really used: less than what was set aside, or more."""
    if not rules.price or not space.run_id or not space.started_at:
        return
    session.execute(select(func.pg_advisory_xact_lock(BUDGET_LOCK)))
    left = cost(rules.price, now - space.started_at)
    query = select(Spending).where(Spending.run_id == space.run_id)
    for period in session.scalars(query.order_by(Spending.starts_at)):
        period.micros = min(period.micros, left)
        left -= period.micros
    if left > 0:
        # Hugging Face did not stop when it was asked to: this too was billed.
        session.add(
            Spending(
                space_name=rules.name,
                run_id=space.run_id,
                starts_at=min(now, space.paid_until or now),
                ends_at=now,
                micros=left,
            )
        )
    session.flush()


# What the keeper decides.


def claim(session: Session, name: str, keeper: str, now: datetime) -> bool:
    """One process at a time decides for a Space. Another one takes over when it is silent."""
    taken = (
        update(Space)
        .where(
            Space.name == name,
            (Space.keeper == keeper)
            | Space.keeper_until.is_(None)
            | (Space.keeper_until < now),
        )
        .values(keeper=keeper, keeper_until=now + KEEPER_LASTS)
        .returning(Space.name)
    )
    return session.scalar(taken) is not None


def decide(session: Session, rules: Rules, budget: Budget, now: datetime) -> Action:
    """Moves the Space to its next state, and says what to ask Hugging Face."""
    space = locked(session, rules.name)
    running, waiting = tickets(session, space, now)
    due = not space.checked_at or space.checked_at <= now - CHECK
    if space.state == "stopped":
        if waiting and not (space.retry_at and space.retry_at > now):
            space.run_id = uuid4()
            space.paid_until = None
            # The first request that may still be paid for.
            for ticket in waiting:
                if pay(session, rules, space, ticket.account_id, budget, now):
                    space.started_at = now
                    space.used_by = space.woken_by = ticket.account_id
                    move(space, "starting", now)
                    return "start"
            space.run_id = None
        return "check" if due else "none"
    if space.state == "stopping":
        return "pause"
    if space.state == "starting":
        if now >= space.state_since + timedelta(seconds=rules.start):
            fail(space, now, "it did not start in time")
            return "pause"
        return "look" if keep_paying(session, rules, space, budget, now) else "pause"
    # Ready, or draining.
    since = max(space.used_at or space.state_since, space.state_since)
    unused = now >= since + timedelta(seconds=rules.idle)
    if space.state == "ready" and not running and not waiting and unused:
        move(space, "stopping", now)
        return "pause"
    if space.state == "ready" and not keep_paying(session, rules, space, budget, now):
        return "pause" if space.state == "stopping" else "none"
    if space.state == "draining" and not running:
        move(space, "stopping", now, space.detail)
        return "pause"
    return "check" if due else "none"


def keep_paying(
    session: Session, rules: Rules, space: Space, budget: Budget, now: datetime
) -> bool:
    """Pays the next period while the current one still holds a whole request."""
    if not rules.price:
        return True
    needed = now + timedelta(seconds=rules.lease)
    if space.paid_until and space.paid_until >= needed + MARGIN:
        return True
    if pay(session, rules, space, space.used_by, budget, now):
        return True
    # The customer has nothing left. Another one who waits may still pay.
    others = select(Ticket.account_id).where(
        Ticket.space_name == space.name, Ticket.lease_until.is_(None)
    )
    for account in session.scalars(others.distinct()).all():
        if pay(session, rules, space, account, budget, now):
            space.used_by = account
            return True
    if space.paid_until and space.paid_until >= needed:
        return True
    move(space, "draining" if space.state == "ready" else "stopping", now, "budget")
    return False


def fail(space: Space, now: datetime, detail: str) -> None:
    """Stops it, and waits longer after each failure before another start."""
    space.failures += 1
    wait = min(30 * 2 ** (space.failures - 1), 3600)
    space.retry_at = now + timedelta(seconds=wait)
    move(space, "stopping", now, detail)


# What the keeper saw.


def answered(session: Session, rules: Rules, now: datetime) -> bool:
    """The Space answers: the requests may go in."""
    space = locked(session, rules.name)
    if space.state != "starting":
        return False
    space.start_seconds = round((now - space.state_since).total_seconds())
    space.failures = 0
    space.retry_at = None
    space.checked_at = now
    move(space, "ready", now)
    return True


def broke(session: Session, rules: Rules, now: datetime, detail: str) -> None:
    """The Space failed: what ran on it is lost, and it is stopped."""
    space = locked(session, rules.name)
    if space.state in ("starting", "ready", "draining"):
        fail(space, now, detail)


def paused(session: Session, rules: Rules, now: datetime) -> None:
    """Hugging Face confirms that nothing runs, so that nothing is billed."""
    space = locked(session, rules.name)
    space.checked_at = now
    if space.state == "stopping":
        settle(session, rules, space, now)
        space.run_id = space.started_at = space.paid_until = None
        move(space, "stopped", now, space.detail)


def found_running(session: Session, rules: Rules, now: datetime) -> bool:
    """It runs although it should not: somebody started it, or a stop was lost."""
    space = locked(session, rules.name)
    if space.state != "stopped":
        return False
    # It is counted from the last time that it was seen stopped.
    space.run_id = uuid4()
    space.started_at = space.checked_at or now
    space.paid_until = None
    move(space, "stopping", now, "it ran without being asked")
    return True


def checked(session: Session, name: str, now: datetime) -> None:
    locked(session, name).checked_at = now


# What the watchdog decides, in a process of its own.


def abandoned(session: Session, name: str, price: int, now: datetime) -> bool:
    """Whether a Space that runs must be stopped, because nobody looks after it any more."""
    space = session.scalars(
        select(Space).where(Space.name == name).with_for_update(),
        execution_options={"populate_existing": True},
    ).one_or_none()
    if space is None:
        return True
    kept = bool(space.keeper_until and space.keeper_until > now - MARGIN)
    running, _ = tickets(session, space, now)
    if space.state in ("starting", "ready", "draining"):
        paid = not price or bool(space.paid_until and space.paid_until > now)
        if paid and (kept or running):
            return False
        move(space, "stopping", now, "stopped by the watchdog")
        return True
    # The keeper is stopping it, or will see it at its next check.
    return not kept or space.state_since < now - 5 * MARGIN


def forget(session: Session, before: datetime) -> None:
    """Deletes the old spending: two months are enough for the limits and the page."""
    session.execute(delete(Spending).where(Spending.ends_at < before))
