# SPDX-License-Identifier: MIT
"""Reads the tags of a repository of github.com, as `git ls-remote --tags` does.

It speaks the version 2 of the git protocol (https://git-scm.com/docs/protocol-v2), which
lists the tags alone: one request of a few kilobytes for each repository, without any key.
"""

import re
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from http.client import HTTPConnection, HTTPException, HTTPSConnection

HOST = "github.com"
# Between two requests, and before giving up on one.
PAUSE = 0.5
TIMEOUT = 20
MAX_BYTES = 4_000_000
MAX_TAGS = 10_000
MAX_NAME = 250
# After as many failures of the network in a row, the round does not insist.
MAX_FAILURES = 3

COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


class ReadError(Exception):
    """Why the tags of a repository could not be read, in a few words."""


class TooManyRequests(ReadError):
    """GitHub asks to slow down."""


@dataclass(frozen=True)
class Reading:
    """The commit of each tag of an action at a time, or why it is not known."""

    action: str
    at: datetime
    tags: dict[str, str]
    failure: str = ""


def packet(line: str) -> bytes:
    """A line of the protocol: its length comes first, in four hexadecimal digits."""
    return f"{len(line) + 4:04x}{line}".encode()


REQUEST = b"".join(
    [
        packet("command=ls-refs\n"),
        packet("agent=greffier\n"),
        packet("object-format=sha1"),
        b"0001",
        # The commit of an annotated tag, beside the tag itself.
        packet("peel\n"),
        packet("ref-prefix refs/tags/\n"),
        b"0000",
    ]
)


def packets(body: bytes) -> Iterator[bytes]:
    """The lines of an answer, which must be whole: a tag missing from it looks deleted."""
    position = 0
    while True:
        try:
            length = int(body[position : position + 4], 16)
        except ValueError as error:
            raise ReadError("the answer is cut or is not git") from error
        if length == 0:
            return
        line = body[position + 4 : position + length]
        if length < 4 or len(line) != length - 4:
            raise ReadError("the answer is cut or is not git")
        yield line
        position += length


def parse(body: bytes) -> dict[str, str]:
    """The commit of each tag. An annotated tag gives the commit it points to."""
    tags: dict[str, str] = {}
    for line in packets(body):
        try:
            reference, name, *attributes = line.decode().rstrip("\n").split(" ")
        except (UnicodeDecodeError, ValueError):
            # Not a name that a workflow can use.
            continue
        name = name.removeprefix("refs/tags/")
        for attribute in attributes:
            if attribute.startswith("peeled:"):
                reference = attribute.removeprefix("peeled:")
        if not COMMIT.fullmatch(reference):
            raise ReadError("the answer is cut or is not git")
        if len(name) <= MAX_NAME and name.isprintable():
            tags[name] = reference
    if len(tags) > MAX_TAGS:
        raise ReadError("too many tags")
    return tags


def read_tags(connection: HTTPConnection, action: str) -> dict[str, str]:
    """Asks for the tags of an action. A redirection is not followed: the list is wrong."""
    connection.request(
        "POST",
        f"/{action}.git/git-upload-pack",
        REQUEST,
        {
            "Content-Type": "application/x-git-upload-pack-request",
            "Git-Protocol": "version=2",
            "User-Agent": "greffier",
        },
    )
    answer = connection.getresponse()
    body = answer.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        connection.close()
        raise ReadError("the answer is too long")
    if answer.status == 429:
        raise TooManyRequests("http 429")
    if answer.status != 200:
        raise ReadError(f"http {answer.status}")
    return parse(body)


def connect() -> HTTPConnection:
    return HTTPSConnection(HOST, timeout=TIMEOUT)


def read_all(
    actions: Iterable[str],
    connect: Callable[[], HTTPConnection] = connect,
    pause: float = PAUSE,
) -> list[Reading]:
    """Reads each action in its turn, on one connection. It stops asking after a 429."""
    readings = []
    connection = connect()
    stopped = ""
    failures = 0
    for action in actions:
        tags: dict[str, str] = {}
        failure = stopped
        for _ in range(0 if stopped else 2):
            try:
                tags, failure = read_tags(connection, action), ""
                failures = 0
                break
            except TooManyRequests as error:
                failure = stopped = str(error)
                break
            except ReadError as error:
                failure = str(error)
                break
            except (OSError, HTTPException) as error:
                # The server may close a connection that waited: a second one is opened.
                connection.close()
                failure = type(error).__name__
        else:
            if not stopped:
                failures += 1
                if failures == MAX_FAILURES:
                    stopped = failure
        at = datetime.now(UTC).replace(microsecond=0)
        readings.append(Reading(action, at, tags, failure))
        if not stopped:
            time.sleep(pause)
    connection.close()
    return readings
