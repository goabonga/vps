# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The addresses that an account can have."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from vps_auth.accounts import read_email


@pytest.mark.parametrize(
    "text",
    [
        "",
        "a",
        "a@b",
        "a b@mail.test",
        "a@mail.test\nBcc: b@mail.test",
        "a@mail..test",
        "a@-mail.test",
        "<a@mail.test>",
        "a@mail.test,b@mail.test",
        "é@mail.test",
        "a@" + "b" * 250 + ".test",
        "a@127.0.0.1",
        # The server of emails would read another address (RFC 2047).
        "=?utf-8?q?=6de?=@mail.test",
        ".a@mail.test",
        "a..b@mail.test",
        "a" * 65 + "@mail.test",
    ],
)
def test_an_address_that_cannot_be_used_is_refused(text: str) -> None:
    assert read_email(text) is None


@given(st.text(max_size=80))
def test_an_address_is_never_two(text: str) -> None:
    found = read_email(text)
    if found:
        assert read_email(found) == found
        assert found.isascii()
        assert found.isprintable()


@pytest.mark.parametrize(
    "text",
    ["a@mail.test", "a.b+c_d-e%f@mail.test", "o'b@mail.test", "a" * 64 + "@b.fr"],
)
def test_an_ordinary_address_is_accepted(text: str) -> None:
    assert read_email(f" {text.upper()} ") == text
