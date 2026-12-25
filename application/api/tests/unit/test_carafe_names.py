# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""Unit tests of the English names of what is measured."""

import pytest

from vps_api.carafe.names import english, names


@pytest.mark.parametrize(
    ("code", "name"),
    [("PB", "Lead"), ("CTF", "Coliform bacteria"), ("SB", "Antimony"), ("?", "")],
)
def test_a_code_has_its_name(code: str, name: str) -> None:
    assert english(code) == name


def test_every_name_is_plain_ascii_and_not_empty() -> None:
    """An accent would be a French name that was left there."""
    allowed = str.maketrans("", "", "°")
    assert [n for n in names().values() if not n.translate(allowed).isascii()] == []
    assert all(names().values())
