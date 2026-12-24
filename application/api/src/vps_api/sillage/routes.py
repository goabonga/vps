# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of sillage, under /api/sillage.

A space is opened by the secret of its link, in the Authorization header. A pipeline has a
token, that only sends the components of a version.
"""

import asyncio
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response
from pydantic import AfterValidator, BaseModel, Field, model_validator
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool

from vps_api.database import DatabaseSession
from vps_api.sillage import access, demo, store
from vps_api.sillage.findings import Choice, Finding
from vps_api.sillage.limits import Limiter, Rate, problem
from vps_api.sillage.sbom import MAX_BYTES, SbomError, read_sbom
from vps_api.sillage.store import Shipment, VersionView
from vps_api.sillage.vex import vex_of
from vps_bdd.models.sillage import Product, Space, Token, Version

router = APIRouter(prefix="/api/sillage", tags=["sillage"])

# A body that comes slower than that is given up.
UPLOAD_SECONDS = 60
# Files that arrive at the same time, each of 5 MB at most. They are read one by one.
UPLOADS_AT_ONCE = 8

NEW_SPACES = Rate(10, 3600)
ALL_NEW_SPACES = Rate(200, 3600)
BAD_SECRETS = Rate(30, 600)
UPLOADS = Rate(60, 3600)
CHECKS = Rate(20, 3600)
WRITES = Rate(600, 3600)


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


Line = AfterValidator(_line)
Name = Annotated[str, Field(max_length=80), Line, AfterValidator(_not_empty)]
VersionName = Annotated[str, Path(pattern=r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")]
Day = Annotated[date, Query(ge=date(1990, 1, 1), le=date(2100, 1, 1))]
Customers = Annotated[int, Query(ge=0, le=1_000_000)]


class NewSpace(BaseModel):
    name: Name


class ProductBody(BaseModel):
    name: Name
    private_prefixes: Annotated[
        list[Annotated[str, Field(max_length=100), Line, AfterValidator(_not_empty)]],
        Field(max_length=20),
    ] = []


class TokenBody(BaseModel):
    name: Name


class VersionBody(BaseModel):
    shipped_on: Annotated[date, Field(ge=date(1990, 1, 1), le=date(2100, 1, 1))]
    supported_until: (
        Annotated[date, Field(ge=date(1990, 1, 1), le=date(2100, 1, 1))] | None
    )
    customers: Annotated[int, Field(ge=0, le=1_000_000)] | None


Justification = Literal[
    "code_not_present",
    "code_not_reachable",
    "requires_configuration",
    "requires_dependency",
    "requires_environment",
    "protected_by_compiler",
    "protected_at_runtime",
    "protected_at_perimeter",
    "protected_by_mitigating_control",
]


class DecisionBody(BaseModel):
    """What the vendor says of some vulnerabilities, in some versions.

    An update of one component often answers for many of them at once.
    """

    versions: Annotated[list[UUID], Field(min_length=1, max_length=50)]
    vulnerabilities: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=100)]],
        Field(min_length=1, max_length=200),
    ]
    status: Literal["investigating", "affected", "not_affected", "fixed"]
    justification: Justification | Literal[""] = ""
    detail: Annotated[str, Field(max_length=1000), Line] = ""
    fixed_in: Annotated[str, Field(max_length=64), Line] = ""
    author: Annotated[str, Field(max_length=60), Line] = ""

    @model_validator(mode="after")
    def explained(self) -> "DecisionBody":
        """ "Not affected" needs its reason, and "fixed" its version."""
        if (self.status == "not_affected") != bool(self.justification):
            raise ValueError("a justification goes with not_affected")
        if self.status == "not_affected" and not self.detail:
            raise ValueError("not_affected needs an explanation")
        if (self.status == "fixed") != bool(self.fixed_in):
            raise ValueError("fixed_in goes with fixed")
        return self


def limiter_of(request: Request) -> Limiter:
    limiter: Limiter = request.app.state.limiter
    return limiter


Limits = Annotated[Limiter, Depends(limiter_of)]


def address(request: Request) -> str:
    return request.client.host if request.client else ""


def _authorize(
    session: Session, limiter: Limiter, client: str, secret: bytes | None
) -> Space:
    space = store.space_of(session, secret) if secret else None
    if space is None:
        limiter.hit("bad secret", client, BAD_SECRETS)
        raise problem(401, "unknown_link", "this link opens nothing")
    return space


def current_space(
    request: Request,
    session: DatabaseSession,
    limiter: Limits,
    authorization: Annotated[str | None, Header(include_in_schema=False)] = None,
) -> Space:
    secret = access.bearer(authorization, access.LINK)
    space = _authorize(session, limiter, address(request), secret)
    if request.method != "GET":
        limiter.hit("write", str(space.id), WRITES)
    return space


CurrentSpace = Annotated[Space, Depends(current_space)]


# What the interface reads.


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat(timespec="seconds") if moment else None


def _decision(choice: Choice) -> dict[str, Any]:
    return {
        "status": choice.status,
        "justification": choice.justification,
        "detail": choice.detail,
        "fixed_in": choice.fixed_in,
        "author": choice.author,
        "at": _iso(choice.created_at),
    }


def _finding(finding: Finding) -> dict[str, Any]:
    vulnerability = finding.vulnerability
    rated = vulnerability.rated
    return {
        "key": vulnerability.key,
        "names": vulnerability.identifiers,
        "summary": vulnerability.told.summary,
        "severity": {
            "level": rated.severity,
            "origin": rated.severity_origin,
            "source": rated.source,
            "score": rated.score,
            "vector": rated.vector,
        },
        "sources": [
            {"id": one.id, "name": one.source, "licence": one.licence}
            for one in vulnerability.advisories
        ],
        "published": _iso(vulnerability.published),
        "found_at": _iso(finding.found_at),
        "components": [
            {
                "ecosystem": component.ecosystem,
                "package": component.package,
                "version": component.version,
                "fixed": finding.fixes(component),
            }
            for component in finding.components
        ],
        "status": finding.status,
        "open": finding.is_open,
        "history": [_decision(choice) for choice in finding.history],
    }


def _is_later(finding: Finding, version: Version) -> bool:
    """Whether the vulnerability became known after the version was shipped."""
    published = finding.vulnerability.published
    return published is not None and published.date() > version.shipped_on


def _summary(view: VersionView) -> dict[str, Any]:
    version = view.version
    opened = [finding for finding in view.findings if finding.is_open]
    months: dict[str, dict[str, Any]] = {}
    for finding in view.findings:
        published = finding.vulnerability.published
        if published and _is_later(finding, version):
            # The findings are sorted: the first one of a month is the worst.
            month = months.setdefault(
                published.strftime("%Y-%m"),
                {"severity": finding.vulnerability.severity, "count": 0, "open": 0},
            )
            month["count"] += 1
            month["open"] += finding.is_open
    return {
        "id": str(version.id),
        "name": version.name,
        "shipped_on": version.shipped_on.isoformat(),
        "supported_until": version.supported_until.isoformat()
        if version.supported_until
        else None,
        "customers": version.customers,
        "components": version.component_count,
        "skipped": len(version.skipped) + len(view.refused),
        "waiting": version.first_checked_at is None,
        "asked": version.check_requested_at is not None,
        "checked_at": _iso(view.checked_at),
        "found": len(view.findings),
        "open": store.by_severity(opened),
        "known_at_shipping": sum(
            not _is_later(finding, version) for finding in view.findings
        ),
        "months": [{"month": key, **months[key]} for key in sorted(months)],
    }


def _product(product: Product) -> dict[str, Any]:
    return {
        "id": str(product.id),
        "name": product.name,
        "demo": product.demo,
        "private_prefixes": product.private_prefixes,
    }


def _version(view: VersionView) -> dict[str, Any]:
    version = view.version
    skipped = [
        {"name": name, "version": number, "reason": reason}
        for name, number, reason in version.skipped
    ]
    skipped += [
        {"name": item.package, "version": item.version, "reason": "refused"}
        for item in view.refused
    ]
    return {
        **_summary(view),
        "product": _product(view.product),
        "format": version.format,
        "digest": version.digest,
        "uploaded_at": _iso(version.uploaded_at),
        "skipped": skipped,
        "findings": [
            {**_finding(finding), "later": _is_later(finding, version)}
            for finding in view.findings
        ],
    }


# The space.


@router.post("/spaces", status_code=201)
def create_space(
    body: NewSpace, request: Request, session: DatabaseSession, limiter: Limits
) -> dict[str, str]:
    """Creates a space. Its key is only given here: it is not kept."""
    limiter.hit("new space", address(request), NEW_SPACES)
    limiter.hit("new space", "", ALL_NEW_SPACES)
    if (session.scalar(select(func.count(Space.id))) or 0) >= store.MAX_SPACES:
        raise problem(503, "service_full", "the service is full")
    key = access.new_secret(access.LINK)
    session.add(Space(name=body.name, secret_hash=access.hash_of(key)))
    session.commit()
    return {"key": key}


@router.get("/space")
def read_space(space: CurrentSpace, session: DatabaseSession) -> dict[str, Any]:
    """The products of the space, and where each of their versions stands."""
    view = store.load(session, space.id)
    answered, outage = store.last_runs(session)
    versions: dict[UUID, list[dict[str, Any]]] = {}
    for item in view.versions:
        versions.setdefault(item.product.id, []).append(_summary(item))
    return {
        "name": space.name,
        "deleted_on": (space.used_at + store.UNUSED).date().isoformat(),
        "osv": {
            "answered_at": _iso(answered),
            "outage_at": _iso(outage.finished_at) if outage else None,
        },
        "products": [
            {**_product(product), "versions": versions.get(product.id, [])}
            for product in view.products
        ],
    }


@router.patch("/space", status_code=204)
def rename_space(body: NewSpace, space: CurrentSpace, session: DatabaseSession) -> None:
    space.name = body.name
    session.commit()


@router.delete("/space", status_code=204)
def delete_space(space: CurrentSpace, session: DatabaseSession) -> None:
    """Deletes the space and all that it holds, now."""
    session.execute(delete(Space).where(Space.id == space.id))
    session.commit()


@router.post("/space/key")
def renew_key(space: CurrentSpace, session: DatabaseSession) -> dict[str, str]:
    """Gives another key: the previous link opens nothing any more."""
    key = access.new_secret(access.LINK)
    space.secret_hash = access.hash_of(key)
    session.commit()
    return {"key": key}


# The products.


def _check_name(
    session: Session, space: UUID, name: str, product: UUID | None = None
) -> None:
    query = select(Product.id).where(Product.space_id == space, Product.name == name)
    found = session.scalar(query)
    if found and found != product:
        raise problem(409, "name_taken", "another product has this name")


def _add_product(
    session: Session, space: UUID, name: str, prefixes: list[str], example: bool = False
) -> Product:
    store.lock(session, space)
    _check_name(session, space, name)
    count = select(func.count(Product.id)).where(Product.space_id == space)
    if (session.scalar(count) or 0) >= store.MAX_PRODUCTS:
        raise problem(409, "full", f"a space holds {store.MAX_PRODUCTS} products")
    product = Product(
        space_id=space, name=name, private_prefixes=prefixes, demo=example
    )
    session.add(product)
    session.flush()
    return product


@router.post("/products", status_code=201)
def create_product(
    body: ProductBody, space: CurrentSpace, session: DatabaseSession
) -> dict[str, Any]:
    product = _add_product(session, space.id, body.name, body.private_prefixes)
    session.commit()
    return _product(product)


@router.post("/demo", status_code=201)
def create_demo(space: CurrentSpace, session: DatabaseSession) -> dict[str, Any]:
    """Adds an example: an invented product, made of real packages."""
    product = _add_product(session, space.id, demo.NAME, list(demo.PRIVATE), True)
    for example in demo.EXAMPLES:
        store.save_version(
            session,
            product,
            example.name,
            example.sbom,
            read_sbom(example.sbom, demo.PRIVATE),
            Shipment(example.shipped_on, example.supported_until, example.customers),
        )
    session.commit()
    return _product(product)


@router.put("/products/{product_id}")
def change_product(
    product_id: UUID, body: ProductBody, space: CurrentSpace, session: DatabaseSession
) -> dict[str, Any]:
    """Changes the name of a product, and which packages the next files keep private."""
    store.lock(session, space.id)
    product = store.product_in(session, space.id, product_id)
    _check_name(session, space.id, body.name, product.id)
    product.name = body.name
    product.private_prefixes = body.private_prefixes
    session.commit()
    return _product(product)


@router.delete("/products/{product_id}", status_code=204)
def delete_product(
    product_id: UUID, space: CurrentSpace, session: DatabaseSession
) -> None:
    session.delete(store.product_in(session, space.id, product_id))
    session.commit()


@router.post("/products/{product_id}/check", status_code=202)
def check_product(
    product_id: UUID, space: CurrentSpace, session: DatabaseSession, limiter: Limits
) -> None:
    """Asks the worker to check every version of a product now."""
    product = store.product_in(session, space.id, product_id)
    limiter.hit("check", str(space.id), CHECKS)
    store.request_check(session, product.id)
    session.commit()


# The tokens of the pipelines.


@router.get("/products/{product_id}/tokens")
def list_tokens(
    product_id: UUID, space: CurrentSpace, session: DatabaseSession
) -> list[dict[str, Any]]:
    product = store.product_in(session, space.id, product_id)
    tokens = session.scalars(
        select(Token).where(Token.product_id == product.id).order_by(Token.created_at)
    )
    return [
        {
            "id": str(token.id),
            "name": token.name,
            "created_at": _iso(token.created_at),
            "used_at": _iso(token.used_at),
        }
        for token in tokens
    ]


@router.post("/products/{product_id}/tokens", status_code=201)
def create_token(
    product_id: UUID, body: TokenBody, space: CurrentSpace, session: DatabaseSession
) -> dict[str, str]:
    """Creates a token for a pipeline. It is only given here: it is not kept."""
    store.lock(session, space.id)
    product = store.product_in(session, space.id, product_id)
    count = select(func.count(Token.id)).where(Token.product_id == product.id)
    if (session.scalar(count) or 0) >= store.MAX_TOKENS:
        raise problem(409, "full", f"a product has {store.MAX_TOKENS} tokens")
    secret = access.new_secret(access.PIPELINE)
    session.add(
        Token(product_id=product.id, name=body.name, secret_hash=access.hash_of(secret))
    )
    session.commit()
    return {"token": secret}


@router.delete("/products/{product_id}/tokens/{token_id}", status_code=204)
def delete_token(
    product_id: UUID, token_id: UUID, space: CurrentSpace, session: DatabaseSession
) -> None:
    product = store.product_in(session, space.id, product_id)
    session.execute(
        delete(Token).where(Token.id == token_id, Token.product_id == product.id)
    )
    session.commit()


# The versions.


async def _receive(request: Request) -> bytes:
    content = bytearray()
    try:
        async with asyncio.timeout(UPLOAD_SECONDS):
            async for chunk in request.stream():
                content += chunk
                if len(content) > MAX_BYTES:
                    raise problem(413, "too_large", "the file is larger than 5 MB")
    except TimeoutError as error:
        raise problem(408, "too_slow", "the file did not arrive in time") from error
    return bytes(content)


async def _upload(
    request: Request, name: str, product_id: UUID | None, shipment: Shipment
) -> dict[str, Any]:
    """Reads a file: no connection to the database is held while it arrives."""
    sessions: sessionmaker[Session] = request.app.state.sessions
    limiter = limiter_of(request)
    header = request.headers.get("authorization")
    client = address(request)

    def authorize() -> tuple[UUID, UUID, tuple[str, ...]]:
        with sessions() as session:
            if product_id is None:
                secret = access.bearer(header, access.PIPELINE)
                product = store.product_of_token(session, secret) if secret else None
                if product is None:
                    limiter.hit("bad secret", client, BAD_SECRETS)
                    raise problem(401, "unknown_token", "this token is not known")
            else:
                space = _authorize(
                    session, limiter, client, access.bearer(header, access.LINK)
                )
                product = store.product_in(session, space.id, product_id)
            limiter.hit("upload", str(product.space_id), UPLOADS)
            return product.space_id, product.id, tuple(product.private_prefixes)

    space, product, prefixes = await run_in_threadpool(authorize)

    def save(content: bytes) -> dict[str, Any]:
        try:
            sbom = read_sbom(content, prefixes)
        except SbomError as error:
            raise problem(422, error.code, str(error)) from error
        with sessions() as session:
            owner = store.product_in(session, space, product)
            version = store.save_version(session, owner, name, content, sbom, shipment)
            answer = {
                "id": str(version.id),
                "product": owner.name,
                "version": version.name,
                "format": sbom.format,
                "components": len(sbom.components),
                "skipped": len(sbom.skipped),
            }
            session.commit()
            return answer

    waiting: asyncio.Semaphore = request.app.state.uploads
    if waiting.locked():
        busy = problem(503, "busy", "other files are being read, try again")
        busy.headers = {"Retry-After": "10"}
        raise busy
    async with waiting:
        content = await _receive(request)
        async with request.app.state.reading:
            return await run_in_threadpool(save, content)


FILE: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "description": "A CycloneDX or SPDX 2 file, in JSON, of 5 MB at most",
        "content": {"application/json": {"schema": {"type": "object"}}},
    }
}


@router.put("/products/{product_id}/versions/{name}", openapi_extra=FILE)
async def upload_version(
    request: Request,
    product_id: UUID,
    name: VersionName,
    shipped_on: Day | None = None,
    supported_until: Day | None = None,
    customers: Customers | None = None,
) -> dict[str, Any]:
    """Sends the components of a version, new or not, from the interface."""
    shipment = Shipment(shipped_on, supported_until, customers)
    return await _upload(request, name, product_id, shipment)


@router.put("/push/{name}", openapi_extra=FILE)
async def push_version(
    request: Request, name: VersionName, shipped_on: Day | None = None
) -> dict[str, Any]:
    """Sends the components of a version from a pipeline: its token names the product."""
    return await _upload(request, name, None, Shipment(shipped_on))


def _load_version(session: Session, space: UUID, version: UUID) -> VersionView:
    product = store.version_in(session, space, version).product_id
    return store.load(session, space, product, version).versions[0]


@router.get("/versions/{version_id}")
def read_version(
    version_id: UUID, space: CurrentSpace, session: DatabaseSession
) -> dict[str, Any]:
    """A version, its vulnerabilities, and what was decided about them."""
    return _version(_load_version(session, space.id, version_id))


@router.patch("/versions/{version_id}", status_code=204)
def change_version(
    version_id: UUID, body: VersionBody, space: CurrentSpace, session: DatabaseSession
) -> None:
    version = store.version_in(session, space.id, version_id)
    version.shipped_on = body.shipped_on
    version.supported_until = body.supported_until
    version.customers = body.customers
    session.commit()


@router.delete("/versions/{version_id}", status_code=204)
def delete_version(
    version_id: UUID, space: CurrentSpace, session: DatabaseSession
) -> None:
    session.delete(store.version_in(session, space.id, version_id))
    session.commit()


@router.get("/versions/{version_id}/vex")
def export_vex(
    version_id: UUID, space: CurrentSpace, session: DatabaseSession, response: Response
) -> dict[str, Any]:
    """The answers of the vendor about a version, as a CycloneDX VEX document."""
    view = _load_version(session, space.id, version_id)
    # The name of the product may hold any character: it is not in the header.
    file = f"vex-{view.version.name}.cdx.json"
    response.headers["Content-Disposition"] = f'attachment; filename="{file}"'
    return vex_of(view, store.utc_now())


# What changed, and what is decided.


@router.get("/changes")
def read_changes(
    space: CurrentSpace,
    session: DatabaseSession,
    days: Annotated[int, Query(ge=1, le=90)] = 7,
) -> list[dict[str, Any]]:
    """What changed for the versions already checked, the last change first.

    What the first check of a version finds is not a change: it is where it starts.
    """
    since = store.utc_now() - timedelta(days=days)
    view = store.load(session, space.id, gone_since=since)
    changes: dict[tuple[str, UUID, str], dict[str, Any]] = {}

    def add(kind: str, item: VersionView, finding: Finding, at: datetime) -> None:
        change = changes.setdefault(
            (kind, item.product.id, finding.vulnerability.key),
            {
                "kind": kind,
                "at": _iso(at),
                "product": _product(item.product),
                "versions": [],
                **_finding(finding),
                "previous": finding.vulnerability.rated.previous_severity,
            },
        )
        change["at"] = max(change["at"], _iso(at) or "")
        change["versions"].append(
            {
                "id": str(item.version.id),
                "name": item.version.name,
                "customers": item.version.customers,
                "status": finding.status,
            }
        )

    for item in view.versions:
        first = item.version.first_checked_at
        if first is None:
            continue
        for finding in item.findings:
            changed = finding.vulnerability.rated.severity_changed_at
            if finding.gone_at:
                if finding.gone_at > first:
                    add("withdrawn", item, finding, finding.gone_at)
            elif finding.found_at >= since and finding.found_at > first:
                add("new", item, finding, finding.found_at)
            elif changed and changed >= since and changed > first:
                add("severity", item, finding, changed)
    return sorted(changes.values(), key=lambda change: change["at"], reverse=True)


@router.post("/decisions", status_code=201)
def decide(
    body: DecisionBody, space: CurrentSpace, session: DatabaseSession
) -> dict[str, int]:
    """Adds a dated decision to the log of each version. Nothing is ever replaced.

    A version that does not have one of the vulnerabilities gets no decision about it.
    """
    store.lock(session, space.id)
    names: list[tuple[UUID, str]] = []
    for version in dict.fromkeys(body.versions):
        findings = _load_version(session, space.id, version).findings
        for name in dict.fromkeys(body.vulnerabilities):
            if vulnerability := store.named(findings, name):
                names.append((version, vulnerability.key))
    if not names:
        text = "none of the versions has one of these vulnerabilities"
        raise problem(404, "unknown_vulnerability", text)
    names = list(dict.fromkeys(names))
    if store.count_decisions(session, space.id) + len(names) > store.MAX_DECISIONS:
        raise problem(409, "full", f"a space holds {store.MAX_DECISIONS} decisions")
    decision = body.model_dump(exclude={"versions", "vulnerabilities"})
    store.add_decisions(session, names, decision)
    session.commit()
    return {"decisions": len(names)}
