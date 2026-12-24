# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What is encrypted in the database."""

import os

import pytest

from vps_auth.vault import Vault

NEW, OLD = os.urandom(32), os.urandom(32)


def test_what_is_encrypted_only_opens_where_it_belongs() -> None:
    vault = Vault([NEW])
    sealed = vault.seal(b"content", "totp a")
    assert vault.open(sealed, "totp a") == b"content"
    assert vault.seal(b"content", "totp a") != sealed
    changed = bytes([sealed[0] ^ 1]) + sealed[1:]
    for wrong, context in ((sealed, "totp b"), (changed, "totp a"), (b"", "totp a")):
        with pytest.raises(ValueError, match="no key opens"):
            vault.open(wrong, context)
    with pytest.raises(ValueError, match="no key opens"):
        Vault([OLD]).open(sealed, "totp a")


def test_the_key_of_encryption_changes() -> None:
    before, after = Vault([OLD]), Vault([NEW, OLD])
    assert after.open(before.seal(b"content", "a"), "a") == b"content"
    assert before.mac("code") in after.all_macs("code")
    assert before.mac("code") != after.mac("code")


@pytest.mark.parametrize("text", ["", "short", "c2hvcnQ=", "é" * 44])
def test_a_weak_key_of_encryption_is_refused(text: str) -> None:
    with pytest.raises(ValueError, match="key"):
        Vault.read(text)
