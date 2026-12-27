# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: a double of the BOAMP over HTTP, and a real PostgreSQL."""

import gzip
import json
import re
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.veillee import VeilleeNotice, VeilleeReading, VeilleeSpace
from vps_run.veillee.boamp import Boamp, BoampUnavailable
from vps_run.veillee.reading import update_notices

NOW = datetime(2027, 1, 4, 9, tzinfo=UTC)


def call(number: int, **values: Any) -> dict[str, Any]:
    return {
        "idweb": f"27-{number}",
        "objet": f"Travaux {number}",
        "nature": "APPEL_OFFRE",
        "etat": "INITIAL",
        "code_departement": ["49"],
        "dateparution": "2027-01-02",
        "datelimitereponse": "2027-01-29T12:00:00+01:00",
        "nomacheteur": "Commune de Val-Lorème",
        "annonce_lie": None,
        "donnees": "{}",
        **values,
    }


class Double:
    """What the BOAMP answers, and what it was asked."""

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []
        self.questions: list[dict[str, str]] = []
        self.headers: list[dict[str, str]] = []
        # Given before anything else, one for each request.
        self.answers: list[tuple[int, bytes]] = []
        self.url = ""

    def answer(self, path: str) -> tuple[int, bytes]:
        if self.answers:
            return self.answers.pop(0)
        query = {k: v[0] for k, v in parse_qs(urlsplit(path).query).items()}
        self.questions.append(query)
        wanted = [
            record
            for record in self.records
            if f'"{record["nature"]}"' in query["where"]
        ]
        start = int(query["offset"])
        page = wanted[start : start + int(query["limit"])]
        return 200, json.dumps({"total_count": len(wanted), "results": page}).encode()


@pytest.fixture
def double(free_port: Callable[[], int]) -> Iterator[Double]:
    double = Double()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            double.headers.append(dict(self.headers))
            status, body = double.answer(self.path)
            body = gzip.compress(body)
            self.send_response(status)
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *arguments: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", free_port()), Handler)
    double.url = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield double
    server.shutdown()
    server.server_close()


@pytest.fixture
def sessions(database_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine({"DATABASE_URL": database_url})
    yield create_sessions(engine)
    engine.dispose()


Read = Callable[..., int | None]


@pytest.fixture
def reading(double: Double, sessions: sessionmaker[Session]) -> Read:
    connect = partial(Boamp, double.url, sleep=lambda seconds: None)

    def read(now: datetime = NOW) -> int | None:
        return update_notices(sessions, connect, now)

    return read


def test_every_page_is_read(
    double: Double, reading: Read, sessions: sessionmaker[Session]
) -> None:
    double.records = [call(number) for number in range(1, 121)]

    assert reading() == 120

    with sessions() as session:
        assert len(session.scalars(select(VeilleeNotice)).all()) == 120
        row = session.get_one(VeilleeReading, 1)
        assert (row.done_at, row.read_until, row.problem) == (NOW, NOW.date(), "")
    assert [q["offset"] for q in double.questions[:3]] == ["0", "50", "100"]


def test_the_boamp_does_not_learn_who_asks(double: Double, reading: Read) -> None:
    reading()

    assert set(double.headers[0]) == {"Host", "Accept", "Accept-Encoding"}


def test_a_reading_is_only_done_when_it_is_due(double: Double, reading: Read) -> None:
    assert reading() == 0
    assert reading(NOW + timedelta(hours=1)) is None
    assert reading(NOW + timedelta(hours=6)) == 0
    # The second one only asks for what is recent.
    first, second = double.questions[0]["where"], double.questions[-2]["where"]
    assert not re.search(r"dateparution >= ", first)
    assert "dateparution >= date'2027-01-01'" in second


def test_the_date_of_the_first_reading_and_the_corrections_stay(
    double: Double, reading: Read, sessions: sessionmaker[Session]
) -> None:
    text = "lire 05/02/2027 à 12h00"
    donnees = json.dumps({"FNSimple": {"rectificatif": {"infosRectif": text}}})
    double.records = [
        call(1),
        call(9, nature="RECTIFICATIF", annonce_lie=["27-1"], donnees=donnees),
    ]
    reading()
    with sessions() as session:
        first = session.get_one(VeilleeNotice, "27-1").read_at

    double.records[0]["objet"] = "Travaux de peinture"
    reading(NOW + timedelta(hours=7))

    with sessions() as session:
        notice = session.get_one(VeilleeNotice, "27-1")
        assert notice.title == "Travaux de peinture"
        assert notice.read_at == first
        assert [c["latest"] for c in notice.corrections] == ["2027-02-05"]


def test_a_notice_is_closed_by_what_cancels_or_replaces_it(
    double: Double, reading: Read, sessions: sessionmaker[Session]
) -> None:
    double.records = [
        call(1),
        call(2),
        call(3),
        call(4, etat="RECTIFICATIF", annonce_lie=["27-2"]),
        call(5, etat="ANNULATION", annonce_lie=["27-3"]),
        call(9, nature="ANNULATION", annonce_lie=["27-1"]),
    ]

    reading()

    with sessions() as session:
        closed = {n.id: n.closed_by for n in session.scalars(select(VeilleeNotice))}
    assert closed == {"27-1": "27-9", "27-2": "27-4", "27-3": "27-5", "27-4": None}


def test_an_answer_that_fails_is_asked_again(double: Double, reading: Read) -> None:
    double.records = [call(1)]
    double.answers = [(503, b"{}"), (200, b"not json")]

    assert reading() == 1


@pytest.mark.parametrize(
    "answer",
    [(500, b"{}"), (200, b"[]"), (200, b'{"results": [3]}'), (400, b"{}"), (302, b"")],
)
def test_a_boamp_that_is_away_is_said_and_forgets_nothing(
    double: Double,
    reading: Read,
    sessions: sessionmaker[Session],
    answer: tuple[int, bytes],
) -> None:
    double.records = [call(1)]
    reading()
    double.answers = [answer] * 3

    later = NOW + timedelta(hours=7)
    assert reading(later) == 0

    with sessions() as session:
        row = session.get_one(VeilleeReading, 1)
        assert row.problem
        assert row.done_at == NOW
        assert session.get(VeilleeNotice, "27-1")
    double.answers.clear()
    assert reading(later + timedelta(hours=1)) == 1


def test_a_small_answer_cannot_become_a_huge_one(double: Double) -> None:
    double.answers = [(200, b"0" * (33 * 1024 * 1024))]

    with (
        Boamp(double.url, sleep=lambda seconds: None) as boamp,
        pytest.raises(BoampUnavailable, match="too large"),
    ):
        list(boamp.records("", ""))


def test_what_is_old_is_forgotten(
    double: Double, reading: Read, sessions: sessionmaker[Session]
) -> None:
    double.records = [call(1)]
    reading()
    with sessions.begin() as session:
        session.add(VeilleeSpace(key_hash=b"0" * 32, profile={}, seen_at=NOW))
        session.add(VeilleeSpace(key_hash=b"1" * 32, profile={}, seen_at=NOW))
        session.execute(
            update(VeilleeSpace)
            .where(VeilleeSpace.key_hash == b"0" * 32)
            .values(seen_at=NOW - timedelta(days=181))
        )
    double.records.clear()

    reading(datetime.combine(date(2027, 3, 15), datetime.min.time(), UTC))

    with sessions() as session:
        assert session.scalars(select(VeilleeNotice)).all() == []
        assert len(session.scalars(select(VeilleeSpace)).all()) == 1
