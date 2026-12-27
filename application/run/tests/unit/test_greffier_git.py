# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the reader of tags, with a server that speaks the git protocol."""

from collections.abc import Iterator
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from vps_run.greffier import git
from vps_run.greffier.git import ReadError, packet, parse, read_all

A, B, C = "a" * 40, "b" * 40, "c" * 40


class Server(ThreadingHTTPServer):
    """Answers each repository with a status and a body, and keeps what it was asked."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.answers: dict[str, tuple[int, bytes]] = {}
        self.asked: list[str] = []


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: Server

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        assert body == git.REQUEST
        assert self.headers["Git-Protocol"] == "version=2"
        action = self.path.removeprefix("/").removesuffix(".git/git-upload-pack")
        self.server.asked.append(action)
        status, answer = self.server.answers.get(action, (404, b""))
        if status == 0:
            self.close_connection = True
            return
        self.send_response(status)
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def log_message(self, *arguments: object) -> None:
        pass


@pytest.fixture
def server() -> Iterator[Server]:
    with Server() as server:
        Thread(target=server.serve_forever, daemon=True).start()
        yield server
        server.shutdown()


def answer(**tags: str) -> bytes:
    lines = [f"{commit} refs/tags/{tag}\n" for tag, commit in tags.items()]
    return b"".join(packet(line) for line in lines) + b"0000"


def read(server: Server, *actions: str) -> list[git.Reading]:
    port = server.server_address[1]
    return read_all(
        actions, lambda: HTTPConnection("127.0.0.1", port, timeout=5), pause=0
    )


def test_an_annotated_tag_gives_the_commit_it_points_to() -> None:
    body = packet(f"{A} refs/tags/v1\n") + packet(f"{B} refs/tags/v2 peeled:{C}\n")

    assert parse(body + b"0000") == {"v1": A, "v2": C}


@pytest.mark.parametrize(
    "body",
    [
        *(b"", b"<html>", packet(f"{A} refs/tags/v1\n"), b"0003", b"0001"),
        *(packet(f"{A} refs/tags/v1\n")[:-5], packet("no refs/tags/v1\n") + b"0000"),
    ],
)
def test_an_answer_that_is_not_whole_is_refused(body: bytes) -> None:
    """Else, the tags that it does not hold would be written as deleted."""
    with pytest.raises(ReadError):
        parse(body)


def test_the_names_that_no_workflow_can_use_are_left_out() -> None:
    names = [b"ok", b"\xff", b"bidi\xe2\x80\xae", b"x" * 251]
    lines = [A.encode() + b" refs/tags/" + name + b"\n" for name in names]
    body = b"".join(b"%04x" % (len(line) + 4) + line for line in lines)

    assert parse(body + b"0000") == {"ok": A}


def test_too_many_tags_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(git, "MAX_TAGS", 1)
    with pytest.raises(ReadError, match="too many tags"):
        parse(answer(v1=A, v2=A))


def test_each_action_is_read_or_has_a_reason(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(git, "MAX_BYTES", 500)
    server.answers = {
        "o/good": (200, answer(v1=A)),
        "o/empty": (200, b"0000"),
        "o/renamed": (301, b""),
        "o/long": (200, b"x" * 1000),
        "o/last": (200, answer(v1=B)),
    }

    readings = read(server, "o/good", "o/empty", "o/renamed", "o/gone", "o/long", "o/last")  # fmt: skip

    assert [(r.action, r.tags, r.failure) for r in readings] == [
        ("o/good", {"v1": A}, ""),
        ("o/empty", {}, ""),
        ("o/renamed", {}, "http 301"),
        ("o/gone", {}, "http 404"),
        ("o/long", {}, "the answer is too long"),
        ("o/last", {"v1": B}, ""),
    ]


def test_nothing_is_asked_after_github_said_to_slow_down(server: Server) -> None:
    server.answers = {"o/a": (429, b""), "o/b": (200, answer(v1=A))}

    readings = read(server, "o/a", "o/b")

    assert [reading.failure for reading in readings] == ["http 429", "http 429"]
    assert server.asked == ["o/a"]


def test_the_round_ends_when_the_network_is_down(server: Server) -> None:
    server.answers = {name: (0, b"") for name in ("o/a", "o/b", "o/c", "o/d")}

    readings = read(server, "o/a", "o/b", "o/c", "o/d")

    assert [r.failure for r in readings] == ["RemoteDisconnected"] * 4
    assert server.asked == ["o/a", "o/a", "o/b", "o/b", "o/c", "o/c"]


def test_only_github_is_called() -> None:
    connection = git.connect()

    assert (connection.host, connection.port) == ("github.com", 443)
