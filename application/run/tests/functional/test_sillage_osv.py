# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of the client of OSV, with a server of this machine that plays its part."""

import json
from collections.abc import Iterator
from typing import Any

import pytest

from vps_run.sillage.osv import ATTEMPTS, Osv, OsvUnavailable

Answer = tuple[int, dict[str, str], bytes]


@pytest.fixture
def waits() -> list[float]:
    return []


@pytest.fixture
def osv(osv_server: Any, waits: list[float]) -> Iterator[Osv]:
    with Osv(osv_server.url, pause=0, sleep=waits.append) as client:
        yield client


def results(*lists: list[str]) -> Answer:
    items = [
        {"vulns": [{"id": name, "modified": "m"} for name in one]} for one in lists
    ]
    return 200, {}, json.dumps({"results": items}).encode()


def purls_of(body: Any) -> list[str]:
    return [query["package"]["purl"] for query in body["queries"]]


def test_only_the_package_urls_are_sent(osv_server: Any, osv: Osv) -> None:
    osv_server.answer = lambda path, body: results(["GHSA-1", "PYSEC-2"], [])

    found = osv.query(["pkg:npm/a@1", "pkg:npm/b@1"])

    assert found == {"pkg:npm/a@1": {"GHSA-1": "m", "PYSEC-2": "m"}, "pkg:npm/b@1": {}}
    queries = [{"package": {"purl": f"pkg:npm/{name}@1"}} for name in "ab"]
    assert osv_server.asked == [("/v1/querybatch", {"queries": queries})]


def test_a_batch_holds_a_thousand_packages(osv_server: Any, osv: Osv) -> None:
    osv_server.answer = lambda path, body: results(*([] for _ in body["queries"]))

    found = osv.query([f"pkg:npm/a@{index}" for index in range(2100)])

    assert len(found) == 2100
    assert sorted(len(purls_of(body)) for _, body in osv_server.asked) == [
        100,
        1000,
        1000,
    ]


def test_the_next_pages_are_asked(osv_server: Any, osv: Osv) -> None:
    def answer(path: str, body: Any) -> Answer:
        if "page_token" in body["queries"][0]:
            query = {"package": {"purl": "pkg:npm/b@1"}, "page_token": "t"}
            assert body == {"queries": [query]}
            return results(["GHSA-3"])
        vulns = [{"id": "GHSA-1", "modified": "m"}]
        items = [{"vulns": vulns}, {"vulns": vulns, "next_page_token": "t"}]
        return 200, {}, json.dumps({"results": items}).encode()

    osv_server.answer = answer

    found = osv.query(["pkg:npm/a@1", "pkg:npm/b@1"])

    assert found["pkg:npm/b@1"] == {"GHSA-1": "m", "GHSA-3": "m"}
    assert found["pkg:npm/a@1"] == {"GHSA-1": "m"}


def test_a_refused_package_does_not_hide_the_others(osv_server: Any, osv: Osv) -> None:
    def answer(path: str, body: Any) -> Answer:
        purls = purls_of(body)
        if "bad" in purls:
            return 400, {}, b'{"code": 3}'
        return results(*([f"GHSA-{purl}"] for purl in purls))

    osv_server.answer = answer

    found = osv.query(["a", "b", "bad", "c", "d"])

    assert found.pop("bad") is None
    assert found == {name: {f"GHSA-{name}": "m"} for name in "abcd"}


@pytest.mark.parametrize(
    "answer",
    [
        (503, {}, b""),
        (429, {"Retry-After": "7"}, b""),
        (302, {"Location": "http://127.0.0.1:1/"}, b""),
        (200, {}, b"<html>"),
        (200, {}, b'{"results": []}'),
        (200, {}, b"[]"),
    ],
    ids=["error", "too many requests", "redirection", "page", "incomplete", "list"],
)
def test_an_outage_is_not_an_absence_of_vulnerability(
    osv_server: Any, osv: Osv, answer: Answer
) -> None:
    osv_server.answer = lambda path, body: answer

    with pytest.raises(OsvUnavailable):
        osv.query(["pkg:npm/a@1"])

    assert len(osv_server.asked) <= ATTEMPTS


def test_a_short_outage_is_not_seen(
    osv_server: Any, osv: Osv, waits: list[float]
) -> None:
    def answer(path: str, body: Any) -> Answer:
        if len(osv_server.asked) == 1:
            return 429, {"Retry-After": "7"}, b""
        return results(["GHSA-1"])

    osv_server.answer = answer

    assert osv.query(["pkg:npm/a@1"]) == {"pkg:npm/a@1": {"GHSA-1": "m"}}
    assert waits == [0, 7]


def test_a_server_that_is_not_there(waits: list[float]) -> None:
    with (
        Osv("http://127.0.0.1:1", pause=0, sleep=waits.append) as osv,
        pytest.raises(OsvUnavailable, match="ConnectionRefusedError"),
    ):
        osv.query(["pkg:npm/a@1"])

    assert waits == [0, 2, 8]


def test_an_advisory_is_asked_by_its_identifier(osv_server: Any, osv: Osv) -> None:
    osv_server.answer = lambda path, body: (
        (200, {}, b'{"id": "GHSA-1"}') if path.endswith("-1") else (404, {}, b"{}")
    )

    assert osv.advisory("GHSA-1") == {"id": "GHSA-1"}
    assert osv.advisory("GHSA-2") is None
    assert osv.advisory("../v1/query?x=1") is None
    assert [path for path, _ in osv_server.asked] == [
        "/v1/vulns/GHSA-1",
        "/v1/vulns/GHSA-2",
    ]


def test_an_address_needs_a_host() -> None:
    with pytest.raises(ValueError, match="https://"):
        Osv("file:///etc/passwd")
