# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The packages that are published: where they are, and what the page says of them."""

import hashlib
import logging
import os
import re
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import IO, Any, Protocol

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from vps_api.chevetre.limits import problem
from vps_api.chevetre.package import Package
from vps_bdd.models.chevetre import Solution, Version

logger = logging.getLogger("uvicorn.error")

CHUNK = 64 * 1024


class Store(Protocol):
    """Keeps the packages by their SHA-256: no name ever comes from a visitor."""

    def put(self, sha256: str, file: IO[bytes]) -> None: ...

    def open(self, sha256: str) -> Iterator[bytes]:
        """Fails at once, not at the first bytes, when the package is not there."""
        ...


class Directory:
    """A directory, outside of the repository. An S3 bucket would have the same two methods."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, sha256: str) -> Path:
        if not re.fullmatch("[0-9a-f]{64}", sha256):
            raise ValueError("a package is named by its SHA-256")
        return self.root / f"{sha256}.zip"

    def put(self, sha256: str, file: IO[bytes]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        # Another name until it is whole: nobody reads half of it.
        with tempfile.NamedTemporaryFile(dir=self.root, delete=False) as written:
            try:
                file.seek(0)
                while chunk := file.read(CHUNK):
                    written.write(chunk)
                written.flush()
                os.fsync(written.fileno())
                os.replace(written.name, self.path(sha256))
            except BaseException:
                os.unlink(written.name)
                raise

    def open(self, sha256: str) -> Iterator[bytes]:
        file = self.path(sha256).open("rb")

        def read() -> Iterator[bytes]:
            with file:
                while chunk := file.read(CHUNK):
                    yield chunk

        return read()


def publish(
    session: Session, store: Store, package: Package, file: IO[bytes], signature: str
) -> tuple[Version, bool]:
    """Adds a version, and says whether it is new: sending the same package again is harmless.

    A version that is published never changes. Its customers would not know which one they have.
    """
    said = package.description
    major, minor, patch = package.numbers
    digest = hashlib.sha256()
    file.seek(0)
    while chunk := file.read(CHUNK):
        digest.update(chunk)
    sha256, size = digest.hexdigest(), file.tell()
    texts = {
        "title": said.title,
        "summary": said.summary,
        "license": said.license,
        "contents": said.contents,
        "requirements": said.requirements,
    }
    session.execute(
        insert(Solution)
        .values(slug=said.slug, free=said.free, **texts)
        .on_conflict_do_nothing()
    )
    # Two publications of the same solution wait for each other.
    solution = session.get_one(Solution, said.slug, with_for_update=True)
    if solution.free != said.free:
        # Its former versions would open with it, or close.
        raise problem(409, "free-changed", "a solution stays free, or stays paid")
    versions = {version.number: version for version in versions_of(session, said.slug)}
    if known := versions.get(said.version):
        if known.sha256 != sha256:
            raise problem(409, "published", "this version exists: publish another one")
        # The same bytes: when their file was lost, it is back.
        store.put(sha256, file)
        return known, False
    if all(
        (one.major, one.minor, one.patch) < package.numbers for one in versions.values()
    ):
        for name, value in texts.items():
            setattr(solution, name, value)
    version = Version(
        solution_slug=said.slug,
        major=major,
        minor=minor,
        patch=patch,
        changelog=package.changelog,
        docs=[
            {"slug": doc.slug, "title": doc.title, "text": doc.text}
            for doc in package.docs
        ],
        files=package.files,
        size=size,
        sha256=sha256,
        signature=signature,
    )
    session.add(version)
    # First the file: a version of the catalogue can always be downloaded.
    store.put(sha256, file)
    session.commit()
    return version, True


def versions_of(session: Session, slug: str) -> list[Version]:
    """From the last one to the first one."""
    query = select(Version).where(Version.solution_slug == slug)
    order = (Version.major.desc(), Version.minor.desc(), Version.patch.desc())
    return list(session.scalars(query.order_by(*order)))


def version_of(session: Session, slug: str, number: str) -> Version:
    for version in versions_of(session, slug):
        if version.number == number:
            return version
    raise problem(404, "unknown-version", "there is no such version")


def file_name(version: Version) -> str:
    return f"{version.solution_slug}-{version.number}.zip"


def shown(session: Session) -> list[dict[str, Any]]:
    """What everybody sees: all of it but the pages of the documentation and the files."""
    return [
        {
            "slug": solution.slug,
            "title": solution.title,
            "summary": solution.summary,
            "free": solution.free,
            "license": solution.license,
            "contents": solution.contents,
            "requirements": solution.requirements,
            "versions": [
                {
                    "number": version.number,
                    "published_at": version.published_at.isoformat(),
                    "changelog": version.changelog,
                    "size": version.size,
                    "sha256": version.sha256,
                    "signature": version.signature,
                    "file_name": file_name(version),
                    "files": version.files,
                    "docs": [
                        {"slug": doc["slug"], "title": doc["title"]}
                        for doc in version.docs
                    ],
                }
                for version in versions_of(session, solution.slug)
            ],
        }
        for solution in session.scalars(
            select(Solution).order_by(Solution.free, Solution.title)
        )
    ]
