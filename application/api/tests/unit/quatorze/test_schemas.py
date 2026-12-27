# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the texts that are accepted."""

import pytest
from pydantic import ValidationError

from vps_api.quatorze.schemas import KitchenName, PartIn


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("  Léa's\n Kitchen ", "Léa's Kitchen"),
        ("a\x00b\u202ec", "abc"),
        ("Cafe\u0301", "Café"),
    ],
)
def test_the_names_lose_what_nobody_sees(text: str, kept: str) -> None:
    assert KitchenName(name=text).name == kept


@pytest.mark.parametrize("text", ["", "  ", "\u200b", "!!", "x" * 121, "\u0958" * 100])
def test_a_name_that_says_nothing_or_too_much_is_refused(text: str) -> None:
    with pytest.raises(ValidationError):
        KitchenName(name=text)


def test_a_part_is_one_thing() -> None:
    with pytest.raises(ValidationError):
        PartIn()
    with pytest.raises(ValidationError):
        PartIn(name="salt", recipe="00000000-0000-0000-0000-000000000000")  # type: ignore[arg-type]
