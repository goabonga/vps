# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The email addresses of an account: the ones that it uses, and the ones that it left.

The oldest ones are believed first: who steals an account can only add an address after the
ones of its owner.
"""

from datetime import timedelta

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from vps_auth.models import Account, Address, Link
from vps_auth.service import Service

# How long a recovery takes back what somebody else may have added: the emails that warn say
# it. A second factor only protects from who reads the emails once it is older than that.
REGRET = timedelta(days=3)
# Each one is one more mailbox that opens the account.
MOST = 5


def account_of(db: Session, email: str) -> Account | None:
    """The account that uses this address."""
    query = select(Account).join(Address, Address.account_id == Account.id)
    return db.scalar(query.where(Address.email == email, Address.left_at.is_(None)))


def used(db: Session, account: Account) -> list[Address]:
    """The ones that are confirmed, the oldest one first."""
    query = select(Address).where(Address.account_id == account.id)
    query = query.where(Address.left_at.is_(None)).order_by(Address.id)
    return list(db.scalars(query))


def emails(db: Session, account: Account) -> list[str]:
    """The default one first."""
    known = [address.email for address in used(db, account)]
    return sorted(known, key=lambda email: email != account.email)


def find(db: Session, account: Account, email: str) -> Address | None:
    query = select(Address).where(Address.account_id == account.id)
    return db.scalar(query.where(Address.email == email))


def older(
    service: Service, db: Session, account: Account, address: Address
) -> list[str]:
    """The ones that came before this one, and that still recover the account."""
    left = Address.left_at
    query = select(Address.email).where(
        Address.account_id == account.id,
        Address.id < address.id,
        or_(left.is_(None), left > service.now() - REGRET),
    )
    return list(db.scalars(query))


def must_wait(
    service: Service, db: Session, account: Account, address: Address
) -> bool:
    """An address that was just added does not take the account back, while an older one can.

    Else who had the password for a moment adds one, and a new password does not stop them.
    Nor does it when they also remove the older one.
    """
    return is_recent(service, address) and bool(older(service, db, account, address))


def is_recent(service: Service, address: Address) -> bool:
    return address.added_at > service.now() - REGRET


def leave(
    service: Service,
    db: Session,
    account: Account,
    address: Address,
    at_once: bool,
    caller: str | None,
) -> bool:
    """Whether it still recovers the account for some days: somebody else may remove it.

    Not a recent one while an older one is used: that one is enough. When the older one was
    removed too, both keep their days, and the recent one still waits.
    """
    before = any(other.id < address.id for other in used(db, account))
    keeps = not at_once and not (is_recent(service, address) and before)
    if keeps:
        address.left_at = service.now()
    else:
        ended = Link.account_id == account.id, Link.email == address.email
        db.execute(delete(Link).where(*ended))
        db.delete(address)
    db.flush()
    service.record(db, "email-removed", account.id, address=caller)
    return keeps


def give(service: Service, db: Session, account: Account, email: str) -> None:
    """The database refuses it when another account uses this address.

    One that comes back keeps its rank.
    """
    if known := find(db, account, email):
        known.left_at = None
    else:
        db.add(Address(account_id=account.id, email=email, added_at=service.now()))
    db.flush()


def former(service: Service, db: Session, account: Account) -> list[Address]:
    """The ones that it left, and that still recover it."""
    query = select(Address).where(Address.account_id == account.id)
    query = query.where(Address.left_at > service.now() - REGRET)
    return list(db.scalars(query.order_by(Address.left_at)))


def formerly(service: Service, db: Session, email: str) -> Account | None:
    """The account that just left this address: perhaps its owner did not want it."""
    query = select(Account).join(Address, Address.account_id == Account.id)
    query = query.where(
        Address.email == email, Address.left_at > service.now() - REGRET
    )
    return db.scalar(query.order_by(Address.left_at.desc()).limit(1))


def recovering(
    service: Service, db: Session, account: Account, email: str
) -> Address | None:
    """The address, if who reads its emails can take the account back."""
    address = find(db, account, email)
    if address is None or must_wait(service, db, account, address):
        return None
    if address.left_at is None:
        return address
    if address.left_at <= service.now() - REGRET or account_of(db, email):
        return None
    return address


def take_back(
    service: Service, db: Session, account: Account, address: Address
) -> list[str]:
    """Removes what came after the address that recovers the account, and gives it.

    Not what was already there for days when it was left: its owner was told, and did nothing.
    """
    since = (address.left_at or service.now()) - REGRET
    later = delete(Address).where(
        Address.account_id == account.id,
        Address.id > address.id,
        Address.added_at > since,
    )
    gone = db.execute(later.returning(Address.email, Address.left_at)).all()
    address.left_at = None
    if account.email in {email for email, _ in gone}:
        account.email = address.email
    db.flush()
    left = sorted(email for email, left_at in gone if left_at is None)
    for _ in left:
        service.record(db, "email-removed", account.id)
    return left


def forget(
    service: Service, db: Session, account: Account, caller: str | None = None
) -> list[str]:
    """Ends the right of the former addresses to recover the account, and gives them."""
    mine = Address.account_id == account.id
    known = delete(Address).where(mine, Address.left_at.is_not(None))
    left = sorted(db.scalars(known.returning(Address.email)))
    # The links of a recovery that are on their way to them.
    db.execute(delete(Link).where(Link.account_id == account.id, Link.email.in_(left)))
    service.record(db, "former-addresses-removed", account.id, address=caller)
    return left
