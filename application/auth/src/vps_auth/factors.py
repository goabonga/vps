# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""When a second factor is required, and whether it was proved.

It is checked when an application asks for somebody, and again each time that a token is used:
a rule that changes, or a factor that goes away, counts at the next request.
"""

from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.orm import Session

from vps_auth.accounts import has_second_factor
from vps_auth.models import Account, Grant, SignIn
from vps_auth.protocol.clients import Client
from vps_auth.protocol.tokens import MULTIPLE
from vps_auth.service import Service


def by_account(service: Service, account: Account) -> bool:
    """Whatever the application: everybody when the settings say so, administrators always."""
    return service.settings.second_factor or account.administrator


def by_client(service: Service, client: Client) -> bool:
    """An application asks it for itself, and for those that send it their tokens."""
    # Each one is looked for once: it can be disabled in between.
    called = [service.settings.clients.get(name) for name in client.audiences]
    return client.second_factor or any(one.second_factor for one in called if one)


def proved(db: Session, account: Account, methods: Collection[str]) -> bool:
    """The session was opened with a factor, and the account still has one."""
    return MULTIPLE in methods and has_second_factor(db, account)


def enough(
    service: Service,
    db: Session,
    account: Account,
    client: Client,
    methods: Collection[str],
) -> bool:
    if not (by_account(service, account) or by_client(service, client)):
        return True
    return proved(db, account, methods)


def kept_by(service: Service, db: Session, account: Account) -> str | None:
    """Who needs the last factor to stay: it cannot be removed while they do."""
    if by_account(service, account):
        return service.settings.product_name
    query = select(Grant.client_id).join(SignIn, SignIn.id == Grant.sign_in_id)
    for name in db.scalars(query.where(SignIn.account_id == account.id).distinct()):
        client = service.settings.clients.get(name)
        if client and by_client(service, client):
            return client.name
    return None
