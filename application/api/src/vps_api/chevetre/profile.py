# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of the account: what the customer sees."""

from typing import Any

from fastapi import APIRouter

from vps_api.chevetre import billing, ledger
from vps_api.chevetre.accounts import Someone
from vps_api.chevetre.context import Shared
from vps_api.database import DatabaseSession

router = APIRouter()


@router.get("/account")
def show(shared: Shared, session: DatabaseSession, account: Someone) -> dict[str, Any]:
    """The account and its subscription."""
    access = ledger.checked(session, shared, account.id)
    return {
        "email": account.email,
        "subscription": billing.summary(shared, access),
    }
