# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes that deliver: the documentation, and the packages."""

from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Path, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from vps_api.chevetre import accounts, catalogue, ledger
from vps_api.chevetre.accounts import FromThePage, Someone, digest, new_secret, now
from vps_api.chevetre.billing import must_ask
from vps_api.chevetre.context import Context, Shared
from vps_api.chevetre.limits import Rate, problem
from vps_api.chevetre.package import NUMBER, SLUG
from vps_api.chevetre.shop import Number, Slug, deliver
from vps_api.database import DatabaseSession
from vps_bdd.models.chevetre import Account, Download, Solution, Version

router = APIRouter()

DOWNLOADS = Rate(60, 600)

ADDRESS_LASTS = timedelta(minutes=1)

Secret = Annotated[str, Path(min_length=20, max_length=100, pattern="^[A-Za-z0-9_-]+$")]
ZIP: dict[int | str, dict[str, Any]] = {200: {"content": {"application/zip": {}}}}


def check_right(
    session: Session, shared: Context, account: Account | None, solution: Solution
) -> None:
    """Whether this account may have this solution, now. Every delivery asks it again."""
    if solution.free:
        return
    if not account:
        raise problem(401, "signed-out", "sign in first")
    access = ledger.checked(session, shared, account.id)
    if not access.opens:
        raise problem(403, "no-access", "a subscription is needed")
    if must_ask(access):
        raise problem(409, "delivery", "the delivery must be asked for first")


def solution_of(session: Session, slug: str) -> Solution:
    solution = session.get(Solution, slug)
    if not solution:
        raise problem(404, "unknown-version", "there is no such version")
    return solution


@router.get("/docs/{slug}/{number}/{page}")
def read_doc(
    slug: Slug,
    number: Number,
    page: Slug,
    request: Request,
    shared: Shared,
    session: DatabaseSession,
) -> dict[str, str]:
    """A page of the documentation of a version, in Markdown."""
    solution = solution_of(session, slug)
    account = accounts.account_of(request, session)
    check_right(session, shared, account, solution)
    for doc in catalogue.version_of(session, slug, number).docs:
        if doc["slug"] == page:
            return {"title": doc["title"], "text": doc["text"]}
    raise problem(404, "unknown-page", "there is no such page")


class WantedVersion(BaseModel):
    slug: str = Field(max_length=40, pattern=f"^{SLUG.pattern}$")
    number: str = Field(max_length=20, pattern=f"^{NUMBER.pattern}$")


@router.post("/downloads", dependencies=[FromThePage])
def ask_address(
    wanted: WantedVersion,
    request: Request,
    shared: Shared,
    session: DatabaseSession,
    account: Someone,
) -> dict[str, Any]:
    """An address for one download, that works for a minute."""
    shared.limiter.hit("download", request, DOWNLOADS)
    check_right(session, shared, account, solution_of(session, wanted.slug))
    version = catalogue.version_of(session, wanted.slug, wanted.number)
    secret = new_secret()
    old = Download.created_at < now() - timedelta(days=1)
    session.execute(delete(Download).where(Download.delivered_at.is_(None), old))
    session.add(
        Download(
            account_id=account.id,
            version_id=version.id,
            token_hash=digest(secret),
            expires_at=now() + ADDRESS_LASTS,
            via="page",
        )
    )
    session.commit()
    return {
        "path": f"/api/chevetre/downloads/{secret}",
        "seconds": int(ADDRESS_LASTS.total_seconds()),
    }


@router.get("/downloads/{secret}", response_class=Response, responses=ZIP)
def download(
    secret: Secret, request: Request, shared: Shared, session: DatabaseSession
) -> Response:
    """The package of an address, once. The right to it is checked again."""
    shared.limiter.hit("download", request, DOWNLOADS)
    used = (
        update(Download)
        .where(Download.token_hash == digest(secret), Download.expires_at > now())
        .values(token_hash=None, expires_at=None, delivered_at=now())
        .returning(Download.account_id, Download.version_id)
    )
    found = session.execute(used).one_or_none()
    if not found:
        raise problem(403, "address", "this address was used, or is too old")
    version = session.get_one(Version, found.version_id)
    account = session.get(Account, found.account_id)
    check_right(session, shared, account, solution_of(session, version.solution_slug))
    answer = deliver(shared, version)
    session.commit()
    return answer
