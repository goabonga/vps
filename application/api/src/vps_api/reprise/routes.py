# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of reprise, under /api/reprise.

A site is opened by the secret of its link, in the Authorization header.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, cast

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response
from pydantic import AfterValidator, BaseModel, Field, model_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool

from vps_api.database import DatabaseSession
from vps_api.reprise import access, store
from vps_api.reprise.documents import MAX_BYTES, DocumentError, page_path, read
from vps_api.reprise.example import fill
from vps_api.reprise.limits import Limiter, Rate, body_of, problem
from vps_api.reprise.store import Book, Followed
from vps_api.reprise.traits import Traits
from vps_bdd.models.reprise import Fault, Key, Report, Sighting, Site

router = APIRouter(prefix="/api/reprise", tags=["reprise"])

# A body that comes slower than that is given up.
UPLOAD_SECONDS = 60
# Files that arrive at the same time. They are read one by one.
UPLOADS_AT_ONCE = 4

NEW_SITES = Rate(30, 3600)
EXAMPLES = Rate(60, 3600)
BAD_SECRETS = Rate(60, 600)
REPORTS = Rate(60, 3600)
WRITES = Rate(600, 3600)


def _line(text: str) -> str:
    """A text on one line, without the characters that nobody sees."""
    line = " ".join(text.split())
    if not line.isprintable():
        raise ValueError("invisible characters are not accepted")
    return line


def _path(text: str) -> str:
    path = page_path(text)
    if not path:
        raise ValueError("this is not the address of a page")
    return path


Line = AfterValidator(_line)
Name = Annotated[str, Field(min_length=1, max_length=80), Line, Field(min_length=1)]
Sentence = Annotated[str, Field(max_length=500), Line]
FaultNumber = Annotated[int, Path(ge=1, le=1_000_000)]


class NewSite(BaseModel):
    name: Name


class NewKey(BaseModel):
    role: Literal["owner", "reader", "sender"]


class NewFault(BaseModel):
    """What a person found, that no tool can."""

    title: Annotated[str, Field(max_length=200), Line, Field(min_length=3)]
    who: Sentence = ""
    component: Annotated[str, Field(max_length=100), Line] = ""
    pages: Annotated[
        list[
            Annotated[str, Field(min_length=1, max_length=300), AfterValidator(_path)]
        ],
        Field(min_length=1, max_length=20),
    ]
    impact: Literal["minor", "moderate", "serious", "critical"]
    # A criterion of the RGAA, such as 1.3.
    criterion: Annotated[
        str, Field(pattern=r"^(?:(?:[1-9]|1[0-3])\.(?:[1-9]|1[0-4]))?$")
    ] = ""


class NewNote(BaseModel):
    kind: Literal[
        "comment", "claimed", "verified", "still", "confirmed", "dismissed", "reopened"
    ]
    author: Annotated[str, Field(max_length=60), Line] = ""
    text: Sentence = ""

    @model_validator(mode="after")
    def explained(self) -> "NewNote":
        """Who reads it in six months needs to know why."""
        if self.kind in ("comment", "verified", "dismissed") and not self.text:
            raise ValueError("this needs an explanation")
        return self


class Likeness(BaseModel):
    """The answer to a question: is it the same fault as this one?"""

    number: Annotated[int, Field(ge=1, le=1_000_000)]
    same: bool


class Apart(BaseModel):
    mark: Annotated[int, Field(ge=1, le=100_000_000)]


def now() -> datetime:
    return datetime.now(UTC)


def limiter_of(request: Request) -> Limiter:
    return cast(Limiter, request.app.state.limiter)


Limits = Annotated[Limiter, Depends(limiter_of)]


def client_of(request: Request) -> str:
    return request.client.host if request.client else ""


@dataclass(frozen=True)
class Visitor:
    site: Site
    role: access.Role


