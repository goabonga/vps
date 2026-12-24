# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of veillée, under /api/veillee.

Understanding a description and sorting the notices keep nothing. Only a space does, which is
opened by the secret of its link, in the Authorization header.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Path, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from vps_api.database import DatabaseSession
from vps_api.veillee import access, example, store
from vps_api.veillee.limits import Limiter, Rate, problem
from vps_api.veillee.profile import MAX_TEXT, Profile, Understood, understand
from vps_api.veillee.sort import Answer
from vps_api.veillee.trades import TRADES
from vps_bdd.models.veillee import VeilleeSpace

router = APIRouter(prefix="/api/veillee", tags=["veillee"])

SORTS = Rate(60, 600)
NEW_SPACES = Rate(10, 3600)
ALL_NEW_SPACES = Rate(200, 3600)
BAD_SECRETS = Rate(30, 600)
WRITES = Rate(300, 600)


class Description(BaseModel):
    text: Annotated[str, Field(min_length=1, max_length=MAX_TEXT)]


class TradeShown(BaseModel):
    slug: str
    label: str


class SortedAnswer(BaseModel):
    answer: Answer
    reading: store.Reading


class ExampleAnswer(BaseModel):
    text: str
    profile: Profile
    answer: Answer


class Key(BaseModel):
    key: str


class SpaceAnswer(SortedAnswer):
    profile: Profile
    choices: dict[str, str]


class ChoiceBody(BaseModel):
    # Empty to forget it.
    choice: Literal["go", "no", ""]


NoticeId = Annotated[str, Path(pattern=r"^\d{2}-\d{1,8}$")]


def limiter_of(request: Request) -> Limiter:
    limiter: Limiter = request.app.state.limiter
    return limiter


Limits = Annotated[Limiter, Depends(limiter_of)]


def address(request: Request) -> str:
    return request.client.host if request.client else ""


def current_space(
    request: Request,
    session: DatabaseSession,
    limiter: Limits,
    authorization: Annotated[str | None, Header(include_in_schema=False)] = None,
) -> VeilleeSpace:
    secret = access.bearer(authorization)
    space = store.space_of(session, secret) if secret else None
    if space is None:
        limiter.hit("bad secret", address(request), BAD_SECRETS)
        raise problem(401, "unknown_link", "this link opens nothing")
    limiter.hit("space", str(space.id), WRITES)
    return space


CurrentSpace = Annotated[VeilleeSpace, Depends(current_space)]


@router.get("/trades")
def trades() -> list[TradeShown]:
    """The trades that the sorting knows."""
    return [TradeShown(slug=trade.slug, label=trade.label) for trade in TRADES]


@router.post("/understand")
def read_description(body: Description) -> Understood:
    """What is understood of a description, and the words that say it. Keeps nothing."""
    return understand(body.text)


@router.get("/example")
def show_example() -> ExampleAnswer:
    """An invented firm and invented notices, sorted by the real rules."""
    return ExampleAnswer(
        text=example.TEXT, profile=example.PROFILE, answer=example.answer()
    )


@router.post("/sort")
def sort(
    body: Profile, request: Request, session: DatabaseSession, limiter: Limits
) -> SortedAnswer:
    """Sorts the open notices for a firm. Keeps nothing."""
    limiter.hit("sort", address(request), SORTS)
    return SortedAnswer(
        answer=store.sort_for(session, body), reading=store.reading_of(session)
    )


@router.post("/spaces", status_code=201)
def open_space(
    body: Profile, request: Request, session: DatabaseSession, limiter: Limits
) -> Key:
    """Keeps a description behind a new private link, which is shown only once."""
    limiter.hit("new space", address(request), NEW_SPACES)
    limiter.hit("new space", "everybody", ALL_NEW_SPACES)
    count = session.scalar(select(func.count()).select_from(VeilleeSpace)) or 0
    if count >= store.MAX_SPACES:
        raise problem(503, "full", "no more link can be made for now")
    key = access.new_secret()
    session.add(VeilleeSpace(key_hash=access.hash_of(key), profile=body.model_dump()))
    session.commit()
    return Key(key=key)


@router.get("/space")
def read_space(space: CurrentSpace, session: DatabaseSession) -> SpaceAnswer:
    """The notices of today for a space, and which of them are new."""
    store.visit(space)
    profile = Profile.model_validate(space.profile)
    answer = SpaceAnswer(
        profile=profile,
        answer=store.sort_for(session, profile, space.new_since),
        choices=store.choices_of(session, space),
        reading=store.reading_of(session),
    )
    session.commit()
    return answer


@router.put("/space", status_code=204)
def change_space(body: Profile, space: CurrentSpace, session: DatabaseSession) -> None:
    """Replaces the description of a space."""
    space.profile = body.model_dump()
    session.commit()


@router.delete("/space", status_code=204)
def delete_space(space: CurrentSpace, session: DatabaseSession) -> None:
    """Deletes the space and its choices, at once."""
    session.delete(space)
    session.commit()


@router.put("/space/choices/{notice}", status_code=204)
def choose(
    notice: NoticeId, body: ChoiceBody, space: CurrentSpace, session: DatabaseSession
) -> None:
    """Remembers what was decided about a notice."""
    if not store.choose(session, space, notice, body.choice):
        raise problem(404, "unknown_notice", "this notice is not here any more")
    session.commit()
