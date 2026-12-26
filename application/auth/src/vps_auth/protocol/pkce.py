# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Proof Key for Code Exchange (RFC 7636): who asks for the tokens began the sign-in."""

import base64
import hashlib
import hmac
import re

from vps_auth.protocol.errors import ProtocolError

# RFC 7636, 4.2: the SHA-256 of the verifier, in base64url without padding.
CHALLENGE = re.compile(r"[A-Za-z0-9_-]{43}")
# RFC 7636, 4.1.
VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}")


def challenge_of(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def check_challenge(challenge: str | None, method: str | None) -> str:
    """The challenge of an authorization request, which cannot do without one.

    RFC 9700, 2.1.1: S256 is the only method that does not show the verifier. An absent
    method means "plain" (RFC 7636, 4.3), which is refused.
    """
    if challenge is None:
        raise ProtocolError("invalid_request", "code_challenge is required")
    if method != "S256":
        raise ProtocolError("invalid_request", "code_challenge_method must be S256")
    if not CHALLENGE.fullmatch(challenge):
        raise ProtocolError("invalid_request", "code_challenge is malformed")
    return challenge


def check_verifier(verifier: str | None, challenge: str) -> None:
    """RFC 7636, 4.6."""
    if verifier is None:
        raise ProtocolError("invalid_request", "code_verifier is required")
    if not VERIFIER.fullmatch(verifier):
        raise ProtocolError("invalid_request", "code_verifier is malformed")
    if not hmac.compare_digest(challenge_of(verifier), challenge):
        raise ProtocolError("invalid_grant", "code_verifier does not match")
