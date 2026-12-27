# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of décalage: a real worker, that asks a double of Jour Tempo."""

import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
import redis
from sqlalchemy import select

from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.decalage import Summary, TempoDay

TODAY = datetime.now(UTC).date()


class Double:
    """Answers one text to everybody, and remembers what it was asked."""

    def __init__(self) -> None:
        days = [TODAY - timedelta(days=count) for count in range(400, -1, -1)]
        self.text = "\n".join(
            ["date,couleur,saison", *(f"{day},bleu,x" for day in days)]
        )
        self.status = 200
        self.asked: list[tuple[str, dict[str, str]]] = []
        double = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                double.asked.append((self.path, dict(self.headers)))
                self.send_response(double.status)
                self.end_headers()
                self.wfile.write(double.text.encode())

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_port}/days.csv"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


@pytest.fixture
def double() -> Iterator[Double]:
    double = Double()
    yield double
    double.http.shutdown()
    double.http.server_close()


def start(stack: Any, double: Double, database_url: str) -> Any:
    stack.start_redis()
    stack.wait_for_redis(redis.Redis(port=stack.port))
    return stack.start_worker(
        {
            "REDIS_URL": f"redis://127.0.0.1:{stack.port}/0",
            "DATABASE_URL": database_url,
            "TEMPO_ENABLED": "true",
            "TEMPO_URL": double.url,
        }
    )


def test_the_worker_writes_the_days_and_deletes_the_old_summaries(
    stack: Any, double: Double, database_url: str
) -> None:
    sessions = create_sessions(create_engine({"DATABASE_URL": database_url}))
    tomorrow = TODAY + timedelta(days=1)
    with sessions.begin() as session:
        # A colour that was wrong, a summary of a year ago, and one of today.
        session.add(TempoDay(day=TODAY, colour="red"))
        for secret, expires_on in ((b"old", TODAY), (b"new", tomorrow)):
            session.add(Summary(secret_hash=secret, content={}, expires_on=expires_on))
    worker = start(stack, double, database_url)

    assert stack.eventually(lambda: "401 tempo days" in worker.read()), worker.read()
    with sessions() as session:
        days = {row.day: row.colour for row in session.scalars(select(TempoDay))}
        assert len(days) == 401
        assert days[TODAY] == "blue"
        assert session.scalars(select(Summary.secret_hash)).all() == [b"new"]
    path, headers = double.asked[0]
    assert path == "/days.csv"
    assert set(headers) == {"Host", "Accept-Encoding", "Accept"}


@pytest.mark.parametrize(("status", "text"), [(503, "away"), (200, "<html></html>")])
def test_the_known_days_stay_when_the_file_is_wrong(
    stack: Any, double: Double, database_url: str, status: int, text: str
) -> None:
    sessions = create_sessions(create_engine({"DATABASE_URL": database_url}))
    with sessions.begin() as session:
        session.add(TempoDay(day=TODAY, colour="white"))
    double.status, double.text = status, text
    worker = start(stack, double, database_url)

    assert stack.eventually(lambda: "were not read" in worker.read()), worker.read()
    with sessions() as session:
        assert session.scalars(select(TempoDay.colour)).all() == ["white"]
