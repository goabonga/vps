# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The accounts: how one signs in, and what is forgotten.

An account opens with a link sent to an address, which works once and for a few minutes. The
first one creates the account: the answers are the same with and without an account, and there
is no password to steal.
"""

import hashlib
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, Request, Response
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from vps_api.chevetre.context import Shared
from vps_api.chevetre.limits import problem
from vps_api.database import DatabaseSession
from vps_bdd.models.chevetre import Account, Link, Order, SignedIn

# The prefix makes the browser refuse a cookie that another host of the domain would set, or one
# that came without TLS.
COOKIE = "__Host-chevetre"
# Only a script of a page that CORS accepts can add it to a request.
HEADER = "X-Chevetre"

LINK_LASTS = timedelta(minutes=15)
SESSION_LASTS = timedelta(days=30)
# An account that never paid, and that nobody opens.
UNUSED_LASTS = timedelta(days=2 * 365)

LINKS_OF_AN_ADDRESS = 3
LINKS_OF_AN_HOUR = 300

EMAIL = re.compile(
    r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}"
    r"@(?=.{4,190}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]"
)


def now() -> datetime:
    return datetime.now(UTC)


def new_secret() -> str:
    """256 random bits."""
    return secrets.token_urlsafe(32)


def digest(secret: str) -> str:
    """What the database keeps. A secret with 256 random bits needs no slow function."""
    return hashlib.sha256(secret.encode("utf-8", "surrogatepass")).hexdigest()


def address(text: str) -> str:
    """The address in one form, so that one person has one account."""
    email = text.strip().lower()
    if not EMAIL.fullmatch(email):
        raise ValueError("an address such as you@example.com is needed")
    return email


def ask(session: Session, email: str) -> str | None:
    """A new link for an address. None when it was already sent enough of them."""
    recent = select(func.count()).select_from(Link)
    in_an_hour = recent.where(Link.created_at > now() - timedelta(hours=1))
    if (session.scalar(in_an_hour) or 0) >= LINKS_OF_AN_HOUR:
        raise problem(429, "busy", "too many people sign in, try again later")
    of_the_address = recent.where(
        Link.email == email, Link.created_at > now() - LINK_LASTS
    )
    if (session.scalar(of_the_address) or 0) >= LINKS_OF_AN_ADDRESS:
        return None
    secret = new_secret()
    session.add(
        Link(token_hash=digest(secret), email=email, expires_at=now() + LINK_LASTS)
    )
    session.commit()
    return secret


def open_link(session: Session, secret: str) -> tuple[Account, str]:
    """The account of a link, and the secret of a new session. The link never works again."""
    used = (
        update(Link)
        .where(
            Link.token_hash == digest(secret),
            Link.used_at.is_(None),
            Link.expires_at > now(),
        )
        .values(used_at=now())
        .returning(Link.email)
    )
    email = session.scalar(used)
    if email is None:
        raise problem(403, "link", "this link was used, or is too old")
    session.execute(insert(Account).values(email=email).on_conflict_do_nothing())
    account = session.scalars(select(Account).where(Account.email == email)).one()
    account.seen_at = now()
    opened = new_secret()
    session.add(
        SignedIn(
            token_hash=digest(opened),
            account_id=account.id,
            expires_at=now() + SESSION_LASTS,
        )
    )
    forget(session)
    session.commit()
    return account, opened


def forget(session: Session) -> None:
    """Deletes what is no longer needed. Each sign-in does it: there is little to delete."""
    session.execute(delete(Link).where(Link.created_at < now() - timedelta(days=1)))
    session.execute(delete(SignedIn).where(SignedIn.expires_at < now()))
    session.execute(
        delete(Account).where(
            Account.seen_at < now() - UNUSED_LASTS,
            ~select(Order.id).where(Order.account_id == Account.id).exists(),
        )
    )


def set_cookie(response: Response, secret: str) -> None:
    """The api only reads it in the requests of a page of the same site, and in TLS."""
    response.set_cookie(
        COOKIE,
        secret,
        max_age=int(SESSION_LASTS.total_seconds()),
        path="/",
        secure=True,
        httponly=True,
        samesite="strict",
    )


def clear_cookie(response: Response) -> None:
    response.delete_cookie(
        COOKIE, path="/", secure=True, httponly=True, samesite="strict"
    )


def from_the_page(request: Request, shared: Shared) -> None:
    """Refuses a change that another site asks for, with the cookie of the visitor.

    SameSite does not tell apart the hosts of one domain: the origin does.
    """
    origin = request.headers.get("Origin", "")
    if origin not in shared.settings.allowed_origins or HEADER not in request.headers:
        raise problem(403, "origin", "this must come from the page")


def account_of(request: Request, session: Session) -> Account | None:
    secret = request.cookies.get(COOKIE)
    if not secret:
        return None
    query = (
        select(Account)
        .join(SignedIn, SignedIn.account_id == Account.id)
        .where(SignedIn.token_hash == digest(secret), SignedIn.expires_at > now())
    )
    return session.scalars(query).one_or_none()


def signed_in(request: Request, session: DatabaseSession) -> Account:
    account = account_of(request, session)
    if not account:
        raise problem(401, "signed-out", "sign in first")
    return account


def close(request: Request, session: Session, everywhere: bool) -> None:
    """Forgets the session of this browser, or the ones of all of them."""
    account = signed_in(request, session)
    mine = SignedIn.account_id == account.id
    if not everywhere:
        mine &= SignedIn.token_hash == digest(request.cookies[COOKIE])
    session.execute(delete(SignedIn).where(mine))
    session.commit()


Someone = Annotated[Account, Depends(signed_in)]
FromThePage = Depends(from_the_page)