def enter(
    session: Session, limiter: Limiter, client: str, header: str | None
) -> Visitor:
    secret = access.bearer(header)
    found = store.site_of(session, secret, now()) if secret else None
    if found is None:
        limiter.hit("bad secret", client, BAD_SECRETS)
        raise problem(401, "unknown_link", "this link opens nothing")
    return Visitor(*found)


Authorization = Annotated[str | None, Header(include_in_schema=False)]


def opened_by(*roles: access.Role) -> Callable[..., Visitor]:
    def visitor(
        request: Request,
        session: DatabaseSession,
        limiter: Limits,
        authorization: Authorization = None,
    ) -> Visitor:
        found = enter(session, limiter, client_of(request), authorization)
        if found.role not in roles:
            raise problem(403, "not_allowed", "this link does not allow it")
        if request.method != "GET":
            limiter.hit("write", str(found.site.id), WRITES)
        return found

    return visitor


Reader = Annotated[Visitor, Depends(opened_by("owner", "reader"))]
Owner = Annotated[Visitor, Depends(opened_by("owner"))]


# What the page reads.


def _iso(moment: datetime | None) -> str | None:
    return moment.astimezone(UTC).isoformat(timespec="seconds") if moment else None


def _known_since(one: Followed, reports: list[Report]) -> str:
    """Why a fault appears: it may be older than the first report that could see it."""
    first = one.marks[0].report_id if one.marks else None
    earlier = [report for report in reports if first and report.id < first]
    if not first:
        return "person"
    if not earlier:
        return "first"
    if not any(
        one.fault.rule in report.rules or _htmlcs(one, report) for report in earlier
    ):
        return "rule"
    if not one.pages & {page for report in earlier for page in report.pages}:
        return "page"
    return "new"


def _htmlcs(one: Followed, report: Report) -> bool:
    return (one.fault.rule or "").startswith("htmlcs:") and "htmlcs:*" in report.rules


def _summary(one: Followed, book: Book) -> dict[str, Any]:
    fault, story = one.fault, one.story
    last = one.marks[-1] if one.marks else None
    maybe = next((mark for mark in one.marks if mark.maybe_id), None)
    asked = book.faults.get(maybe.maybe_id) if maybe and maybe.maybe_id else None
    return {
        "number": fault.number,
        "rule": fault.rule,
        "title": fault.title,
        "impact": fault.impact,
        "wcag": fault.wcag,
        "rgaa": fault.rgaa,
        "who": fault.who,
        "component": Traits.load(last.traits).name() if last else fault.component,
        "state": story.state,
        "proof": story.proof,
        "thread": story.thread,
        "occurrences": sum(story.open_pages.values()),
        "open_pages": len(story.open_pages),
        "closed_pages": len(story.closed_pages),
        "returns": story.returns,
        "contradicted": story.contradicted,
        "last_seen": story.last_seen,
        "fixed_at": _iso(story.fixed_at),
        "since": _known_since(one, book.reports),
        "looks": len(one.marks),
        "maybe": {
            "number": asked.number,
            "score": maybe.score,
            "reasons": maybe.reasons,
        }
        if maybe and asked
        else None,
        "asked_by": one.asked_by,
        "reason": next(
            (note.text for note in reversed(one.notes) if note.kind == "dismissed"), ""
        )
        if story.state == "dismissed"
        else "",
    }


@router.post("/sites", status_code=201)
def new_site(
    body: NewSite, request: Request, session: DatabaseSession, limiter: Limits
) -> dict[str, str]:
    """Starts to follow a site. The secret is only given here."""
    limiter.hit("new site", client_of(request), NEW_SITES)
    _, secret = store.open_site(session, body.name, now(), example=False)
    session.commit()
    return {"secret": secret}


@router.post("/example", status_code=201)
def new_example(
    request: Request, session: DatabaseSession, limiter: Limits
) -> dict[str, str]:
    """An invented shop, with its four reports. It lives for a week."""
    limiter.hit("example", client_of(request), EXAMPLES)
    site, secret = store.open_site(session, "Example Stationery", now(), example=True)
    fill(session, site, now())
    session.commit()
    return {"secret": secret}


