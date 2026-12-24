# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the signatures, made and checked by the ssh-keygen of this machine."""

import base64
import hashlib
import subprocess
from pathlib import Path

import pytest

from vps_api.chevetre.signature import (
    BEGIN,
    END,
    SignatureError,
    public_key,
    sign,
    verify,
)


@pytest.fixture
def key(tmp_path: Path) -> Path:
    return make_key(tmp_path / "key")


def make_key(path: Path, kind: str = "ed25519") -> Path:
    command = ["ssh-keygen", "-q", "-t", kind, "-N", "", "-C", "tests", "-f", str(path)]
    subprocess.run(command, check=True)
    return path


@pytest.fixture
def package(tmp_path: Path) -> Path:
    path = tmp_path / "small-server-1.2.0.zip"
    path.write_bytes(b"a package")
    return path


def public(key: Path) -> bytes:
    return public_key(key.with_suffix(".pub").read_text())


def digest(file: Path) -> bytes:
    return hashlib.sha512(file.read_bytes()).digest()


def test_a_signed_file_is_recognised(key: Path, package: Path, tmp_path: Path) -> None:
    signature = sign(package, key).read_text()

    verify(signature, digest(package), [public(make_key(tmp_path / "b")), public(key)])


def test_the_customer_checks_it_with_openssh(
    key: Path, package: Path, tmp_path: Path
) -> None:
    signature = sign(package, key)
    signers = tmp_path / "signers"
    signers.write_text(f"chevetre {key.with_suffix('.pub').read_text()}")
    command = ["ssh-keygen", "-Y", "verify", "-f", str(signers), "-I", "chevetre"]
    command += ["-n", "chevetre", "-s", str(signature)]

    good = subprocess.run(command, input=b"a package", capture_output=True)
    bad = subprocess.run(command, input=b"another one", capture_output=True)

    assert good.returncode == 0, good.stderr
    assert bad.returncode != 0


def test_another_file_is_refused(key: Path, package: Path) -> None:
    signature = sign(package, key).read_text()

    with pytest.raises(SignatureError, match="not the one that was signed"):
        verify(signature, hashlib.sha512(b"other").digest(), [public(key)])


def test_another_key_is_refused(key: Path, package: Path, tmp_path: Path) -> None:
    signature = sign(package, make_key(tmp_path / "other")).read_text()

    with pytest.raises(SignatureError, match="not known"):
        verify(signature, digest(package), [public(key)])


def test_a_signature_made_for_something_else_is_refused(
    key: Path, package: Path
) -> None:
    command = ["ssh-keygen", "-Y", "sign", "-q", "-f", str(key), "-n", "git"]
    subprocess.run([*command, str(package)], check=True)
    signature = package.with_name(f"{package.name}.sig").read_text()

    with pytest.raises(SignatureError, match="not signed for chevetre"):
        verify(signature, digest(package), [public(key)])


def test_every_cut_or_changed_signature_is_refused(key: Path, package: Path) -> None:
    text = sign(package, key).read_text().strip()
    blob = base64.b64decode(text[len(BEGIN) : -len(END)])

    for position in range(len(blob)):
        flipped = bytearray(blob)
        flipped[position] ^= 1
        for wrong in (blob[:position], bytes(flipped)):
            armored = f"{BEGIN}\n{base64.b64encode(wrong).decode()}\n{END}"
            with pytest.raises(SignatureError):
                verify(armored, digest(package), [public(key)])


@pytest.mark.parametrize(
    "text", ["", "hello", f"{BEGIN}{END}", f"{BEGIN}é{END}", "x" * 5000]
)
def test_what_is_not_a_signature_is_refused(text: str) -> None:
    with pytest.raises(SignatureError):
        verify(text, b"", [])


def test_only_ed25519_keys_are_accepted(tmp_path: Path) -> None:
    rsa = make_key(tmp_path / "rsa", "rsa").with_suffix(".pub").read_text()

    for line in (rsa, "", "ssh-ed25519", "ssh-ed25519 AAAA", "ssh-ed25519 é"):
        with pytest.raises(ValueError, match="starts with ssh-ed25519"):
            public_key(line)
