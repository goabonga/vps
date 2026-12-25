# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of the catalogue: what everybody sees, and the publication of a version."""

import asyncio
import base64
import binascii
import hashlib
import tempfile
from typing import IO, Annotated, Any

from fastapi import APIRouter, Header, Path, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from vps_api.chevetre import catalogue
from vps_api.chevetre.context import Context, Shared
from vps_api.chevetre.limits import Rate, problem
from vps_api.chevetre.package import NUMBER, SLUG, PackageError, read
from vps_api.chevetre.signature import SignatureError, verify
from vps_api.database import DatabaseSession
from vps_bdd.models.chevetre import Solution, Version

router = APIRouter()

PUBLICATIONS = Rate(60, 600)
SAMPLES = Rate(60, 600)
# The packages are read in memory, one at a time.
reading = asyncio.Lock()

Slug = Annotated[str, Path(pattern=f"^{SLUG.pattern}$", max_length=40)]
Number = Annotated[str, Path(pattern=f"^{NUMBER.pattern}$", max_length=20)]


def deliver(shared: Context, version: Version, cache: str = "no-store") -> Response:
    """The file of a version."""
    try:
        content = shared.store.open(version.sha256)
    except OSError as error:
        catalogue.logger.error("the package %s cannot be read", version.sha256)
        raise problem(503, "no-file", "the package cannot be read") from error
    headers = {
        "Content-Disposition": f'attachment; filename="{catalogue.file_name(version)}"',
        "Content-Length": str(version.size),
        "Cache-Control": cache,
    }
    return StreamingResponse(content, media_type="application/zip", headers=headers)


@router.get("/catalogue")
def show(shared: Shared, session: DatabaseSession) -> dict[str, Any]:
    """The solutions, their versions, the prices, and the keys that sign the packages."""
    settings = shared.settings
    return {
        "offer": {
            "month": settings.price_month,
            "year": settings.price_year,
            "currency": settings.currency,
            "note": settings.price_note,
            "terms_version": settings.terms_version,
            "grace_days": settings.grace_days,
        },
        # What is open: the page does not show a button that cannot work.
        "open": {
            "accounts": settings.sends_mail,
            "payment": settings.sells,
        },
        "signers": list(settings.signers),
        "solutions": catalogue.shown(session),
    }


@router.get(
    "/samples/{slug}/{number}",
    response_class=Response,
    responses={200: {"content": {"application/zip": {}}}},
)
def sample(
    slug: Slug,
    number: Number,
    request: Request,
    shared: Shared,
    session: DatabaseSession,
) -> Response:
    """A free solution: no account is needed, and nothing is recorded."""
    shared.limiter.hit("sample", request, SAMPLES)
    solution = session.get(Solution, slug)
    if not solution or not solution.free:
        raise problem(404, "unknown-version", "there is no such version")
    version = catalogue.version_of(session, slug, number)
    return deliver(shared, version, "public, max-age=3600")


@router.put("/packages", status_code=201)
async def publish(
    request: Request,
    response: Response,
    shared: Shared,
    session: DatabaseSession,
    chevetre_signature: Annotated[str, Header(max_length=4000)],
    chevetre_sha512: Annotated[str, Header(pattern="^[0-9a-f]{128}$")],
) -> dict[str, Any]:
    """Adds a version to the catalogue.

    The signature of the package is the only right that is needed. It is checked before the
    first byte of the package is read.
    """
    shared.limiter.hit("publish", request, PUBLICATIONS)
    try:
        signature = base64.b64decode(chevetre_signature, validate=True).decode("ascii")
        verify(signature, bytes.fromhex(chevetre_sha512), shared.settings.signer_keys)
    except (SignatureError, binascii.Error, UnicodeDecodeError) as error:
        text = "the package must be signed by a key of the catalogue"
        raise problem(403, "signature", text) from error
    with tempfile.TemporaryFile() as file:
        digest = hashlib.sha512()
        async for chunk in request.stream():
            digest.update(chunk)
            file.write(chunk)
        if digest.hexdigest() != chevetre_sha512:
            raise problem(
                403, "signature", "the package is not the one that was signed"
            )
        async with reading:
            answer, new = await run_in_threadpool(add, shared, session, file, signature)
    if not new:
        response.status_code = 200
    return answer


def add(
    shared: Context, session: DatabaseSession, file: IO[bytes], signature: str
) -> tuple[dict[str, Any], bool]:
    file.seek(0)
    try:
        package = read(file)
    except PackageError as error:
        raise problem(422, "package", str(error)) from error
    version, new = catalogue.publish(session, shared.store, package, file, signature)
    answer = {
        "slug": version.solution_slug,
        "version": version.number,
        "sha256": version.sha256,
    }
    return answer, new