@router.get("/site")
def read_site(visitor: Reader, session: DatabaseSession) -> dict[str, Any]:
    """The reports of the site, and where each fault stands."""
    site = visitor.site
    book = store.read_book(session, site)
    pages = {page: report.number for report in book.reports for page in report.pages}
    roles = select(Key.role).where(Key.site_id == site.id)
    return {
        "name": site.name,
        "example": site.example,
        "role": visitor.role,
        "keys": sorted(session.scalars(roles)) if visitor.role == "owner" else [],
        "expires_at": _iso(site.expires_at),
        "reports": [
            {
                "number": report.number,
                "taken_at": _iso(report.taken_at),
                "tools": report.tools,
                "pages": len(report.pages),
                "occurrences": report.occurrences,
                "criteria": report.criteria,
            }
            for report in book.reports
        ],
        "pages": [{"path": path, "last": pages[path]} for path in sorted(pages)],
        "faults": [_summary(one, book) for one in book.faults.values()],
    }


@router.delete("/site", status_code=204)
def delete_site(visitor: Owner, session: DatabaseSession) -> Response:
    """Everything, at once and for good."""
    session.execute(delete(Site).where(Site.id == visitor.site.id))
    session.commit()
    return Response(status_code=204)


@router.post("/keys", status_code=201)
def new_key(body: NewKey, visitor: Owner, session: DatabaseSession) -> dict[str, str]:
    """A link to read, a secret to send reports, or a new link in place of a lost one."""
    store.lock(session, visitor.site)
    secret = store.give_key(session, visitor.site, body.role)
    session.commit()
    return {"secret": secret}


@router.delete("/keys/{role}", status_code=204)
def delete_key(
    role: Literal["reader", "sender"], visitor: Owner, session: DatabaseSession
) -> Response:
    """Closes a link."""
    session.execute(delete(Key).where(Key.site_id == visitor.site.id, Key.role == role))
    session.commit()
    return Response(status_code=204)


@router.post(
    "/reports",
    status_code=201,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": {}}},
            "description": "The JSON of axe-core, Lighthouse or pa11y, or a list of them.",
        }
    },
)
async def new_report(
    request: Request,
    limiter: Limits,
    page: Annotated[str, Query(max_length=300)] = "",
    authorization: Authorization = None,
) -> dict[str, Any]:
    """Reads a report, and says what it changes. page is for the ones that do not name theirs."""
    sessions: sessionmaker[Session] = request.app.state.sessions
    client = client_of(request)

    def check() -> None:
        """Before the body is read. The connection goes back while it comes."""
        with sessions() as session:
            found = enter(session, limiter, client, authorization)
            if found.role == "reader":
                raise problem(403, "not_allowed", "this link does not allow it")
            limiter.hit("report", str(found.site.id), REPORTS)

    def keep(content: bytes) -> dict[str, Any]:
        moment = now()
        try:
            survey = read(content, moment, page)
        except DocumentError as error:
            raise problem(422, error.code, str(error)) from error
        with sessions() as session:
            site = enter(session, limiter, client, authorization).site
            answer = store.add_report(session, site, content, survey, moment)
            session.commit()
            return answer

    await run_in_threadpool(check)
    uploads: asyncio.Semaphore = request.app.state.uploads
    if uploads.locked():
        raise problem(503, "busy", "too many reports arrive at the same time")
    async with uploads:
        try:
            async with asyncio.timeout(UPLOAD_SECONDS):
                content = await body_of(request, MAX_BYTES)
        except TimeoutError as error:
            raise problem(
                408, "too_slow", "the report takes too long to come"
            ) from error
        async with request.app.state.reading:
            return await run_in_threadpool(keep, content)


