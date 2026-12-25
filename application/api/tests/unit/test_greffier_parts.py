# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
# The tests read what the api itself wrote.
# ruff: noqa: S314
"""Unit tests of the register: what needs no database."""

import asyncio
from datetime import UTC, datetime
from typing import Any
from xml.etree import ElementTree

import pytest
from fastapi import HTTPException, Request

from vps_api.greffier.badge import badge
from vps_api.greffier.feed import atom
from vps_api.greffier.limits import ADDRESSES, RateLimit
from vps_api.greffier.log import tile_span
from vps_api.greffier.schemas import Event, TagState

AT = datetime(2026, 1, 2, 3, tzinfo=UTC)
ATOM = "{http://www.w3.org/2005/Atom}"


def call(limit: RateLimit, address: str) -> None:
    scope = {"type": "http", "client": (address, 1), "headers": []}
    asyncio.run(limit(Request(scope)))


def test_an_address_that_calls_too_often_waits_for_the_next_minute() -> None:
    now = 90.0
    limit = RateLimit(2, clock=lambda: now)
    call(limit, "a")
    call(limit, "a")

    with pytest.raises(HTTPException) as refused:
        call(limit, "a")
    assert refused.value.status_code == 429
    assert refused.value.headers == {"Retry-After": "30"}
    call(limit, "b")
    now = 120.0
    call(limit, "a")


def test_many_addresses_do_not_fill_the_memory() -> None:
    limit = RateLimit(2, clock=lambda: 0.0)
    limit.counts = {str(number): 1 for number in range(ADDRESSES)}

    call(limit, "new")

    assert limit.counts == {"new": 1}


@pytest.mark.parametrize(
    ("path", "span"),
    [
        *(("000", (0, 256)), ("067", (17152, 256)), ("000.p/12", (0, 12))),
        *(("x001/x234/067", (1234067 * 256, 256)), ("x001/000", (256000, 256))),
        *(("67", None), ("x067", None), ("1000", None), ("x000/067", None)),
        *(("000.p/0", None), ("000.p/256", None), ("000.p/012", None)),
        *(("../000", None), ("", None), ("x001/x001/x001/x001/001", None)),
    ],
)
def test_a_tile_has_one_path(path: str, span: tuple[int, int] | None) -> None:
    assert tile_span(path) == span


def event(**values: Any) -> Event:
    defaults: dict[str, Any] = {
        **{"position": 7, "event": "moved", "action": "o/a", "tag": "v1", "at": AT},
        **{"kind": "floating", "before": "a" * 40, "after": "b" * 40},
        "previous_read_at": AT.replace(hour=2),
    }
    return Event(**{**defaults, **values})


def test_the_feed_says_what_moved_and_between_which_readings() -> None:
    events = [event(), event(event="deleted", after=None), event(event="returned")]

    feed = ElementTree.fromstring(
        atom(events, "Tags", "http://api.test/api/greffier/feed.atom?kind=exact", "/")
    )

    entries = feed.findall(f"{ATOM}entry")
    titles = [entry.findtext(f"{ATOM}title") for entry in entries]
    assert titles == ["o/a: v1 moved", "o/a: v1 was deleted", "o/a: v1 came back"]
    assert entries[0].findtext(f"{ATOM}id") == (
        "http://api.test/api/greffier/log/entries/7"
    )
    assert entries[0].findtext(f"{ATOM}summary") == (
        f"v1 moved from {'a' * 40} to {'b' * 40}. "
        "It happened between 2026-01-02T02:00:00Z and 2026-01-02T03:00:00Z."
    )
    assert feed.findtext(f"{ATOM}updated") == "2026-01-02T03:00:00Z"


def tag(**values: Any) -> TagState:
    defaults: dict[str, Any] = {
        **{"name": "v1.0.0", "kind": "exact", "commit": "a" * 40, "movements": 0},
        **{"first_seen_at": AT, "changed_at": AT, "position": 1},
    }
    return TagState(**{**defaults, **values})


@pytest.mark.parametrize(
    ("values", "label"),
    [
        ({}, "v1.0.0: not moved since 2026-01-02"),
        ({"movements": 1}, "v1.0.0: moved 2026-01-02"),
        ({"movements": 1, "commit": None}, "v1.0.0: deleted 2026-01-02"),
    ],
)
def test_the_badge_says_how_the_tag_did(values: dict[str, Any], label: str) -> None:
    assert ElementTree.fromstring(badge(tag(**values))).get("aria-label") == label


def test_a_tag_cannot_write_in_the_feed_nor_in_the_badge() -> None:
    name = '"><script>alert(1)</script>&'

    svg = badge(tag(name=name))
    feed = atom([event(tag=name)], "Tags", "http://api.test/feed", "/")

    for content in (svg, feed):
        assert b"<script" not in content
        ElementTree.fromstring(content)
