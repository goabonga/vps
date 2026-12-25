# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Who calls, what the plan still holds, and what a request costs.

What a request may cost at most is set aside before it runs, and given back once it is known.
The two are single updates of one row: requests at the same time cannot pass the limit.
"""

import secrets
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from vps_api.chevetre import billing, ledger
from vps_api.chevetre.accounts import digest, now
from vps_api.chevetre.context import Context
from vps_api.inference import moderation
from vps_api.inference.catalogue import CREDIT
from vps_api.inference.errors import ApiError
from vps_api.inference.settings import Settings
from vps_bdd.models.chevetre import Account
from vps_bdd.models.inference import Allowance, Calls, Key, Usage

PREFIX = "llm_"
KEYS = 20
# A request that never ended: its process died. What it set aside is given back.
LOST = timedelta(minutes=30)
# The history that the page shows.
HISTORY = timedelta(days=400)
OWNER_PER_MINUTE = 120


@dataclass(frozen=True)
class Caller:
    """An account that may use the api now, with the rights of its plan."""

    account: UUID
    owner: bool
    plan: str
    # Thousandths of a credit in a month.
    limit: int
    per_minute: int
    # The month that is counted, and its end.
    starts_at: datetime
    ends_at: datetime
    key: UUID | None = None
    key_limit: int | None = None


def month_later(start: datetime, months: int) -> datetime:
    """The same day of another month, or its last day."""
    count = start.month - 1 + months
    year, month = start.year + count // 12, count % 12 + 1
    first_of_next = date(year + month // 12, month % 12 + 1, 1)
    last = (first_of_next - timedelta(days=1)).day
    return start.replace(year=year, month=month, day=min(start.day, last))


def month_of(start: datetime, end: datetime, at: datetime) -> tuple[datetime, datetime]:
    """The month of a period that is paid, one or twelve, in which a moment is.

    After the end, it stays the last one: a renewal that is late to come gives nothing yet.
    """
    months = 0
    while month_later(start, months + 1) <= at and month_later(start, months + 1) < end:
        months += 1
    return month_later(start, months), min(month_later(start, months + 1), end)


def caller_of(
    session: Session, shared: Context, settings: Settings, account: Account
) -> Caller:
    """What the account may use. Refuses the one that did not pay."""
    moderation.check(session, account.id)
    if account.email in settings.owners:
        start = now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        return Caller(
            account.id,
            True,
            "owner",
            settings.owner_credits * CREDIT,
            OWNER_PER_MINUTE,
            start,
            month_later(start, 1),
        )
    access = ledger.checked(session, shared, account.id)
    subscription = access.subscription
    if access.state == "unpaid":
        raise ApiError(402, "payment_missing", "a payment is missing, see your account")
    if not access.opens or not subscription:
        raise ApiError(402, "no_subscription", "a subscription is needed")
    if billing.must_ask(access):
        text = "first ask in your account for the service to begin at once"
        raise ApiError(403, "not_begun", text)
    plan = shared.settings.plan_of(subscription.price_id)
    if not plan:
        raise ApiError(402, "no_plan", "this subscription is not one of the plans")
    start, end = month_of(subscription.period_start, subscription.period_end, now())
    return Caller(
        account.id, False, plan.name, plan.credits * CREDIT, plan.per_minute, start, end
    )


# The keys.


def new_key(
    session: Session, account: UUID, name: str, monthly_limit: int | None
) -> tuple[Key, str]:
    """A key and its secret, which is never shown again."""
    # Two requests at once wait for each other.
    session.get(Account, account, with_for_update=True)
    alive = select(func.count()).select_from(Key)
    alive = alive.where(Key.account_id == account, Key.revoked_at.is_(None))
    if (session.scalar(alive) or 0) >= KEYS:
        raise ApiError(409, "too_many_keys", f"{KEYS} keys at most, revoke one first")
    secret = PREFIX + secrets.token_urlsafe(32)
    key = Key(
        id=uuid4(),
        account_id=account,
        name=name,
        key_hash=digest(secret),
        hint=secret[-4:],
        monthly_limit=monthly_limit,
    )
    session.add(key)
    session.flush()
    return key, secret


def authenticate(
    session: Session, shared: Context, settings: Settings, authorization: str
) -> Caller:
    """The caller of a key."""
    scheme, _, secret = authorization.partition(" ")
    if scheme.lower() != "bearer" or not secret.strip():
        raise ApiError(
            401, "no_api_key", "send your key: Authorization: Bearer llm_..."
        )
    key = session.scalars(
        select(Key).where(Key.key_hash == digest(secret.strip()))
    ).one_or_none()
    if not key or key.revoked_at:
        raise ApiError(
            401, "invalid_api_key", "this key does not exist, or was revoked"
        )
    account = session.get_one(Account, key.account_id)
    caller = caller_of(session, shared, settings, account)
    if key.used_on != (today := now().date()):
        key.used_on = today
    values = {**vars(caller), "key": key.id, "key_limit": key.monthly_limit}
    return Caller(**values)


def count_call(session: Session, caller: Caller) -> None:
    """One more request in this minute, for all the keys of the account."""
    minute = now().replace(second=0, microsecond=0)
    one = insert(Calls).values(account_id=caller.account, minute=minute, count=1)
    count = session.scalar(
        one.on_conflict_do_update(
            index_elements=[Calls.account_id, Calls.minute],
            set_={"count": Calls.count + 1},
        ).returning(Calls.count)
    )
    if (count or 0) > caller.per_minute:
        text = f"{caller.per_minute} requests in a minute at most"
        raise ApiError(429, "rate_limit_exceeded", text, retry_after=61 - now().second)


# The credits.


def reserve(session: Session, caller: Caller, model: str, amount: int) -> UUID:
    """Sets aside what the request may cost at most, or refuses it."""
    owners = [(caller.account, caller.limit, "your plan")]
    if caller.key and caller.key_limit is not None:
        owners.append((caller.key, caller.key_limit, "this key"))
    for owner, limit, whose in owners:
        first = insert(Allowance).values(
            owner_id=owner,
            starts_at=caller.starts_at,
            account_id=caller.account,
            used=0,
        )
        session.execute(first.on_conflict_do_nothing())
        taken = (
            update(Allowance)
            .where(
                Allowance.owner_id == owner,
                Allowance.starts_at == caller.starts_at,
                Allowance.used + amount <= limit,
            )
            .values(used=Allowance.used + amount)
            .returning(Allowance.used)
        )
        if session.scalar(taken) is None:
            until = f"{caller.ends_at:%Y-%m-%d %H:%M} UTC"
            text = (
                f"the credits of {whose} are used up until {until}. Nothing is charged"
            )
            raise ApiError(429, "insufficient_quota", text)
    usage = Usage(
        id=uuid4(),
        account_id=caller.account,
        key_id=caller.key,
        starts_at=caller.starts_at,
        model=model,
        amount=amount,
        created_at=now(),
    )
    session.add(usage)
    session.flush()
    return usage.id


@dataclass
class Bill:
    """What became of a request."""

    state: str = "failed"
    # The request, then the start of the machine when this request answers for it.
    amount: int = 0
    start: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    waited_ms: int = 0
    took_ms: int = 0
    error: str = ""

    @property
    def total(self) -> int:
        """Nothing for a request that failed, whatever it started."""
        return 0 if self.state == "failed" else self.amount + self.start


def settle(session: Session, usage_id: UUID, bill: Bill) -> int:
    """Charges what the request really cost, once, and never more than what was set aside."""
    usage = session.get(Usage, usage_id, with_for_update=True, populate_existing=True)
    if not usage or usage.state != "reserved":
        return 0
    amount = min(bill.total, usage.amount)
    back = usage.amount - amount
    if back:
        owners = [usage.account_id, *([usage.key_id] if usage.key_id else [])]
        # In the order of reserve: two rows that are taken in two orders would wait forever.
        for owner in owners:
            session.execute(
                update(Allowance)
                .where(
                    Allowance.owner_id == owner,
                    Allowance.starts_at == usage.starts_at,
                )
                .values(used=func.greatest(Allowance.used - back, 0))
            )
    usage.state = bill.state
    usage.amount = amount
    usage.ended_at = now()
    usage.input_tokens = bill.input_tokens
    usage.output_tokens = bill.output_tokens
    usage.waited_ms = bill.waited_ms
    usage.took_ms = bill.took_ms
    usage.error = bill.error
    return amount


def used(session: Session, owner: UUID, starts_at: datetime) -> int:
    return (
        session.scalar(
            select(Allowance.used).where(
                Allowance.owner_id == owner, Allowance.starts_at == starts_at
            )
        )
        or 0
    )


def sweep(session: Session) -> int:
    """Gives back what the requests of a dead process set aside, and forgets what is old."""
    lost = select(Usage.id).where(
        Usage.state == "reserved", Usage.created_at < now() - LOST
    )
    count = 0
    for usage in session.scalars(lost.limit(100)).all():
        settle(session, usage, Bill(error="lost"))
        count += 1
    old = now() - HISTORY
    session.execute(delete(Calls).where(Calls.minute < now() - timedelta(hours=1)))
    session.execute(delete(Usage).where(Usage.created_at < old))
    moderation.forget(session)
    session.execute(delete(Allowance).where(Allowance.starts_at < old))
    return count