@router.delete("/reports/last", status_code=204)
def delete_last_report(visitor: Owner, session: DatabaseSession) -> Response:
    """Takes back a report that was sent by mistake."""
    store.drop_last_report(session, visitor.site)
    session.commit()
    return Response(status_code=204)


@router.post("/faults", status_code=201)
def new_fault(
    body: NewFault, visitor: Owner, session: DatabaseSession
) -> dict[str, int]:
    """Adds what a person found."""
    store.lock(session, visitor.site)
    number = store.next_number(session, visitor.site)
    session.add(
        Fault(
            site_id=visitor.site.id,
            number=number,
            rule=None,
            title=body.title,
            impact=body.impact,
            wcag=[],
            rgaa=[body.criterion] if body.criterion else [],
            pages=sorted(set(body.pages)),
            component=body.component,
            who=body.who,
        )
    )
    session.commit()
    return {"number": number}


@router.get("/faults/{number}")
def read_fault(
    number: FaultNumber, visitor: Reader, session: DatabaseSession
) -> dict[str, Any]:
    """Where a fault is, how it was recognised, and what was said of it."""
    book = store.read_book(session, visitor.site)
    one = store.find(book, number)
    numbers = {report.id: report.number for report in book.reports}
    latest: dict[str, dict[str, Any]] = {}
    lines = select(Sighting).where(
        Sighting.mark_id.in_([mark.id for mark in one.marks]),
        Sighting.outcome.in_(("seen", "doubt")),
    )
    for line in session.scalars(lines.order_by(Sighting.report_id, Sighting.mark_id)):
        latest[line.page] = {
            "report": numbers[line.report_id],
            "selector": line.selector,
            "snippet": line.snippet,
        }
    story = one.story
    pages = [
        {"path": path, "count": count, "proof": None, **latest.get(path, {})}
        for path, count in sorted(story.open_pages.items())
    ] + [
        {"path": path, "count": 0, "proof": proof, **latest.get(path, {})}
        for path, proof in sorted(story.closed_pages.items())
    ]
    return {
        **_summary(one, book),
        "pages": pages,
        "marks": [
            {
                "id": mark.id,
                "report": numbers[mark.report_id],
                "how": mark.how,
                "score": mark.score,
                "reasons": mark.reasons,
                "component": Traits.load(mark.traits).name(),
            }
            for mark in one.marks
        ],
        "notes": [
            {
                "at": _iso(note.at),
                "kind": note.kind,
                "author": note.author,
                "text": note.text,
            }
            for note in one.notes
        ],
    }


@router.post("/faults/{number}/notes", status_code=201)
def new_note(
    number: FaultNumber, body: NewNote, visitor: Owner, session: DatabaseSession
) -> dict[str, str]:
    """Says something of a fault. It is dated, and never changed."""
    store.lock(session, visitor.site)
    one = store.find(store.read_book(session, visitor.site), number)
    store.add_note(session, one, body.kind, body.author, body.text, now())
    session.commit()
    return {"kind": body.kind}


@router.post("/faults/{number}/likeness")
def answer_likeness(
    number: FaultNumber, body: Likeness, visitor: Owner, session: DatabaseSession
) -> dict[str, int]:
    """Says whether two faults are the same one. The next reports remember it."""
    store.lock(session, visitor.site)
    book = store.read_book(session, visitor.site)
    one, other = store.find(book, number), store.find(book, body.number)
    if body.same:
        number = store.join_faults(session, one, other)
    else:
        store.refuse_likeness(session, one)
    session.commit()
    return {"number": number}


@router.post("/faults/{number}/apart", status_code=201)
def take_apart(
    number: FaultNumber, body: Apart, visitor: Owner, session: DatabaseSession
) -> dict[str, int]:
    """Gives back to a look a fault of its own, when it was recognised by mistake."""
    store.lock(session, visitor.site)
    one = store.find(store.read_book(session, visitor.site), number)
    apart = store.take_apart(session, visitor.site, one, body.mark)
    session.commit()
    return {"number": apart}
