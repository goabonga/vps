# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The codes of an authenticator application (RFC 6238 and RFC 4226)."""

import base64
import hmac
import re
import secrets
from urllib.parse import quote, urlencode

PERIOD = 30
DIGITS = 6
# The clock of a phone may be a little late or early (RFC 6238, 5.2).
DRIFT = 1


def new_secret() -> bytes:
    """160 bits, as long as the hash (RFC 4226, 4)."""
    return secrets.token_bytes(20)


def code(secret: bytes, step: int, digits: int = DIGITS) -> str:
    """RFC 4226, 5.3. SHA-1 is what every authenticator has; HMAC does not need better."""
    digest = hmac.digest(secret, step.to_bytes(8, "big"), "sha1")
    start = digest[-1] & 15
    number = int.from_bytes(digest[start : start + 4], "big") & 0x7FFFFFFF
    return str(number % 10**digits).zfill(digits)


def matching_step(secret: bytes, typed: str, now: float) -> int | None:
    """The step of the code. The caller accepts it once only (RFC 6238, 5.2)."""
    typed = re.sub(r"\s", "", typed)
    if not re.fullmatch(r"[0-9]{6}", typed):
        return None
    found = None
    current = int(now) // PERIOD
    for step in range(current - DRIFT, current + DRIFT + 1):
        if hmac.compare_digest(code(secret, step), typed):
            found = step
    return found


def readable(secret: bytes) -> str:
    return base64.b32encode(secret).decode("ascii")


def address(secret: bytes, issuer: str, email: str) -> str:
    """What the QR code holds."""
    label = quote(f"{issuer}:{email}", safe="")
    query = urlencode({"secret": readable(secret), "issuer": issuer}, quote_via=quote)
    return f"otpauth://totp/{label}?{query}"
