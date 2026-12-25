# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the signature of the log."""

from base64 import b64decode, b64encode
from hashlib import sha256

import pytest
from cryptography.exceptions import InvalidSignature

from vps_run.greffier.note import SigningKey, signing_key, temporary_key

# The example of https://pkg.go.dev/golang.org/x/mod/sumdb/note, whose keys are public.
GO_PRIVATE = (
    "PRIVATE+KEY+PeterNeumann+c74f20a3+AYEKFALVFGyNhPJEMzD1QIDr+Y7hfZx09iUvxdXHKDFz"
)
GO_PUBLIC = "PeterNeumann+c74f20a3+ARpc2QcUPDhMQegwxbzhKqiBfsVkmqq/LDE4izWy10TW"


def test_the_keys_are_the_ones_of_go() -> None:
    key = SigningKey.parse(GO_PRIVATE)

    assert key.verifier == GO_PUBLIC
    assert key.secret == GO_PRIVATE


def test_a_head_is_a_signed_checkpoint() -> None:
    key = SigningKey.parse(GO_PRIVATE)
    root = sha256().digest()

    text, signature = key.checkpoint(12, root).split("\n\n")

    assert text == f"PeterNeumann\n12\n{b64encode(root).decode()}"
    dash, name, encoded = signature.rstrip("\n").split(" ")
    assert (dash, name) == ("—", "PeterNeumann")
    decoded = b64decode(encoded)
    assert decoded[:4].hex() == "c74f20a3"
    key.private.public_key().verify(decoded[4:], f"{text}\n".encode())
    with pytest.raises(InvalidSignature):
        key.private.public_key().verify(decoded[4:], text.encode())


@pytest.mark.parametrize(
    "text",
    [
        "secret",
        GO_PUBLIC,
        GO_PRIVATE.replace("c74f20a3", "c74f20a4"),
        GO_PRIVATE.replace("Peter", "Paul"),
        GO_PRIVATE[:-4],
        GO_PRIVATE.replace("+AY", "+BY"),
    ],
)
def test_an_error_never_shows_the_key(text: str) -> None:
    with pytest.raises(ValueError, match="private key") as error:
        SigningKey.parse(text)

    assert "FGyNhPJ" not in str(error.value)
    assert error.value.__cause__ is None


@pytest.mark.parametrize("name", ["", "a b", "a+b", "a\nb"])
def test_a_log_has_a_name_that_a_note_can_hold(name: str) -> None:
    with pytest.raises(ValueError, match="name"):
        SigningKey.generate(name)


def test_without_a_key_one_is_made_for_the_process() -> None:
    key = signing_key({})

    assert key.temporary
    assert key is temporary_key()
    assert key.name == "greffier.invalid/temporary"
    assert not signing_key({"GREFFIER_SIGNING_KEY": GO_PRIVATE}).temporary
