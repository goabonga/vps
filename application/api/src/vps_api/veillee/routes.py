# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of veillée, under /api/veillee.

Understanding a description and sorting the notices keep nothing.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from vps_api.database import DatabaseSession
from vps_api.veillee import example, store
from vps_api.veillee.limits import Limiter, Rate
from vps_api.veillee.profile import MAX_TEXT, Profile, Understood, understand
from vps_api.veillee.sort import Answer
from vps_api.veillee.trades import TRADES

router = APIRouter(prefix="/api/veillee", tags=["veillee"])

SORTS = Rate(60, 600)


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


def limiter_of(request: Request) -> Limiter:
    limiter: Limiter = request.app.state.limiter
    return limiter


Limits = Annotated[Limiter, Depends(limiter_of)]


def address(request: Request) -> str:
    return request.client.host if request.client else ""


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
