# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The authorization request (OpenID Connect Core, 3.1.2)."""

import re
from collections.abc import Mapping
from dataclasses import dataclass

from vps_auth.protocol.clients import Client, allowed
from vps_auth.protocol.errors import ProtocolError, Untrusted
from vps_auth.protocol.pkce import check_challenge
from vps_auth.protocol.redirects import is_registered
from vps_auth.protocol.tokens import CLASSES, MULTIPLE

PROMPTS = {"none", "login", "consent", "select_account"}
# RFC 6749, appendix A.4 and A.5: printable ASCII.
PRINTABLE = re.compile(r"[\x20-\x7e]*")
LONGEST = 1024
SINCE = "signed_in_since"


@dataclass(frozen=True)
class AuthorizationRequest:
    client: Client
    redirect_uri: str
    scopes: tuple[str, ...]
    code_challenge: str
    state: str | None = None
    nonce: str | None = None
    prompts: frozenset[str] = frozenset()
    max_age: int | None = None
    login_hint: str | None = None
    id_token_hint: str | None = None
    acr_values: str | None = None
    # Ours, once a new sign-in was asked: the moment from which it counts.
    since: int | None = None

    @property
    def wants_factor(self) -> bool:
        """Each class of the list is enough, in the order that the application prefers
        (3.1.2.1). Who has a second factor is asked for it in any case."""
        asked = {name for name in (self.acr_values or "").split() if name in CLASSES}
        return asked == {MULTIPLE}


class Returned(ProtocolError):
    """An error that the browser brings back to the client, at an address that was checked."""

    def __init__(
        self, error: ProtocolError, redirect_uri: str, state: str | None
    ) -> None:
        super().__init__(error.code, error.description)
        self.redirect_uri = redirect_uri
        self.state = state


def read_scopes(
    text: str, client: Client, clients: Mapping[str, Client]
) -> tuple[str, ...]:
    """RFC 6749, 3.3. A scope that is unknown, or not for this client, is ignored.

    The token response then says which ones were given (OpenID Connect Core, 3.1.2.1).
    """
    return tuple(allowed(client, clients, text.split(" ")))


def read_max_age(text: str | None) -> int | None:
    if text is None:
        return None
    if not re.fullmatch(r"[0-9]{1,9}", text):
        raise ProtocolError("invalid_request", "max_age must be a number of seconds")
    return int(text)


def read_since(text: str | None) -> int | None:
    """Only our own pages write it: anything else is a parameter that is not known.

    Who takes it away from the address of their browser could have taken away what it stands
    for. The application then sees it in auth_time.
    """
    return int(text) if text and re.fullmatch(r"[0-9]{1,12}", text) else None


def read_prompts(text: str | None) -> frozenset[str]:
    prompts = frozenset((text or "").split())
    if prompts - PROMPTS:
        raise ProtocolError("invalid_request", "prompt has an unknown value")
    if "none" in prompts and len(prompts) > 1:
        raise ProtocolError("invalid_request", "prompt none goes alone")
    return prompts


def check(
    parameters: Mapping[str, str], clients: Mapping[str, Client]
) -> AuthorizationRequest:
    """The request, once every rule is checked.

    Untrusted until the client and the address are known, Returned after that.
    """
    client = clients.get(parameters.get("client_id", ""))
    if client is None:
        raise Untrusted("The application is not known.")
    # OpenID Connect Core, 3.1.2.1: required, even when the client only has one.
    redirect_uri = parameters.get("redirect_uri", "")
    if not is_registered(redirect_uri, client.redirect_uris):
        raise Untrusted("The application gave an address that it did not declare.")
    state = parameters.get("state")
    try:
        return check_trusted(parameters, client, redirect_uri, clients)
    except ProtocolError as error:
        # What cannot be sent back as it came is not sent back.
        kept = state if state and PRINTABLE.fullmatch(state) else None
        raise Returned(error, redirect_uri, kept) from error


def check_trusted(
    parameters: Mapping[str, str],
    client: Client,
    redirect_uri: str,
    clients: Mapping[str, Client],
) -> AuthorizationRequest:
    # OpenID Connect Core, 6: both would replace the parameters that were read.
    if "request" in parameters:
        raise ProtocolError("request_not_supported", "request is not supported")
    if "request_uri" in parameters:
        raise ProtocolError("request_uri_not_supported", "request_uri is not supported")
    if "registration" in parameters:
        raise ProtocolError(
            "registration_not_supported", "registration is not supported"
        )
    response_type = parameters.get("response_type")
    if response_type is None:
        raise ProtocolError("invalid_request", "response_type is required")
    if response_type != "code":
        raise ProtocolError("unsupported_response_type", "response_type must be code")
    if parameters.get("response_mode", "query") != "query":
        raise ProtocolError("invalid_request", "response_mode must be query")
    for name in ("state", "nonce", "login_hint", "acr_values"):
        value = parameters.get(name, "")
        if not PRINTABLE.fullmatch(value) or len(value) > LONGEST:
            raise ProtocolError("invalid_request", f"{name} is malformed")
    scopes = read_scopes(parameters.get("scope", ""), client, clients)
    if "openid" not in scopes:
        raise ProtocolError("invalid_scope", "scope must have openid")
    return AuthorizationRequest(
        client=client,
        redirect_uri=redirect_uri,
        scopes=scopes,
        code_challenge=check_challenge(
            parameters.get("code_challenge"), parameters.get("code_challenge_method")
        ),
        state=parameters.get("state"),
        nonce=parameters.get("nonce"),
        prompts=read_prompts(parameters.get("prompt")),
        max_age=read_max_age(parameters.get("max_age")),
        login_hint=parameters.get("login_hint"),
        id_token_hint=parameters.get("id_token_hint"),
        acr_values=parameters.get("acr_values"),
        since=read_since(parameters.get(SINCE)),
    )


@dataclass(frozen=True)
class SignedIn:
    """Who is in front of the browser, and since when."""

    subject: str
    authenticated_at: int


def needs_sign_in(
    request: AuthorizationRequest,
    signed_in: SignedIn | None,
    now: int,
    hinted: str | None = None,
) -> bool:
    """OpenID Connect Core, 3.1.2.1 and 3.1.2.3. hinted is the subject of id_token_hint."""
    if signed_in is None or request.prompts & {"login", "select_account"}:
        return True
    if hinted is not None and hinted != signed_in.subject:
        return True
    if request.since is not None and signed_in.authenticated_at < request.since:
        return True
    return (
        request.max_age is not None
        and now - signed_in.authenticated_at > request.max_age
    )


def is_wrong_person(
    request: AuthorizationRequest, signed_in: SignedIn | None, hinted: str | None
) -> bool:
    """OpenID Connect Core, 3.1.2.1: the one of id_token_hint was asked, another came."""
    return (
        signed_in is not None
        and hinted is not None
        and hinted != signed_in.subject
        and request.since is not None
        and signed_in.authenticated_at >= request.since
    )


def needs_consent(request: AuthorizationRequest, consented: frozenset[str]) -> bool:
    """OpenID Connect Core, 3.1.2.4."""
    if "consent" in request.prompts:
        return True
    return not request.client.first_party and not set(request.scopes) <= consented
