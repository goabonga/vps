# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The signature of a package, the one of `ssh-keygen -Y sign`.

Whoever has OpenSSH can check it, without another tool. It signs the SHA-512 of the file, so the
api checks it before it reads the file. The format: PROTOCOL.sshsig, in the sources of OpenSSH.
"""

import base64
import binascii
import struct
import subprocess
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

# A signature only counts for what it was made for.
NAMESPACE = "chevetre"
ALGORITHM = b"ssh-ed25519"
MAGIC = b"SSHSIG"
BEGIN, END = "-----BEGIN SSH SIGNATURE-----", "-----END SSH SIGNATURE-----"
MAX_LENGTH = 2_000


class SignatureError(ValueError):
    """The signature is not the one of a known key for this file."""


def string(value: bytes) -> bytes:
    return struct.pack(">I", len(value)) + value


def strings(data: bytes) -> list[bytes]:
    """Reads the values that follow each other, until the end."""
    values = []
    while data:
        if len(data) < 4:
            raise SignatureError("cut short")
        (length,) = struct.unpack(">I", data[:4])
        if length > len(data) - 4:
            raise SignatureError("cut short")
        values.append(data[4 : 4 + length])
        data = data[4 + length :]
    return values


def public_key(line: str) -> bytes:
    """The key of a line `ssh-ed25519 AAAA... comment`, as `ssh-keygen` writes it."""
    algorithm, _, rest = line.strip().partition(" ")
    try:
        blob = base64.b64decode(rest.split(" ")[0], validate=True)
        kind, key = strings(blob)
    except (ValueError, binascii.Error) as error:
        raise ValueError("a public key starts with ssh-ed25519 AAAA") from error
    if algorithm.encode() != ALGORITHM or kind != ALGORITHM or len(key) != 32:
        raise ValueError("a public key starts with ssh-ed25519 AAAA")
    return key


def verify(signature: str, sha512: bytes, keys: list[bytes]) -> None:
    """Fails unless one of the keys signed the file that has this SHA-512."""
    text = signature.strip()
    if len(text) > MAX_LENGTH or not (text.startswith(BEGIN) and text.endswith(END)):
        raise SignatureError("not a signature of ssh-keygen")
    try:
        blob = base64.b64decode(
            "".join(text[len(BEGIN) : -len(END)].split()), validate=True
        )
    except (ValueError, binascii.Error) as error:
        raise SignatureError("not a signature of ssh-keygen") from error
    if blob[: len(MAGIC)] != MAGIC or blob[6:10] != struct.pack(">I", 1):
        raise SignatureError("not a signature of ssh-keygen")
    try:
        key_blob, namespace, reserved, hash_name, signed = strings(blob[10:])
        kind, key = strings(key_blob)
        signed_kind, value = strings(signed)
    except ValueError as error:
        raise SignatureError("not a signature of ssh-keygen") from error
    if namespace != NAMESPACE.encode() or hash_name != b"sha512":
        raise SignatureError(f"not signed for {NAMESPACE} with sha512")
    if kind != ALGORITHM or signed_kind != ALGORITHM or key not in keys:
        raise SignatureError("signed by a key that is not known")
    message = MAGIC + b"".join(map(string, (namespace, reserved, hash_name, sha512)))
    try:
        Ed25519PublicKey.from_public_bytes(key).verify(value, message)
    except (InvalidSignature, ValueError) as error:
        raise SignatureError("the file is not the one that was signed") from error


def sign(file: Path, key: Path) -> Path:
    """Signs a file with a private key, or the one that an agent holds for this public key."""
    signature = file.with_name(f"{file.name}.sig")
    # Else, ssh-keygen asks whether to replace it.
    signature.unlink(missing_ok=True)
    command = [
        "ssh-keygen",
        "-Y",
        "sign",
        "-q",
        "-f",
        str(key),
        "-n",
        NAMESPACE,
        str(file),
    ]
    subprocess.run(command, check=True)  # noqa: S603
    return signature
