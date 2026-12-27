# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of the register, under /api/greffier. None of them writes anything."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from pydantic import AwareDatetime

from vps_api.database import DatabaseSession
from vps_api.greffier import queries
from vps_api.greffier.badge import badge
from vps_api.greffier.feed import atom
from vps_api.greffier.log import entry_bundle, log_entry, tile
from vps_api.greffier.schemas import (
    ActionDetail,
    ActionLine,
    Event,
    Kind,
    LogEntry,
    Lookup,
    PastCommit,
    Round,
    Summary,
    TagPage,
    TagState,
)
from vps_bdd.models.greffier import Action, Tag

# A round comes every hour: a minute late changes nothing.
FRESH = {"Cache-Control": "public, max-age=60"}
FOREVER = {"Cache-Control": "public, max-age=31536000, immutable"}


def allow_a_minute(response: Response) -> None:
    response.headers.update(FRESH)


router = APIRouter(
    prefix="/api/greffier",
    tags=["greffier"],
    dependencies=[Depends(allow_a_minute)],
)

# PostgreSQL refuses this character in a text.
NO_NUL = r"^[^\x00]*$"
Text = Query(min_length=1, max_length=250, pattern=NO_NUL)
Owner = Annotated[str, Path(max_length=39, pattern=NO_NUL)]
Repository = Annotated[str, Path(max_length=100, pattern=NO_NUL)]
Position = Annotated[int, Query(ge=0, lt=2**62)]


def find_action(session: DatabaseSession, name: str) -> Action:
    action = queries.find_action(session, name)
    if action is None:
        raise HTTPException(404, "this action is not followed")
    return action


def action_of_path(owner: Owner, repository: Repository, session: DatabaseSession) -> Action:  # fmt: skip
    return find_action(session, f"{owner}/{repository}")


FollowedAction = Annotated[Action, Depends(action_of_path)]


@router.get("")
def read_summary(session: DatabaseSession) -> Summary:
    """The state of the register."""
    return queries.summary(session)


@router.get("/actions")
def read_actions(session: DatabaseSession) -> list[ActionLine]:
    """Every action, in alphabetical order."""
    return queries.actions(session)


@router.get("/actions/{owner}/{repository}")
def read_action(action: FollowedAction, session: DatabaseSession) -> ActionDetail:
    return queries.action_detail(session, action)


@router.get("/actions/{owner}/{repository}/tags")
def read_tags(
    action: FollowedAction,
    session: DatabaseSession,
    q: Annotated[str, Query(max_length=250, pattern=NO_NUL)] = "",
    kind: Kind | None = None,
    start: Annotated[int, Query(ge=0, le=100_000)] = 0,
    count: Annotated[int, Query(ge=1, le=200)] = 50,
) -> TagPage:
    """The tags whose name holds `q`, the newest versions first."""
    return queries.tags(session, action, q, kind, start, count)


@router.get("/actions/{owner}/{repository}/history")
def read_history(
    action: FollowedAction, session: DatabaseSession, tag: Annotated[str, Text]
) -> list[Event]:
    """What happened to a tag, the last event first."""
    events = queries.history(session, action, tag)
    if not events:
        raise HTTPException(404, "this tag was never read")
    return events


@router.get("/actions/{owner}/{repository}/lookup")
def read_reference(
    action: FollowedAction, session: DatabaseSession, reference: Annotated[str, Text]
) -> Lookup:
    """What is known of what a workflow writes after the @: a tag, or a commit."""
    return queries.look_up(session, action, reference)


@router.get("/actions/{owner}/{repository}/at")
def read_past(
    action: FollowedAction,
    session: DatabaseSession,
    tag: Annotated[str, Text],
    date: Annotated[AwareDatetime, Query()],
) -> PastCommit:
    """What a tag pointed to at a date."""
    if date > datetime.now(UTC):
        raise HTTPException(422, "this date has not come yet")
    past = queries.past_commit(session, action, tag, date)
    if past is None:
        raise HTTPException(404, "this tag was not read yet at this date")
    return past


@router.get("/actions/{owner}/{repository}/badge.svg", response_class=Response)
def read_badge(
    action: FollowedAction, session: DatabaseSession, tag: Annotated[str, Text]
) -> Response:
    """A picture that says whether a tag moved, for a README."""
    found = session.get(Tag, (action.id, tag))
    if found is None:
        raise HTTPException(404, "this tag was never read")
    svg = badge(TagState.model_validate(found, from_attributes=True))
    headers = {
        "Cache-Control": "public, max-age=3600",
        "Content-Security-Policy": "default-src 'none'",
    }
    return Response(svg, media_type="image/svg+xml", headers=headers)


@router.get("/movements")
def read_movements(
    session: DatabaseSession,
    kind: Kind | None = None,
    action: Annotated[str | None, Query(max_length=140, pattern=NO_NUL)] = None,
    before: Position | None = None,
    count: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[Event]:
    """The last movements. `before` is the position of the last one already read."""
    followed = find_action(session, action) if action else None
    return queries.movements(session, kind, followed, before, count)


@router.get("/feed.atom", response_class=Response)
def read_feed(
    request: Request,
    session: DatabaseSession,
    kind: Kind | None = None,
    action: Annotated[str | None, Query(max_length=140, pattern=NO_NUL)] = None,
) -> Response:
    """The last movements, as an Atom feed."""
    followed = find_action(session, action) if action else None
    events = queries.movements(session, kind, followed)
    title = f"Greffier: {followed.name if followed else 'tags of GitHub Actions'}"
    page = request.app.state.page or str(request.base_url)
    feed = atom(events, title, str(request.url), f"{page.rstrip('/')}/")
    return Response(feed, media_type="application/atom+xml", headers=FRESH)


@router.get("/rounds")
def read_rounds(
    session: DatabaseSession, count: Annotated[int, Query(ge=1, le=100)] = 24
) -> list[Round]:
    """The last rounds: when every action was read, and which ones could not be."""
    return queries.rounds(session, count)


@router.get("/log/checkpoint", response_class=Response)
def read_checkpoint(session: DatabaseSession) -> Response:
    """The last signed head of the log."""
    head = queries.last_head(session)
    if head is None:
        raise HTTPException(404, "the log is empty")
    # A name out of latin-1 is only allowed in the body.
    headers = {"Cache-Control": "no-store"}
    return Response(head.note, media_type="text/plain; charset=utf-8", headers=headers)


@router.get("/log/entries/{position}")
def read_entry(
    session: DatabaseSession, position: Annotated[int, Path(ge=0, lt=2**62)]
) -> LogEntry:
    """An entry and the proof that the signed log holds it."""
    entry = log_entry(session, position)
    if entry is None:
        raise HTTPException(404, "the log has no such entry")
    return entry


def bytes_of(found: bytes | None) -> Response:
    if found is None:
        raise HTTPException(404, "the log has no such tile")
    return Response(found, media_type="application/octet-stream", headers=FOREVER)


@router.get("/log/tile/entries/{path:path}", response_class=Response)
def read_entry_bundle(session: DatabaseSession, path: str) -> Response:
    """256 entries, or less at the end of the log, with the suffix .p/<count>."""
    return bytes_of(entry_bundle(session, path))


@router.get("/log/tile/{level}/{path:path}", response_class=Response)
def read_tile(
    session: DatabaseSession, level: Annotated[int, Path(ge=0, le=63)], path: str
) -> Response:
    """256 hashes of a level of the tree, or less with the suffix .p/<count>."""
    return bytes_of(tile(session, level, path))
