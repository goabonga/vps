# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of décalage in the worker: what is accepted of the file of the Tempo days."""

from datetime import date, timedelta

import pytest

from vps_run.app import create_app
from vps_run.decalage.schedule import REFRESH, Schedule
from vps_run.decalage.tempo import KEPT, TempoUnavailable, download, parse

TODAY = date(2026, 1, 20)


def file(*days: tuple[str, str], header: str = "date,couleur,saison") -> str:
    lines = [f"{day},{colour},2025-2026" for day, colour in days]
    return "\n".join([header, *lines])


def test_the_days_and_their_colours_are_read() -> None:
    days = parse(
        file(("2026-01-19", "rouge"), ("2026-01-20", "blanc"), ("2026-01-21", "bleu")),
        TODAY,
    )

    assert days == {
        date(2026, 1, 19): "red",
        date(2026, 1, 20): "white",
        date(2026, 1, 21): "blue",
    }


def test_the_oldest_days_are_left_out() -> None:
    first = TODAY - KEPT - timedelta(days=5)
    dates = [first + timedelta(days=count) for count in range(KEPT.days + 6)]

    days = parse(file(*((day.isoformat(), "bleu") for day in dates)), TODAY)

    assert min(days) == TODAY - KEPT + timedelta(days=1)
    assert max(days) == TODAY


@pytest.mark.parametrize(
    "text",
    [
        "",
        "<html></html>",
        file(),
        file(("2026-01-19", "bleu"), header="jour,couleur"),
        file(("2026-01-19", "vert")),
        file(("19/01/2026", "bleu")),
        file(("2026-02-30", "bleu")),
        file(("2026-01-17", "bleu"), ("2026-01-19", "bleu")),
        file(("2026-01-18", "rouge")),
        file(("2025-07-15", "rouge")),
        file(("2020-01-18", "bleu")),
        file(("2026-03-18", "bleu")),
        "date,couleur\n2026-01-19",
    ],
    ids=[
        *("empty", "a page", "no day", "another column", "another colour"),
        *("another date", "no such date", "a hole", "a red sunday", "a red summer"),
        *("too old", "too far", "cut"),
    ],
)
def test_a_file_that_is_not_as_expected_is_refused(text: str) -> None:
    with pytest.raises(TempoUnavailable):
        parse(text, TODAY)


def test_only_an_address_of_the_web_is_called() -> None:
    with pytest.raises(ValueError, match="https://"):
        download("file:///etc/passwd")


@pytest.mark.parametrize(
    ("environment", "scheduled"),
    [({}, False), ({"TEMPO_ENABLED": "no"}, False), ({"TEMPO_ENABLED": "true"}, True)],
)
def test_the_worker_only_asks_when_it_is_told_to(
    environment: dict[str, str], scheduled: bool
) -> None:
    app = create_app(environment)
    app.loader.import_default_modules()

    assert (Schedule in app.steps["consumer"]) == scheduled
    assert REFRESH in app.tasks
