# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The applications, and how they prove who they are."""

import base64
import hashlib
import hmac
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import unquote_plus

from vps_auth.protocol.errors import ProtocolError
from vps_auth.protocol.redirects import check_registered

IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
SHORTEST_SECRET = 32
LONGEST_NAME = 60
# openid asks for an ID token (OpenID Connect Core, 3.1.2.1). The others give claims.
SCOPES = ("openid", "email", "roles")


# RFC 8628, 3.4.
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"


def digest(secret: str) -> str:
    """What is kept of a random secret: with 256 random bits, a slow function adds nothing."""
    return hashlib.sha256(secret.encode("utf-8", "surrogatepass")).hexdigest()


@dataclass(frozen=True)
class Client:
    """An application that runs on a server, and keeps its secret there.

    Or a program on the computer of somebody (device): it cannot keep a secret, so it has none,
    and only gets tokens when a person accepts it by a code (RFC 8628).
    """

    id: str
    name: str
    secret_digest: str = field(repr=False)
    # None for a service that only receives tokens.
    redirect_uris: frozenset[str]
    post_logout_redirect_uris: frozenset[str] = frozenset()
    backchannel_logout_uri: str = ""
    # The services that accept its access tokens (RFC 9068, 2.2).
    audiences: tuple[str, ...] = ()
    scopes: frozenset[str] = frozenset(SCOPES)
    # What the groups can give in this application.
    roles: frozenset[str] = frozenset()
    # An application of ours: nobody is asked whether it may know who they are.
    first_party: bool = False
    # Nobody uses it without a second factor.
    second_factor: bool = False
    # It accepts the tokens that people make for their programs, with these rights.
    personal_tokens: bool = False
    token_scopes: frozenset[str] = frozenset()
    device: bool = False
    # While a secret is replaced, the one of before: the application has the time to change.
    previous_digest: str = field(default="", repr=False)

    def __post_init__(self) -> None:
        if not IDENTIFIER.fullmatch(self.id):
            raise ValueError(f"{self.id!r}: lowercase letters, digits and dashes")
        # A person reads it before they accept: nothing in it is invisible.
        if not 0 < len(self.name) <= LONGEST_NAME or not self.name.isprintable():
            raise ValueError(f"{self.id}: a name has {LONGEST_NAME} characters at most")
        if self.device and (
            self.secret_digest or self.redirect_uris or self.backchannel_logout_uri
        ):
            raise ValueError(f"{self.id}: a device has neither a secret nor an address")
        if self.device and self.first_party:
            raise ValueError(f"{self.id}: a device is always accepted by somebody")
        for uri in (*self.redirect_uris, *self.post_logout_redirect_uris):
            check_registered(uri)
        if self.backchannel_logout_uri:
            check_registered(self.backchannel_logout_uri)
        for name in self.roles | self.token_scopes:
            if not IDENTIFIER.fullmatch(name):
                raise ValueError(f"{self.id}: {name!r} is not the name of a right")
        if self.token_scopes and not self.personal_tokens:
            raise ValueError(f"{self.id}: token_scopes needs personal_tokens")
        if unknown := self.scopes - set(SCOPES):
            raise ValueError(f"{self.id}: unknown scopes {sorted(unknown)}")


def read_basic(header: str) -> tuple[str, str] | None:
    """The identifier and the secret of an HTTP Basic header (RFC 6749, 2.3.1)."""
    scheme, _, encoded = header.partition(" ")
    if scheme.lower() != "basic":
        return None
    try:
        decoded = base64.b64decode(encoded.strip(), validate=True).decode("utf-8")
        name, found, secret = decoded.partition(":")
        # Each of them was encoded as in a form.
        pair = (
            unquote_plus(name, errors="strict"),
            unquote_plus(secret, errors="strict"),
        )
    except ValueError:
        return None
    return pair if found else None


def authenticate(
    clients: Mapping[str, Client], header: str | None, parameters: Mapping[str, str]
) -> Client:
    """The client that calls: every one has a secret, given in one way only.

    RFC 6749, 2.3: two methods in one request are refused. The error never says whether the
    client exists.
    """
    refused = ProtocolError("invalid_client", "the client is not known", 401)
    public = clients.get(parameters.get("client_id", ""))
    if public and public.device and header is None:
        # RFC 6749, 2.1: it says its name, that proves nothing. See /token for what it can do.
        if "client_secret" in parameters:
            raise refused
        return public
    if header is not None:
        pair = read_basic(header)
        if pair is None:
            raise refused
        if "client_secret" in parameters:
            raise ProtocolError("invalid_request", "two ways to prove who calls")
        if parameters.get("client_id", pair[0]) != pair[0]:
            raise ProtocolError(
                "invalid_request", "client_id is not the one that calls"
            )
        name, secret = pair
    else:
        name = parameters.get("client_id", "")
        secret = parameters.get("client_secret", "")
    client = clients.get(name)
    given = digest(secret)
    # Always compared, an unknown client taking as long as a known one. An application without
    # a secret has nothing that a digest is equal to.
    kept = (client.secret_digest, client.previous_digest) if client else ("", "")
    same = any([hmac.compare_digest(given, one) for one in kept])
    if client is None or client.device or not secret or not same:
        raise refused
    return client
