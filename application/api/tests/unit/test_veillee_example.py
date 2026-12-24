# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the invented example, which the real rules sort."""

from vps_api.veillee import example
from vps_api.veillee.profile import understand


def test_the_example_shows_every_group_by_the_real_rules() -> None:
    answer = example.answer()

    stages = {stage.code: stage.count for stage in answer.stages}
    assert stages == {"open": 20, "area": 18, "trade": 10, "possible": 7, "evening": 3}
    assert [item.id for item in answer.evening] == ["00-102", "00-101", "00-103"]
    assert [item.id for item in answer.ask] == ["00-106", "00-105", "00-104", "00-107"]
    assert {item.reason for item in answer.near} == {
        "size-out",
        "refused",
        "deadline",
        "place-site",
    }


def test_every_notice_of_the_area_is_accounted_for() -> None:
    answer = example.answer()
    stages = {stage.code: stage.count for stage in answer.stages}

    left = sum(answer.reasons.values())
    assert left + len(answer.evening) + len(answer.ask) == stages["area"]


def test_the_example_has_the_profile_that_its_text_gives() -> None:
    found = understand(example.TEXT)
    known = example.PROFILE.model_dump()

    assert {name: getattr(found, name) for name in known} == known
