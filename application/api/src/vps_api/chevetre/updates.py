# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of a script or a pipeline: its tokens, and the updates that it follows."""

from datetime import date, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from vps_api.chevetre import catalogue
from vps_api.chevetre.accounts import FromThePage, Someone, digest, new_secret, now
from vps_api.chevetre.context import Context, Shared
from vps_api.chevetre.delivery import DOWNLOADS, ZIP, check_right, solution_of
from vps_api.chevetre.limits import Rate, problem
from vps_api.chevetre.package import NUMBER
from vps_api.chevetre.shop import Slug, deliver
from vps_api.database import DatabaseSession
from vps_bdd.models.chevetre import Account, Download, Token, Version

router = APIRouter()

WRONG_TOKENS = Rate(30, 600)

TOKEN_LASTS = timedelta(days=365)
MAX_TOKENS = 10
# So that a token found in a file says where it comes from.
PREFIX = "chv_"


class NewToken(BaseModel):
    name: str = Field(min_length=1, max_length=60)

    @field_validator("name")
    @classmethod
    def printable(cls, name: str) -> str:
        if not name.isprintable() or not name.strip():
            raise ValueError("a name that can be read")
        return name.strip()


@router.post("/tokens", status_code=201, dependencies=[FromThePage])
def new_token(
    wanted: NewToken, session: DatabaseSession, account: Someone
) -> dict[str, str]:
    """A token for a script. It is only shown now."""
    session.get(Account, account.id, with_for_update=True)
    mine = select(func.count()).select_from(Token).where(Token.account_id == account.id)
    if (session.scalar(mine) or 0) >= MAX_TOKENS:
        raise problem(409, "tokens", f"at most {MAX_TOKENS} tokens")
    secret = PREFIX + new_secret()
    token = Token(
        account_id=account.id,
        name=wanted.name,
        token_hash=digest(secret),
        expires_at=now() + TOKEN_LASTS,
    )
    session.add(token)
    session.commit()
    return {"id": str(token.id), "token": secret}


@router.delete("/tokens/{token}", dependencies=[FromThePage])
def revoke_token(
    token: UUID, session: DatabaseSession, account: Someone
) -> dict[str, Any]:
    """It stops at once. The one of somebody else is not known here."""
    mine = delete(Token).where(Token.id == token, Token.account_id == account.id)
    if not session.scalar(mine.returning(Token.id)):
        raise problem(404, "unknown-token", "there is no such token")
    session.commit()
    return {}


def bearer(request: Request, shared: Shared, session: DatabaseSession) -> Account:
    """The account of a token. It opens the updates, and nothing else of the account."""
    kind, _, secret = request.headers.get("Authorization", "").partition(" ")
    query = (
        update(Token)
        .where(Token.token_hash == digest(secret), Token.expires_at > now())
        .values(used_on=date.today())
        .returning(Token.account_id)
    )
    account = session.scalar(query) if kind == "Bearer" and secret else None
    if not account:
        shared.limiter.hit("token", request, WRONG_TOKENS)
        raise problem(401, "token", "a token is needed: Authorization: Bearer chv_...")
    session.commit()
    return session.get_one(Account, account)


Script = Annotated[Account, Depends(bearer)]
Have = Annotated[
    str | None,
    Query(
        max_length=20,
        pattern=f"^{NUMBER.pattern}$",
        description="The version that the script has",
    ),
]


def last_version(
    session: Session, shared: Context, account: Account, slug: str
) -> Version:
    solution = solution_of(session, slug)
    check_right(session, shared, account, solution)
    return catalogue.versions_of(session, slug)[0]


def is_newer(version: Version, have: str | None) -> bool:
    if have is None:
        return True
    return (version.major, version.minor, version.patch) > tuple(
        int(part) for part in have.split(".")
    )


@router.get("/updates/{slug}")
def last(
    slug: Slug,
    shared: Shared,
    session: DatabaseSession,
    account: Script,
    have: Have = None,
) -> dict[str, Any]:
    """The last version of a solution, and whether it is newer than the one of the script."""
    version = last_version(session, shared, account, slug)
    return {
        "slug": slug,
        "number": version.number,
        "newer": is_newer(version, have),
        "sha256": version.sha256,
        "signature": version.signature,
        "changelog": version.changelog,
        "file_name": catalogue.file_name(version),
        "path": f"/api/chevetre/updates/{slug}/file",
    }


@router.get(
    "/updates/{slug}/file",
    response_class=Response,
    responses={**ZIP, 204: {"description": "There is nothing newer"}},
)
def last_file(
    slug: Slug,
    request: Request,
    shared: Shared,
    session: DatabaseSession,
    account: Script,
    have: Have = None,
) -> Response:
    """The package of the last version, when it is newer than the one of the script."""
    shared.limiter.hit("download", request, DOWNLOADS)
    version = last_version(session, shared, account, slug)
    if not is_newer(version, have):
        return Response(status_code=204)
    answer = deliver(shared, version)
    session.add(
        Download(
            account_id=account.id,
            version_id=version.id,
            delivered_at=now(),
            via="token",
        )
    )
    session.commit()
    return answer
