# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""Unit tests of the questions to the public service, with a double in its place."""

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import httpx
import pytest

from vps_api.carafe import hubeau
from vps_api.carafe.hubeau import HubEau, SourceError
from vps_api.carafe.sheet import Results

NETWORK = "035000001"


def client(answer: Callable[[httpx.Request], httpx.Response]) -> HubEau:
    return HubEau(httpx.MockTransport(answer))


def test_only_the_official_host_is_asked(source: Any) -> None:
    source.add("2026-06-01", "NO3", "3")

    source.open().sheet(NETWORK)

    assert {request.url.host for request in source.asked} == {"hubeau.eaufrance.fr"}
    assert {request.url.scheme for request in source.asked} == {"https"}


def test_a_period_with_too_many_results_is_split(
    source: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The pages of the service are not stable: none is ever asked."""
    monkeypatch.setattr(hubeau, "ANSWER", 10)
    monkeypatch.setattr(hubeau, "WANTED", 40)
    source.most = 10
    # Three quiet months, then a month with a sample every day.
    days = [date(2026, 1, 1) + timedelta(days=30 * month) for month in range(3)]
    days += [date(2026, 5, 1) + timedelta(days=day) for day in range(30)]
    for day in days:
        source.add(f"{day}", "NO3", "3")

    sheet = source.open().sheet(NETWORK)

    assert sheet.samples == len(days)
    assert not [request for request in source.asked if "page" in request.url.params]


def test_older_results_are_asked_for_what_exceeded(source: Any) -> None:
    source.add("2023-01-01", "NO3", "20")
    source.add("2024-01-01", "NO3", "60")
    source.add("2024-01-01", "CL", "12")
    source.add("2026-06-01", "NO3", "70")

    sheet = source.open().sheet(NETWORK)

    (episode,) = sheet.substances[0].episodes
    assert (episode.before, episode.first) == (date(2023, 1, 1), date(2024, 1, 1))
    assert sheet.samples == 1
    assert "CL" not in {found.code for found in sheet.substances}


def test_a_network_without_results_has_no_sheet(source: Any) -> None:
    assert source.open().sheet(NETWORK) is None


def test_the_networks_are_the_ones_of_the_last_year(source: Any) -> None:
    source.link("35238", NETWORK, "2025", "Centre")
    source.link("35238", "035000002", "2026", "Nord")

    assert [link.code for link in source.open().links("35238", 2027)] == ["035000002"]


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(500),
        httpx.Response(302, headers={"Location": "http://169.254.169.254/"}),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, text="[" * 100_000),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={"count": "many", "data": []}),
        httpx.Response(200, json={"count": 1, "data": {"a": 1}}),
        httpx.Response(200, json={"count": 1, "data": [None]}),
        httpx.Response(200, json={"count": 1, "data": [{"date_prelevement": "?"}]}),
        httpx.Response(200, json={"count": 1, "data": [{"date_prelevement": 3}]}),
    ],
)
def test_a_strange_answer_is_a_known_error(answer: httpx.Response) -> None:
    asked: list[str] = []

    def once(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.host)
        return httpx.Response(
            answer.status_code, headers=answer.headers, content=answer.content
        )

    with pytest.raises(SourceError):
        client(once).sheet(NETWORK)
    assert set(asked) == {"hubeau.eaufrance.fr"}


def test_an_answer_that_is_too_large_is_dropped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(hubeau, "BYTES", 1000)

    with pytest.raises(SourceError, match="too large"):
        client(lambda _: httpx.Response(200, text=" " * 2000)).sheet(NETWORK)


def test_a_service_that_is_away_is_a_known_error() -> None:
    def away(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("away", request=request)

    with pytest.raises(SourceError, match="ConnectTimeout"):
        client(away).links("35238", 2026)


def test_the_questions_of_a_sheet_are_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    """A count that never agrees with the results would ask for ever."""
    monkeypatch.setattr(hubeau, "CALLS", 5)
    empty = httpx.Response(200, json={"count": 9, "data": []})
    source = client(lambda _: httpx.Response(200, content=empty.content))

    with pytest.raises(SourceError):
        source.read(Results(NETWORK), date(2020, 1, 1), date(2026, 1, 1), 100)
