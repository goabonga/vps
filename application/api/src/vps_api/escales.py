# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Upgrade routes: what is known, the plan of a stack, and the stacks that people save.

The Compose file never comes here: the page reads it, and sends the names and the tags of the
images that it recognises.
"""

import logging
import re
import secrets
import time
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from vps_api.database import DatabaseSession
from vps_api.limits import RateLimit
from vps_bdd.models.escales import STACK_KEPT, EscalesFeed, EscalesStack
from vps_escales.plan import Plan, Service, make_plan
from vps_escales.route import Road
from vps_escales.rules import Image, VersionText, catalogue
from vps_escales.versions import Version

logger = logging.getLogger("uvicorn.error")

STACKS = 20_000
SERVICES = 30

calls = RateLimit(120, 60)
creations = RateLimit(30, 3600)

router = APIRouter(prefix="/escales", dependencies=[Depends(calls)])


# --- What is known -------------------------------------------------------


class Known(BaseModel):
    """What the page needs to recognise an image, and to say what is covered."""

    id: str
    name: str
    role: str
    homepage: str
    # What the other applications call it when they need it.
    provides: str | None
    covered: bool
    images: list[Image]
    line_size: int
    rules: int
    documented_from: VersionText | None
    reviewed_to: VersionText | None
    verified_on: date | None
    # The releases, and when somebody or the worker last looked for them.
    versions: list[VersionText]
    checked_on: date | None
    # Newer lines whose notes nobody read yet.
    unread: list[VersionText]


class Seen(BaseModel):
    versions: dict[str, list[Version]] = {}
    checked_on: dict[str, date] = {}

    model_config = ConfigDict(arbitrary_types_allowed=True)


class Releases:
    """The releases that the worker saw, read again every few minutes.

    The routes are still right without the database: they only miss the newest patches. So a
    database that does not answer is not asked again at once, either.
    """

    def __init__(self, sessions: sessionmaker[Session], seconds: float = 300) -> None:
        self.sessions = sessions
        self.seconds = seconds
        self.seen = Seen()
        self.until = 0.0
        self.lock = Lock()

    def get(self) -> Seen:
        with self.lock:
            if time.monotonic() >= self.until:
                try:
                    self.seen = self._read()
                except SQLAlchemyError as error:
                    logger.warning("the releases cannot be read: %s", error)
                self.until = time.monotonic() + self.seconds
            return self.seen

    def _read(self) -> Seen:
        seen = Seen()
        with self.sessions() as session:
            for feed in session.scalars(select(EscalesFeed)):
                seen.versions[feed.application] = list(map(Version.parse, feed.latest))
                seen.checked_on[feed.application] = feed.checked_at.date()
        return seen


def read_releases(request: Request) -> Seen:
    releases: Releases = request.app.state.releases
    return releases.get()


SeenReleases = Annotated[Seen, Depends(read_releases)]


@router.get("/catalogue")
def read_catalogue(seen: SeenReleases, response: Response) -> list[Known]:
    """Every application that is recognised."""
    response.headers["Cache-Control"] = "public, max-age=300"
    known = []
    for app in catalogue().values():
        road = Road.of(app, seen.versions.get(app.id, ()))
        rules = list(app.rules())
        checked = app.releases.checked_on if app.releases else None
        known.append(
            Known(
                id=app.id,
                name=app.name,
                role=app.role,
                homepage=app.homepage,
                provides=app.provides,
                covered=app.covered,
                images=app.images,
                line_size=app.line_size,
                rules=len(rules),
                documented_from=app.documented_from,
                reviewed_to=app.reviewed_to,
                verified_on=min((rule.verified_on for rule in rules), default=None),
                versions=list(road.read),
                checked_on=seen.checked_on.get(app.id, checked),
                unread=list(road.unread),
            )
        )
    return known


# --- The plan of a stack -------------------------------------------------


def _known_image(name: str) -> str:
    if any(app.image(name) for app in catalogue().values()):
        return name
    raise ValueError("this image is not in the catalogue")


class ServiceIn(BaseModel):
    """A service, and nothing else of the Compose file: another field is refused."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    image: Annotated[str, Field(max_length=200), AfterValidator(_known_image)]
    tag: Annotated[str, Field(pattern=r"^\w[\w.-]{0,127}$")]
    version: VersionText | None = None
    target: VersionText | None = None


