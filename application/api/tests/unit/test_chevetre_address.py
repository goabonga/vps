# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the addresses that open an account."""

import pytest

from vps_api.chevetre.accounts import address


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (" You@Customer.Example ", "you@customer.example"),
        ("a.b+c@mail.customer.example", "a.b+c@mail.customer.example"),
    ],
)
def test_an_address_has_one_form(text: str, expected: str) -> None:
    assert address(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        "you",
        "you@localhost",
        "you@customer.example\nBcc: all@customer.example",
        "you@customer.example, all@customer.example",
        "<you@customer.example>",
        "you@-customer.example",
        "you@customer..example",
        "you\0@customer.example",
        "yoù@customer.example",
        "a" * 65 + "@customer.example",
        "you@" + "a." * 150 + "example",
        "\ud800@customer.example",
    ],
)
def test_what_is_not_an_address_is_refused(text: str) -> None:
    with pytest.raises(ValueError, match="you@example.com"):
        address(text)
