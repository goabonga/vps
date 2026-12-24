# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of the sign-in."""

from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Request, Response
from pydantic import AfterValidator, BaseModel, Field

from vps_api.chevetre import accounts, texts
from vps_api.chevetre.accounts import FromThePage
from vps_api.chevetre.context import Shared
from vps_api.chevetre.limits import Rate, problem
from vps_api.database import DatabaseSession

router = APIRouter()

ASKED = Rate(10, 600)
OPENED = Rate(30, 600)

Secret = Annotated[
    str, Field(min_length=20, max_length=100, pattern="^[A-Za-z0-9_-]+$")
]


class Asked(BaseModel):
    email: Annotated[str, Field(max_length=300), AfterValidator(accounts.address)]


class Opened(BaseModel):
    secret: Secret


@router.post("/links", status_code=202, dependencies=[FromThePage])
def ask(
    asked: Asked,
    request: Request,
    shared: Shared,
    session: DatabaseSession,
    after: BackgroundTasks,
) -> dict[str, Any]:
    """Sends a link to an address.

    The answer is always the same: it does not tell whether the address has an account, nor
    that it was already sent enough links. The email leaves after the answer.
    """
    if not shared.settings.sends_mail:
        raise problem(409, "closed", "the accounts are not open yet")
    shared.limiter.hit("ask", request, ASKED)
    if secret := accounts.ask(session, asked.email):
        link = f"{shared.settings.page_url}/#/sign-in/{secret}"
        after.add_task(
            shared.mailer.send, asked.email, *texts.sign_in(shared.settings, link)
        )
    return {"minutes": int(accounts.LINK_LASTS.total_seconds() // 60)}


@router.post("/session", dependencies=[FromThePage])
def open_session(
    opened: Opened,
    request: Request,
    response: Response,
    shared: Shared,
    session: DatabaseSession,
) -> dict[str, Any]:
    """Signs in with the secret of a link.

    The page sends it when the person presses a button: the programs that open the links of the
    emails, to check them, do not use it up.
    """
    shared.limiter.hit("open", request, OPENED)
    account, secret = accounts.open_link(session, opened.secret)
    accounts.set_cookie(response, secret)
    return {"email": account.email}


@router.delete("/session", dependencies=[FromThePage])
def close_session(
    request: Request,
    response: Response,
    session: DatabaseSession,
    everywhere: bool = False,
) -> dict[str, Any]:
    """Signs out."""
    accounts.close(request, session, everywhere)
    accounts.clear_cookie(response)
    return {}
