# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of Recto Verso, under /api/recto."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response

from vps_api.recto.example import EXAMPLES, example
from vps_api.recto.limits import Limiter, Rate, problem
from vps_api.recto.sandbox import SandboxError, inspect

router = APIRouter(prefix="/api/recto", tags=["recto"])

# A file that comes slower than that is given up.
UPLOAD_SECONDS = 30
# Each file is read in a process of its own, that takes memory: one at a time, and a short
# queue.
READS_AT_ONCE = 1
MAX_WAITING = 8

CHECKS = Rate(120, 3600)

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
