# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of accroc, under /api/accroc.

A space is opened by the secret of its link, in the Authorization header. A pipeline has a secret
of its own, that can only send a description and read what it breaks. No address that a
description holds is ever called.
"""

from datetime import datetime
from itertools import islice
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Path, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from vps_api.accroc import access, demo, report, store, words
from vps_api.accroc.compare import BREAKS, Use, shape_of
from vps_api.accroc.limits import Limiter, Rate, Workshop, problem, upload
from vps_api.accroc.reading import MAX_BYTES, ReadingError, clean, read
from vps_api.accroc.schema import READ, SENT, Document, walk
from vps_api.database import DatabaseSession
from vps_bdd.models.accroc import Api, Report, Space

router = APIRouter(prefix="/api/accroc", tags=["accroc"], max_body_size=1024 * 1024)

NEW_SPACES = Rate(20, 3600)
ALL_NEW_SPACES = Rate(300, 3600)
BAD_SECRETS = Rate(30, 600)
WRITES = Rate(300, 3600)
# Each of them reads a whole description.
READINGS = Rate(600, 3600)

# The fields that the page can show for one operation, in each direction.
MAX_SHOWN = 1500


def _line(text: str) -> str:
    """A text on one line, that is not empty, without characters that nobody sees."""
    line = " ".join(clean(text).split())
    if not line or not line.isprintable():
        raise ValueError("a text on one line is needed")
    return line


Name = Annotated[str, Field(min_length=1, max_length=80), AfterValidator(_line)]


class Named(BaseModel):
    name: Name


Address = Annotated[str, Field(min_length=1, max_length=2000)]
Addresses = Annotated[list[Address], Field(max_length=store.MAX_FIELDS)]
Scalar = Annotated[str, Field(max_length=200)] | bool | int | float


class UseBody(BaseModel):
    """What the team uses of one operation."""

    model_config = ConfigDict(strict=True)

    method: Annotated[str, Field(pattern="^[a-zA-Z]{1,20}$")]
    path: Annotated[str, Field(min_length=1, max_length=500)]
    sends: Addresses = []
    reads: Addresses = []
    values: Annotated[
        dict[Address, Annotated[list[Scalar], Field(max_length=100)]],
        Field(max_length=100),
    ] = {}


class UsesBody(BaseModel):
    uses: Annotated[list[UseBody], Field(max_length=store.MAX_USES)]


def limiter_of(request: Request) -> Limiter:
    limiter: Limiter = request.app.state.limiter
    return limiter


def workshop_of(request: Request) -> Workshop:
    workshop: Workshop = request.app.state.workshop
    return workshop


Limits = Annotated[Limiter, Depends(limiter_of)]
Shop = Annotated[Workshop, Depends(workshop_of)]
Authorization = Annotated[str | None, Header(include_in_schema=False)]


def _client(request: Request) -> str:
    return request.client.host if request.client else ""


def current_space(
    request: Request,
    session: DatabaseSession,
    limiter: Limits,
    authorization: Authorization = None,
) -> Space:
    secret = access.bearer(authorization, access.LINK)
    space = store.open_space(session, secret) if secret else None
    if space is None:
        limiter.hit("bad secret", _client(request), BAD_SECRETS)
        raise problem(
            401, "unknown_link", "This link opens nothing, or no longer does."
        )
    if request.method != "GET":
        limiter.hit("write", str(space.id), WRITES)
    # The connection goes back: the body of the request may be long to come.
    session.commit()
    return space


CurrentSpace = Annotated[Space, Depends(current_space)]


def current_api(api_id: UUID, space: CurrentSpace, session: DatabaseSession) -> Api:
    api = session.scalar(select(Api).where(Api.id == api_id, Api.space_id == space.id))
    if api is None:
        raise store.not_found()
    session.commit()
    return api


def pushed_api(
    request: Request,
    session: DatabaseSession,
    limiter: Limits,
    authorization: Authorization = None,
) -> Api:
    secret = access.bearer(authorization, access.PIPELINE)
    api = store.open_push(session, secret) if secret else None
    if api is None:
        limiter.hit("bad secret", _client(request), BAD_SECRETS)
        raise problem(
            401, "unknown_token", "This token opens nothing, or no longer does."
        )
    limiter.hit("write", str(api.space_id), WRITES)
    session.commit()
    return api


CurrentApi = Annotated[Api, Depends(current_api)]
PushedApi = Annotated[Api, Depends(pushed_api)]
Upload = Annotated[bytes, Depends(upload)]

# How the documentation shows a route that takes a description.
FILE: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {
            kind: {"schema": {"type": "object"}}
            for kind in ("application/json", "application/yaml")
        },
    }
}


def _document(body: bytes) -> Document:
    try:
        document = Document(read(body))
    except ReadingError as error:
        text = words.refusal(error.code, error.detail)
        raise problem(422, error.code, text) from error
    if not document.operations:
        raise problem(422, "no_operation", words.refusal("no_operation", ""))
    return document


# What the page reads.


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def _report_line(row: Report) -> dict[str, Any]:
    return {
        "id": row.id,
        "verdict": row.verdict,
        "breaks": row.breaks,
        "checks": row.checks,
        "old_version": row.old_version,
        "new_version": row.new_version,
        "created_at": _iso(row.created_at),
    }


def _description(session: Session, api: Api, role: str) -> dict[str, Any] | None:
    found = store.find_description(session, api.id, role)
    if found is None:
        return None
    return {
        "title": found.title,
        "version": found.version,
        "operations": found.operations,
        "received_at": _iso(found.received_at),
    }


def _use(use: Use) -> dict[str, Any]:
    return {
        "method": use.method,
        "path": use.path,
        "sends": sorted(use.sends),
        "reads": sorted(use.reads),
        "values": {address: list(given) for address, given in use.values},
    }


def _api(session: Session, api: Api) -> dict[str, Any]:
    return {
        "id": str(api.id),
        "name": api.name,
        "reference": _description(session, api, store.REFERENCE),
        "candidate": _description(session, api, store.CANDIDATE),
        "uses": [_use(use) for use in store.uses_of(session, api.id)],
        "reports": [_report_line(row) for row in store.reports_of(session, api.id)],
        "has_token": api.push_hash is not None,
    }


# The space.


def _limit_spaces(request: Request, limiter: Limiter) -> None:
    limiter.hit("new space", _client(request), NEW_SPACES)
    limiter.hit("new space", "", ALL_NEW_SPACES)


@router.post("/spaces", status_code=201)
def create_space(
    body: Named, request: Request, session: DatabaseSession, limiter: Limits
) -> dict[str, str]:
    """Creates a space. Its key is only given here: it is not kept."""
    _limit_spaces(request, limiter)
    key = access.new_secret(access.LINK)
    store.new_space(session, body.name, access.hash_of(key), demo=False)
    session.commit()
    return {"key": key}


@router.post("/demo", status_code=201)
def create_demo(
    request: Request, session: DatabaseSession, limiter: Limits, shop: Shop
) -> dict[str, str]:
    """Creates a space that lives for a day, with an example ready to read."""
    _limit_spaces(request, limiter)
    key = access.new_secret(access.LINK)
    with shop.working():
        space = store.new_space(session, demo.SPACE, access.hash_of(key), demo=True)
        before, after = demo.descriptions()
        api = store.add_api(session, space.id, demo.API)
        store.put_description(session, api.id, store.REFERENCE, before)
        store.put_description(session, api.id, store.CANDIDATE, after)
        store.put_uses(session, api.id, demo.USES)
        content = report.compare(before, after, demo.USES)
        store.add_report(session, api.id, content)
        session.commit()
        return {"key": key, "api": str(api.id)}


@router.get("/space")
def read_space(space: CurrentSpace, session: DatabaseSession) -> dict[str, Any]:
    """The APIs that the team follows, and the last report of each one."""
    apis = session.scalars(
        select(Api).where(Api.space_id == space.id).order_by(Api.created_at, Api.id)
    ).all()
    listed = []
    for api in apis:
        reports = store.reports_of(session, api.id)
        listed.append(
            {
                "id": str(api.id),
                "name": api.name,
                "reference": _description(session, api, store.REFERENCE),
                "uses": len(store.uses_of(session, api.id)),
                "last": _report_line(reports[0]) if reports else None,
            }
        )
    return {
        "name": space.name,
        "demo": space.demo,
        "expires_at": _iso(space.expires_at),
        "apis": listed,
    }


@router.delete("/space", status_code=204)
def delete_space(space: CurrentSpace, session: DatabaseSession) -> None:
    """Deletes the space at once, with everything that it holds."""
    session.execute(delete(Space).where(Space.id == space.id))
    session.commit()


@router.post("/apis", status_code=201)
def create_api(
    body: Named, space: CurrentSpace, session: DatabaseSession
) -> dict[str, Any]:
    """Follows one more API."""
    api = store.add_api(session, space.id, body.name)
    session.commit()
    return _api(session, api)


@router.get("/apis/{api_id}")
def read_api(api: CurrentApi, session: DatabaseSession) -> dict[str, Any]:
    """One API: its descriptions, what the team uses of it, its reports."""
    return _api(session, api)


@router.delete("/apis/{api_id}", status_code=204)
def delete_api(api: CurrentApi, session: DatabaseSession) -> None:
    """Stops following an API, and deletes what was kept of it."""
    session.execute(delete(Api).where(Api.id == api.id))
    session.commit()


# The descriptions.


@router.put("/apis/{api_id}/reference", openapi_extra=FILE, max_body_size=MAX_BYTES)
def put_reference(
    api: CurrentApi, session: DatabaseSession, shop: Shop, body: Upload
) -> dict[str, Any]:
    """The description that the code of the team was written for, in JSON or in YAML."""
    with shop.working():
        document = _document(body)
        lost = _refer(session, api, document)
        return {"api": _api(session, api), "lost": lost}


def _refer(session: Session, api: Api, document: Document) -> list[str]:
    """Makes it the reference. What the team used and that it does not have is forgotten."""
    uses, lost = store.fitted(document, store.uses_of(session, api.id))
    store.put_description(session, api.id, store.REFERENCE, document)
    store.put_uses(session, api.id, uses)
    session.commit()
    return lost[: store.MAX_USES]


def _check(session: Session, api: Api, body: bytes) -> dict[str, Any]:
    """Compares a new description, and keeps it with its report."""
    new = _document(body)
    old = store.load(session, api.id, store.REFERENCE)
    uses = store.uses_of(session, api.id)
    if not uses:
        text = "First say what you use of this API."
        raise problem(409, "no_use", text)
    content = report.compare(old, new, uses)
    store.put_description(session, api.id, store.CANDIDATE, new)
    row = store.add_report(session, api.id, content)
    session.commit()
    return {**_report_line(row), "content": content}


@router.post(
    "/apis/{api_id}/checks",
    status_code=201,
    openapi_extra=FILE,
    max_body_size=MAX_BYTES,
)
def check(
    api: CurrentApi, session: DatabaseSession, shop: Shop, body: Upload
) -> dict[str, Any]:
    """What a new description breaks for the team, and what it can ignore."""
    with shop.working():
        return _check(session, api, body)


@router.post("/apis/{api_id}/adopt")
def adopt(api: CurrentApi, session: DatabaseSession, shop: Shop) -> dict[str, Any]:
    """The code of the team is up to date: the last description becomes the reference."""
    with shop.working():
        document = store.load(session, api.id, store.CANDIDATE)
        lost = _refer(session, api, document)
        return {"api": _api(session, api), "lost": lost}


@router.get("/apis/{api_id}/reports/{number}")
def read_report(
    api: CurrentApi,
    number: Annotated[int, Path(ge=1, le=2**63 - 1)],
    session: DatabaseSession,
) -> dict[str, Any]:
    row = store.find_report(session, api.id, number)
    if row is None:
        raise problem(404, "not_found", "This report is not kept, or no longer.")
    return {**_report_line(row), "content": row.content}


# What the team uses.


@router.get("/apis/{api_id}/operations")
def read_operations(
    api: CurrentApi, session: DatabaseSession, limiter: Limits, shop: Shop
) -> dict[str, Any]:
    """The operations of the reference, and the addresses where it is served."""
    limiter.hit("reading", str(api.space_id), READINGS)
    with shop.working():
        document = store.load(session, api.id, store.REFERENCE)
    return {
        "servers": report.servers_of(document)[:20],
        "operations": [
            {
                "method": one.method,
                "path": one.path,
                "summary": words.cut(str(one.raw.get("summary") or ""), 160),
                "deprecated": one.raw.get("deprecated") is True,
            }
            for one in document.operations.values()
        ],
    }


@router.get("/apis/{api_id}/fields")
def read_fields(
    api: CurrentApi,
    method: Annotated[str, Query(pattern="^[a-zA-Z]{1,20}$")],
    path: Annotated[str, Query(min_length=1, max_length=500)],
    session: DatabaseSession,
    limiter: Limits,
    shop: Shop,
) -> dict[str, Any]:
    """The fields that an operation exchanges, the nearest first."""
    limiter.hit("reading", str(api.space_id), READINGS)
    with shop.working():
        document = store.load(session, api.id, store.REFERENCE)
        operation = document.find(method, path)
        if operation is None:
            raise problem(404, "not_found", "This operation is not in the API.")
        sends = _fields(document, document.sent(operation), SENT)
        reads = _fields(document, document.read(operation), READ)
    return {
        "sends": sends[:MAX_SHOWN],
        "reads": reads[:MAX_SHOWN],
        "partial": max(len(sends), len(reads)) > MAX_SHOWN,
    }


def _fields(
    document: Document, roots: dict[str, Any], direction: str
) -> list[dict[str, Any]]:
    found = []
    for address, view, required in islice(
        walk(document, roots, direction), MAX_SHOWN + 1
    ):
        # Every call fills the path: there is nothing to choose there.
        if address.partition("/")[0] == "path":
            continue
        field = {
            "address": address,
            "type": words.shape(shape_of(view)),
            "required": required,
        }
        if view.enum and direction == SENT:
            field["values"] = [
                one
                for one in view.enum[:100]
                if isinstance(one, str | int | float) and len(str(one)) <= 200
            ]
        found.append(field)
    return found


@router.put("/apis/{api_id}/uses")
def put_uses(
    body: UsesBody, api: CurrentApi, session: DatabaseSession, shop: Shop
) -> dict[str, Any]:
    """Replaces what the team uses, and says again what the last description breaks."""
    asked = [
        Use(
            one.method.lower(),
            one.path,
            frozenset(one.sends),
            frozenset(one.reads),
            tuple((address, tuple(given)) for address, given in one.values.items()),
        )
        for one in body.uses
    ]
    with shop.working():
        document = store.load(session, api.id, store.REFERENCE)
        uses, lost = store.fitted(document, asked)
        if lost:
            text = "Not in the reference description: " + ", ".join(lost[:5])
            raise problem(422, "unknown_field", words.cut(text, 400))
        store.put_uses(session, api.id, uses)
        if uses and store.find_description(session, api.id, store.CANDIDATE):
            new = store.load(session, api.id, store.CANDIDATE)
            content = report.compare(document, new, uses)
            store.add_report(session, api.id, content, instead=True)
        session.commit()
        return _api(session, api)


# The pipeline.


@router.post("/apis/{api_id}/token", status_code=201)
def create_token(api: CurrentApi, session: DatabaseSession) -> dict[str, str]:
    """A secret for a pipeline. It replaces the one before, and is only given here."""
    token = access.new_secret(access.PIPELINE)
    api.push_hash = access.hash_of(token)
    session.commit()
    return {"token": token}


@router.delete("/apis/{api_id}/token", status_code=204)
def delete_token(api: CurrentApi, session: DatabaseSession) -> None:
    api.push_hash = None
    session.commit()


@router.post(
    "/push",
    openapi_extra=FILE,
    max_body_size=MAX_BYTES,
    response_class=PlainTextResponse,
    responses={409: {"description": "With strict, something breaks for the team"}},
)
def push(
    api: PushedApi,
    session: DatabaseSession,
    shop: Shop,
    body: Upload,
    strict: Annotated[
        bool, Query(description="Answer 409 when something breaks")
    ] = False,
    json: Annotated[bool, Query(description="Answer in JSON, not in text")] = False,
) -> Response:
    """Sends a new description from a pipeline, and answers with what it breaks."""
    with shop.working():
        found = _check(session, api, body)
    status = 409 if strict and found["verdict"] == BREAKS else 200
    if json:
        return JSONResponse(found, status)
    return PlainTextResponse(report.as_text(found["content"], api.name), status)