Services = Annotated[list[ServiceIn], Field(min_length=1, max_length=SERVICES)]


class PlanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    services: Services


@router.post("/plan")
def plan(wanted: PlanIn, seen: SeenReleases) -> Plan:
    """The upgrades of a stack, in an order that works. Nothing is kept."""
    services = [Service(**service.model_dump()) for service in wanted.services]
    today = datetime.now(UTC).date()
    found: Mapping[str, list[Version]] = seen.versions
    return make_plan(services, catalogue(), today, found)


# --- The stacks that people save -----------------------------------------


class StackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    services: Services
    # The ids of the tasks that are done.
    done: Annotated[
        list[Annotated[str, Field(pattern=r"^[a-z0-9.:>/-]{1,200}$")]],
        Field(max_length=1000),
    ] = []


class StackOut(BaseModel):
    services: list[ServiceIn]
    done: list[str]
    # Deleted after this day, unless somebody opens it before.
    kept_until: date


class NewStack(BaseModel):
    # The only time that it is given: only its hash is kept.
    secret: str
    kept_until: date


def _hash(secret: str) -> bytes:
    return sha256(secret.encode()).digest()


def _find(
    session: DatabaseSession,
    response: Response,
    authorization: Annotated[str, Header()] = "",
) -> EscalesStack:
    """The stack of the secret, which comes in a header: a path is written in logs."""
    response.headers["Cache-Control"] = "no-store"
    secret = re.fullmatch(r"Bearer ([\w-]{43})", authorization, re.ASCII)
    stack = secret and session.get(EscalesStack, _hash(secret[1]))
    if not stack or stack.used_at < datetime.now(UTC) - STACK_KEPT:
        raise HTTPException(404, "there is no such stack, or it was deleted")
    return stack


FoundStack = Annotated[EscalesStack, Depends(_find)]


def _write(stack: EscalesStack, content: StackIn) -> None:
    stack.services = [
        service.model_dump(mode="json", exclude_none=True)
        for service in content.services
    ]
    stack.done = sorted(set(content.done))
    stack.used_at = datetime.now(UTC)


def _answer(stack: EscalesStack) -> StackOut:
    return StackOut.model_validate(
        {
            "services": stack.services,
            "done": stack.done,
            "kept_until": (stack.used_at + STACK_KEPT).date(),
        }
    )


@router.post("/stacks", status_code=201, dependencies=[Depends(creations)])
def create_stack(
    content: StackIn, session: DatabaseSession, response: Response
) -> NewStack:
    """Saves a stack, and gives the secret that opens it."""
    if (session.scalar(select(func.count()).select_from(EscalesStack)) or 0) >= STACKS:
        raise HTTPException(503, "no more stack can be saved for now")
    secret = secrets.token_urlsafe(32)
    stack = EscalesStack(secret_hash=_hash(secret))
    _write(stack, content)
    session.add(stack)
    session.commit()
    response.headers["Cache-Control"] = "no-store"
    return NewStack(secret=secret, kept_until=(stack.used_at + STACK_KEPT).date())


@router.get("/stack")
def read_stack(stack: FoundStack, session: DatabaseSession) -> StackOut:
    if stack.used_at < datetime.now(UTC) - timedelta(days=1):
        stack.used_at = datetime.now(UTC)
        session.commit()
    return _answer(stack)


@router.put("/stack")
def replace_stack(
    content: StackIn, stack: FoundStack, session: DatabaseSession
) -> StackOut:
    _write(stack, content)
    session.commit()
    return _answer(stack)


@router.delete("/stack", status_code=204)
def delete_stack(stack: FoundStack, session: DatabaseSession) -> None:
    """Deletes it at once: nothing stays."""
    session.delete(stack)
    session.commit()
