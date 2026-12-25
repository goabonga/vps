# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the switch and of the schedule of the checks."""

import logging
from datetime import UTC, datetime

import pytest

from vps_run.app import create_app
from vps_run.sillage.check import last_night
from vps_run.sillage.schedule import (
    CHECK_ALL,
    CHECK_PENDING,
    SECONDS,
    Schedule,
    is_worth_a_line,
)


@pytest.mark.parametrize("value", ["", "false", "1"])
def test_osv_is_not_called_unless_it_is_enabled(value: str) -> None:
    assert Schedule not in create_app({"OSV_ENABLED": value}).steps["consumer"]


def test_the_scheduled_tasks_exist() -> None:
    app = create_app({"OSV_ENABLED": "true"})
    app.loader.import_default_modules()

    assert Schedule in app.steps["consumer"]
    assert set(SECONDS) <= set(app.tasks)


@pytest.mark.parametrize(
    ("now", "night"),
    [
        ("2026-12-24T00:59", "2026-12-23T01:00"),
        ("2026-12-24T01:00", "2026-12-24T01:00"),
    ],
)
def test_a_night_starts_at_one(now: str, night: str) -> None:
    moment = datetime.fromisoformat(now).replace(tzinfo=UTC)

    assert last_night(moment) == datetime.fromisoformat(night).replace(tzinfo=UTC)


@pytest.mark.parametrize(
    ("name", "level", "kept"),
    [
        (CHECK_PENDING, logging.INFO, False),
        (CHECK_PENDING, logging.ERROR, True),
        (CHECK_ALL, logging.INFO, True),
    ],
)
def test_the_logs_are_not_filled(name: str, level: int, kept: bool) -> None:
    record = logging.LogRecord(
        "celery", level, "", 0, "%(name)s", ({"name": name},), None
    )

    assert is_worth_a_line(record) is kept
