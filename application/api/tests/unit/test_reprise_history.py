# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests: where a fault stands, after the reports and what people said."""

from datetime import UTC, datetime, timedelta

import pytest

from vps_api.reprise.history import Kind, Outcome, Said, Seen, Story, Taken, replay

START = datetime(2026, 1, 1, tzinfo=UTC)


def day(number: float) -> datetime:
    return START + timedelta(days=number)


def story(
    *reports: str, said: dict[float, Kind] | None = None, human: bool = False
) -> Story:
    """Each report is what it says of the pages a and b: "a:seen b:passed"."""
    outcomes: dict[str, Outcome] = {
        "seen": "seen",
        "doubt": "doubt",
        "passed": "passed",
        "absent": "absent",
        "gone": "gone",
    }
    seen = []
    for number, text in enumerate(reports, 1):
        for one in text.split():
            page, _, outcome = one.partition(":")
            seen.append(Seen(number, page, outcomes[outcome], outcome == "seen"))
    return replay(
        [Taken(number, day(number)) for number in range(1, len(reports) + 1)],
        seen,
        [Said(day(at), kind) for at, kind in (said or {}).items()],
        ["a"] if human else [],
    )


@pytest.mark.parametrize(
    ("reports", "state", "thread"),
    [
        (["a:seen"], "open", "x"),
        (["", "a:seen", ""], "open", " x."),
        (["a:seen b:seen", "a:passed"], "open", "x~"),
        (["a:seen b:seen", "a:passed", "b:passed", ""], "fixed", "x~o="),
        (["a:seen", "a:passed", "b:seen"], "returned", "xox"),
        (["a:seen b:seen", "a:passed", "a:seen"], "returned", "x~x"),
        (["a:doubt"], "doubt", "?"),
        (["a:doubt", "a:seen"], "open", "?x"),
        (["a:seen", "a:doubt"], "open", "x?"),
    ],
)
def test_where_a_fault_stands(reports: list[str], state: str, thread: str) -> None:
    found = story(*reports)

    assert (found.state, found.thread) == (state, thread)


def test_the_weakest_proof_is_the_one_that_is_told() -> None:
    assert story("a:seen b:seen", "a:passed b:gone").proof == "gone"
    assert story("a:seen", "a:passed").proof == "passed"
    assert story("a:seen", said={2: "verified"}).proof == "human"
    assert story("a:seen").proof is None


def test_what_is_wrong_on_a_page_counts_before_what_is_right() -> None:
    """A fault that was recognised under two looks may have only one of them corrected."""
    assert story("a:seen", "a:passed a:seen").state == "open"


def test_a_correction_that_is_told_waits_for_a_report() -> None:
    assert story("a:seen", said={1.5: "claimed"}).state == "claimed"
    assert story("a:seen", "a:passed", said={1.5: "claimed"}).state == "fixed"

    denied = story("a:seen", "a:seen", said={1.5: "claimed"})
    assert denied.state == "open" and denied.contradicted
    # It is told again: the next report will say.
    assert (
        story("a:seen", "a:seen", said={1.5: "claimed", 3: "claimed"}).state
        == "claimed"
    )


def test_a_person_closes_and_opens_again_what_no_tool_sees() -> None:
    assert story("", human=True).state == "open"
    assert story("", human=True, said={2: "verified"}).state == "fixed"
    back = story("", human=True, said={2: "verified", 3: "still"})
    assert back.state == "returned" and back.open_pages == {"a": 1}


def test_a_fault_that_was_dismissed_stays_so_until_a_person_changes_it() -> None:
    assert story("a:seen", "a:seen", said={1.5: "dismissed"}).state == "dismissed"
    said: dict[float, Kind] = {1.5: "dismissed", 3: "reopened"}
    assert story("a:seen", "a:seen", said=said).state == "open"


def test_a_person_decides_what_the_tool_could_not() -> None:
    assert story("a:doubt", said={2: "confirmed"}).state == "open"
    assert story("a:doubt", said={2: "dismissed"}).state == "dismissed"
