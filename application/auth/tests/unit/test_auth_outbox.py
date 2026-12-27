# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The emails that wait to be sent."""

import threading
from collections.abc import Iterator

import pytest

from vps_auth import outbox
from vps_auth.outbox import Outbox


class Server:
    """One of emails that does not answer before it is told to."""

    def __init__(self) -> None:
        self.free, self.lost = threading.Event(), list[str]()
        self.sent: list[str] = []
        self.outbox = Outbox(self.lost.append)

    def put(self, name: str, asked: bool = False) -> None:
        self.outbox.put(lambda: self.send(name), asked)

    def send(self, name: str) -> None:
        self.free.wait(20)
        if name == "bad":
            raise ValueError
        self.sent.append(name)

    def fill(self) -> None:
        """The thread has one."""
        self.put("first")
        for _ in range(200):
            if not len(self.outbox):
                return
            threading.Event().wait(0.02)
        raise AssertionError


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[Server]:
    monkeypatch.setattr(outbox, "THREADS", 1)
    monkeypatch.setattr(outbox, "MOST", 6)
    monkeypatch.setattr(outbox, "MOST_ASKED", 3)
    made = Server()
    made.outbox.start()
    yield made
    made.free.set()
    made.outbox.stop()


def test_what_a_stranger_asks_for_leaves_room(server: Server) -> None:
    """The ones that tell what happened to an account are kept, and leave first."""
    server.fill()
    for number in range(5):
        server.put(f"asked {number}", asked=True)
    assert server.lost == ["Full"] * 2
    for number in range(4):
        server.put(f"told {number}")
    assert server.lost == ["Full"] * 3
    server.free.set()
    server.outbox.stop()
    told, asked = [f"told {n}" for n in range(3)], [f"asked {n}" for n in range(3)]
    assert server.sent == ["first", *told, *asked]


def test_one_that_fails_stops_no_other(server: Server) -> None:
    server.free.set()
    server.put("bad")
    server.put("good")
    server.outbox.stop()
    assert server.sent == ["good"]
    assert server.lost == ["ValueError"]


def test_a_server_that_does_not_answer_does_not_keep_the_service(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(outbox, "STOPS_IN", 0.2)
    server.fill()
    server.put("late")
    server.outbox.stop()
    assert server.lost == ["Stopped"]
