# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The codes of the authenticator applications, with the vectors of their standards."""

import pytest

from vps_auth import totp


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        (59, "94287082"),
        (1111111109, "07081804"),
        (1111111111, "14050471"),
        (1234567890, "89005924"),
        (2000000000, "69279037"),
        (20000000000, "65353130"),
    ],
)
def test_the_codes_of_rfc_6238(moment: int, expected: str) -> None:
    """Appendix B."""
    assert totp.code(b"12345678901234567890", moment // 30, 8) == expected


def test_the_codes_of_rfc_4226() -> None:
    """Appendix D."""
    found = [totp.code(b"12345678901234567890", count) for count in range(3)]
    assert found == ["755224", "287082", "359152"]


def test_a_code_is_accepted_around_its_time() -> None:
    secret = totp.new_secret()
    typed = totp.code(secret, 100)
    assert len(secret) == 20
    for step, expected in ((98, None), (99, 100), (100, 100), (101, 100), (102, None)):
        assert totp.matching_step(secret, typed, step * 30) == expected
    assert totp.matching_step(secret, f"{typed[:3]} {typed[3:]}", 3000) == 100
    for wrong in ("", typed[:5], typed + "0", "٠" * 6, "abcdef"):
        assert totp.matching_step(secret, wrong, 3000) is None
