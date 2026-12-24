# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Asks the projects which versions they released.

Only the four hosts below are ever called, over HTTPS, without a key, and a redirection is not
followed. The network policy of the chart lists the same hosts.
"""

import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from email.message import Message
from typing import IO, Any
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from vps_escales.rules import Application, Feed
from vps_escales.versions import Version

HOSTS = frozenset(
    {
        "api.github.com",
        "gitlab.com",
        "www.postgresql.org",
        "downloads.mongodb.org",
    }
)
# The largest answer is about 1 MB.
LIMIT = 5_000_000
TIMEOUT = 20


class FeedError(Exception):
    """The source did not answer as it should."""


@dataclass(frozen=True)
class Answer:
    # None when nothing changed since the ETag.
    content: Any
    etag: str | None


def address(feed: Feed) -> str:
    match feed.kind:
        case "github-releases":
            return f"https://api.github.com/repos/{feed.project}/releases?per_page=30"
        case "gitlab-tags":
            project = quote(feed.project or "", safe="")
            tags = f"https://gitlab.com/api/v4/projects/{project}/repository/tags"
            return f"{tags}?per_page=50&order_by=updated"
        case "postgresql":
            return "https://www.postgresql.org/versions.json"
        case "mongodb":
            return "https://downloads.mongodb.org/current.json"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(
        self,
        req: Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: Message,
        newurl: str,
    ) -> None:
        """The address was the right one: elsewhere is not on the list."""


def fetch(url: str, etag: str | None) -> Answer:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc not in HOSTS:
        raise FeedError(f"{parts.netloc} is not on the list")
    # The two lines above only let the https addresses of the list go.
    request = Request(url, headers={"Accept": "application/json"})  # noqa: S310
    if etag:
        request.add_header("If-None-Match", etag)
    try:
        with build_opener(_NoRedirect).open(request, timeout=TIMEOUT) as response:
            body: bytes = response.read(LIMIT + 1)
            if len(body) > LIMIT:
                raise FeedError(f"{parts.netloc} answers more than {LIMIT} bytes")
            return Answer(json.loads(body), response.headers.get("ETag"))
    except HTTPError as error:
        if error.code == 304:
            return Answer(None, etag)
        raise FeedError(f"{parts.netloc} answers {error.code}") from error
    except (OSError, ValueError) as error:
        raise FeedError(f"{parts.netloc} does not answer: {error}") from error


def _names(feed: Feed, content: Any) -> Iterable[str]:
    """What looks like versions in the answer. The release candidates are left out."""
    match feed.kind:
        case "github-releases":
            for release in content:
                name = release["tag_name"]
                if not release["prerelease"] and name.startswith(feed.prefix):
                    yield name.removeprefix(feed.prefix)
        case "gitlab-tags":
            for tag in content:
                if found := re.fullmatch(r"v([\d.]+)-ee", tag["name"]):
                    yield found[1]
        case "postgresql":
            for line in content:
                yield f"{line['major']}.{line['latestMinor']}"
        case "mongodb":
            for release in content["versions"]:
                if release["production_release"]:
                    yield release["version"]


def read(application: Application, content: Any) -> list[Version]:
    """The versions of an answer, from the first line that has rules."""
    if application.feed is None or application.documented_from is None:
        raise FeedError("nothing says where its versions are")
    found = []
    try:
        for name in _names(application.feed, content):
            try:
                version = Version.parse(name)
            except ValueError:
                continue
            if version >= application.documented_from:
                found.append(version)
    except (KeyError, TypeError, AttributeError) as error:
        raise FeedError(f"the answer has another shape: {error!r}") from error
    if not found:
        # Rather than to forget what is known.
        raise FeedError("the answer has no version")
    return found


def look(
    application: Application,
    etag: str | None,
    ask: Callable[[str, str | None], Answer] = fetch,
) -> tuple[list[Version] | None, str | None]:
    """The versions that a project released, None when nothing changed, and the new ETag."""
    if application.feed is None:
        raise FeedError("nothing says where its versions are")
    answer = ask(address(application.feed), etag)
    if answer.content is None:
        return None, answer.etag
    return read(application, answer.content), answer.etag
