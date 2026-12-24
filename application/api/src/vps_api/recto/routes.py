# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of Recto Verso, under /api/recto."""

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import delete
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool

from vps_api.database import DatabaseSession
from vps_api.recto import logbook
from vps_api.recto.example import EXAMPLES, example
from vps_api.recto.limits import Limiter, Rate, problem
from vps_api.recto.sandbox import SandboxError, inspect
from vps_bdd.models.recto import Check, Log

router = APIRouter(prefix="/api/recto", tags=["recto"])

# A file that comes slower than that is given up.
UPLOAD_SECONDS = 30
# Each file is read in a process of its own, that takes memory: one at a time, and a short
# queue.
READS_AT_ONCE = 1
MAX_WAITING = 8

CHECKS = Rate(120, 3600)
LOG_CHECKS = Rate(600, 3600)
NEW_LOGS = Rate(10, 3600)
ALL_NEW_LOGS = Rate(200, 3600)
BAD_SECRETS = Rate(30, 600)

PROBLEMS = {
    "unknown_file": "this is neither a PDF nor an XML file",
    "pdf_broken": "the PDF cannot be read",
    "pdf_locked": "the PDF needs a password",
    "pdf_without_xml": "the PDF carries no XML",
    "xml_broken": "the XML is not well formed",
    "xml_doctype": "a document type is not accepted",
    "xml_too_large": "the XML is too large",
    "not_an_invoice": "the XML is neither a CII nor a UBL invoice",
}


def _line(text: str) -> str:
    """A text on one line, without the characters that nobody sees."""
    line = " ".join(text.split())
    if not line.isprintable():
        raise ValueError("invisible characters are not accepted")
    return line


def _not_empty(text: str) -> str:
    if not text:
        raise ValueError("a text is needed")
    return text


class NewLog(BaseModel):
    name: Annotated[
        str, Field(max_length=80), AfterValidator(_line), AfterValidator(_not_empty)
    ]


Version = Annotated[str, Query(max_length=40, pattern=r"^[A-Za-z0-9._+-]*$")]


class Reading:
    """Who reads a file now, and who waits."""

    def __init__(self) -> None:
        self._turn = asyncio.Semaphore(READS_AT_ONCE)
        self._waiting = 0

    @asynccontextmanager
    async def turn(self) -> AsyncIterator[None]:
        if self._waiting >= MAX_WAITING:
            error = problem(429, "busy", "too many files at once, try again")
            error.headers = {"Retry-After": "5"}
            raise error
        self._waiting += 1
        try:
            await self._turn.acquire()
        finally:
            self._waiting -= 1
        try:
            yield
        finally:
            self._turn.release()


def limiter_of(request: Request) -> Limiter:
    limiter: Limiter = request.app.state.limiter
    return limiter


Limits = Annotated[Limiter, Depends(limiter_of)]


def address(request: Request) -> str:
    return request.client.host if request.client else ""


async def _read(request: Request) -> dict[str, Any]:
    """The report on the file of the request. The file is only ever in memory."""
    try:
        async with asyncio.timeout(UPLOAD_SECONDS):
            content = await request.body()
    except TimeoutError as error:
        raise problem(408, "too_slow", "the file did not come in time") from error
    if not content:
        raise problem(422, "empty", "the file is empty")
    reading: Reading = request.app.state.reading
    async with reading.turn():
        try:
            report = await inspect(content)
        except SandboxError as error:
            message = "the file asks for too much work"
            raise problem(422, "too_heavy", message) from error
    if code := report.get("problem"):
        raise problem(422, code, PROBLEMS[code], report["line"])
    return report


FILE: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {
            kind: {"schema": {"type": "string", "format": "binary"}}
            for kind in ("application/pdf", "application/xml")
        },
    }
}


@router.post("/check", openapi_extra=FILE)
async def check_file(request: Request, limiter: Limits) -> dict[str, Any]:
    """What is wrong in an invoice: a Factur-X PDF, or the XML of a CII or UBL one.

    The file is the body of the request. Nothing of it is kept.
    """
    limiter.hit("check", address(request), CHECKS)
    return await _read(request)


@router.get("/examples/{name}", response_class=Response)
def read_example(name: str) -> Response:
    """An invoice of invented companies."""
    if name not in EXAMPLES:
        raise problem(404, "unknown_example", "there is no such example")
    kind = "application/pdf" if name.endswith(".pdf") else "application/xml"
    disposition = {"Content-Disposition": f'attachment; filename="{name}"'}
    return Response(example(name), media_type=kind, headers=disposition)


# The logbooks.


@router.post("/logs", status_code=201)
def create_log(
    body: NewLog, request: Request, session: DatabaseSession, limiter: Limits
) -> dict[str, str]:
    """Creates a logbook. Its key is only given here: it is not kept."""
    limiter.hit("new log", address(request), NEW_LOGS)
    limiter.hit("new log", "", ALL_NEW_LOGS)
    key = logbook.create(session, body.name)
    if key is None:
        raise problem(429, "full", "there are too many logbooks")
    return {"key": key}


Secret = Annotated[str | None, Header(alias="Authorization", include_in_schema=False)]


def _authorize(
    session: Session, request: Request, limiter: Limiter, header: str | None
) -> Log:
    secret = logbook.bearer(header)
    log = logbook.open_log(session, secret) if secret else None
    if log is None:
        limiter.hit("bad secret", address(request), BAD_SECRETS)
        raise problem(401, "unknown_link", "this link opens nothing")
    return log


def current_log(
    request: Request, session: DatabaseSession, limiter: Limits, header: Secret = None
) -> Log:
    return _authorize(session, request, limiter, header)


CurrentLog = Annotated[Log, Depends(current_log)]


@router.get("/log")
def read_log(log: CurrentLog, session: DatabaseSession) -> dict[str, Any]:
    """The checks of the logbook, the last one first."""
    return logbook.read(session, log)


@router.delete("/log", status_code=204)
def delete_log(log: CurrentLog, session: DatabaseSession) -> None:
    """Deletes the logbook and all of its checks, at once."""
    session.delete(log)
    session.commit()


@router.delete("/log/checks/{check}", status_code=204)
def delete_check(check: UUID, log: CurrentLog, session: DatabaseSession) -> None:
    session.execute(delete(Check).where(Check.id == check, Check.log_id == log.id))
    session.commit()


@router.post("/log/checks", openapi_extra=FILE)
async def check_and_record(
    request: Request,
    limiter: Limits,
    header: Secret = None,
    version: Version = "",
    brief: bool = False,
) -> dict[str, Any]:
    """Checks a file, and keeps the codes of its faults in the logbook.

    With brief, the answer has no image of the pages: it is the one for a test in a pipeline.
    """
    sessions: sessionmaker[Session] = request.app.state.sessions

    # The database is not kept busy while the file is read.
    def with_session[Result](work: Callable[[Session], Result]) -> Result:
        with sessions() as session:
            return work(session)

    log_id = await run_in_threadpool(
        with_session,
        lambda session: _authorize(session, request, limiter, header).id,
    )
    limiter.hit("log check", str(log_id), LOG_CHECKS)
    report = await _read(request)
    await run_in_threadpool(
        with_session,
        lambda session: logbook.record(session, log_id, version, report),
    )
    if brief:
        return {
            key: report[key]
            for key in ("kind", "level", "errors", "warnings", "faults")
        }
    return report
