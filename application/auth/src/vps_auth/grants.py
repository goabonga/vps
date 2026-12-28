# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What a sign-in gives to an application: a code, then tokens."""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from vps_auth import factors
from vps_auth.groups import roles_of
from vps_auth.models import Account, Code, Grant, RefreshToken, SignIn
from vps_auth.protocol.authorization import AuthorizationRequest
from vps_auth.protocol.clients import Client, allowed, digest
from vps_auth.protocol.errors import ProtocolError
from vps_auth.protocol.pkce import check_verifier
from vps_auth.protocol.redirects import is_registered
from vps_auth.protocol.tokens import (
    ACCESS,
    ACCESS_LASTS,
    InvalidToken,
    Issuer,
    class_of,
)
from vps_auth.service import Service, new_secret
from vps_auth.sign_ins import (
    alive,
    end,
    is_elsewhere,
    lock_grant,
    prepare_notice,
    remember_application,
)
from vps_auth.watch import REUSED

# RFC 6749, 4.1.2: ten minutes at most, and as short as possible.
CODE_LASTS = timedelta(seconds=60)


def give_code(
    service: Service, db: Session, request: AuthorizationRequest, sign_in: SignIn
) -> str:
    """The code of an accepted request, bound to it (OpenID Connect Core, 3.1.2.5)."""
    now, code = service.now(), new_secret()
    grant = Grant(
        id=uuid.uuid4(),
        sign_in_id=sign_in.id,
        client_id=request.client.id,
        scopes=list(request.scopes),
        audiences=list(request.client.audiences),
        authenticated_at=sign_in.authenticated_at,
        methods=sign_in.methods,
        created_at=now,
    )
    db.add(grant)
    db.flush()
    db.add(
        Code(
            digest=digest(code),
            grant_id=grant.id,
            redirect_uri=request.redirect_uri,
            challenge=request.code_challenge,
            nonce=request.nonce,
            expires_at=now + CODE_LASTS,
        )
    )
    return code


class Refused(Exception):
    """An error whose effects must be committed before the client is told."""

    def __init__(self, error: ProtocolError) -> None:
        super().__init__(error.code)
        self.error = error


def invalid_grant() -> ProtocolError:
    """The same words whatever is wrong: the client knows enough, and so does a thief."""
    return ProtocolError("invalid_grant", "the code or the token is not valid")


def revoke_reused(service: Service, db: Session, grant: Grant, client: Client) -> None:
    """RFC 6749, 10.5 and RFC 9700, 4.14.2: one of the two who used it is a thief."""
    sign_in = db.get_one(SignIn, grant.sign_in_id)
    service.record(db, "token-reused", sign_in.account_id, client.id)
    service.saw(REUSED)
    # The session of the application goes on with nothing behind it: it is told.
    prepare_notice(service, db, sign_in, client.id)
    db.delete(grant)
    db.flush()


def use_code(
    service: Service,
    db: Session,
    client: Client,
    issuer: Issuer,
    parameters: dict[str, str],
) -> dict[str, Any]:
    """RFC 6749, 4.1.3 and OpenID Connect Core, 3.1.3. The transaction must be committed.

    The row is locked: of several requests at the same time, one gets the tokens, and the
    others make them useless.
    """
    if not (given := parameters.get("code")):
        raise ProtocolError("invalid_request", "code is required")
    query = select(Code).where(Code.digest == digest(given))
    found = db.scalar(select(Code.grant_id).where(Code.digest == digest(given)))
    grant = lock_grant(db, found) if found else None
    code = db.scalar(query.with_for_update())
    if code is None or grant is None or grant.client_id != client.id:
        raise invalid_grant()
    if code.used_at is not None:
        revoke_reused(service, db, grant, client)
        raise Refused(invalid_grant())
    if service.now() >= code.expires_at:
        raise invalid_grant()
    if not is_registered(parameters.get("redirect_uri", ""), {code.redirect_uri}):
        raise invalid_grant()
    check_verifier(parameters.get("code_verifier"), code.challenge)
    code.used_at = service.now()
    remember_application(db, grant)
    return tokens(service, db, client, issuer, grant, nonce=code.nonce)


def use_refresh_token(
    service: Service,
    db: Session,
    client: Client,
    issuer: Issuer,
    parameters: dict[str, str],
) -> dict[str, Any]:
    """RFC 6749, 6: a refresh token gives the next one, and works once (RFC 9700, 4.14.2)."""
    if not (given := parameters.get("refresh_token")):
        raise ProtocolError("invalid_request", "refresh_token is required")
    query = select(RefreshToken).where(RefreshToken.digest == digest(given))
    found = db.scalar(
        select(RefreshToken.grant_id).where(RefreshToken.digest == digest(given))
    )
    grant = lock_grant(db, found) if found else None
    token = db.scalar(query.with_for_update())
    if token is None or grant is None or grant.client_id != client.id:
        raise invalid_grant()
    if token.used_at is not None:
        revoke_reused(service, db, grant, client)
        raise Refused(invalid_grant())
    scopes = grant.scopes
    if asked := parameters.get("scope"):
        # Less than what was given, never more (RFC 6749, 6).
        if not set(asked.split(" ")) <= set(scopes):
            raise ProtocolError("invalid_scope", "scope is more than what was given")
        scopes = sorted(set(asked.split(" ")))
    token.used_at = service.now()
    return tokens(service, db, client, issuer, grant, scopes=scopes)


def tokens(
    service: Service,
    db: Session,
    client: Client,
    issuer: Issuer,
    grant: Grant,
    nonce: str | None = None,
    scopes: Collection[str] | None = None,
) -> dict[str, Any]:
    """The answer of the token endpoint (OpenID Connect Core, 3.1.3.3 and 12.2)."""
    now = service.now()
    sign_in = alive(db, db.get(SignIn, grant.sign_in_id), now)
    if sign_in is None:
        raise invalid_grant()
    account = db.get_one(Account, sign_in.account_id)
    if not factors.enough(service, db, account, client, grant.methods):
        raise invalid_grant()
    scopes = grant.scopes if scopes is None else scopes
    # A client may have lost a scope since, or a service may not declare it any more.
    scopes = allowed(client, service.settings.clients, scopes, grant.audiences)
    refresh = new_secret()
    db.add(
        RefreshToken(
            digest=digest(refresh),
            grant_id=grant.id,
            created_at=now,
        )
    )
    moment, subject = int(now.timestamp()), str(account.id)
    answer: dict[str, Any] = {
        "access_token": issuer.access_token(
            subject=subject,
            client_id=client.id,
            audiences=[name for name in client.audiences if name in grant.audiences],
            scopes=scopes,
            grant=str(grant.id),
            identifier=str(uuid.uuid4()),
            now=moment,
        ),
        "token_type": "Bearer",
        "expires_in": ACCESS_LASTS,
        "refresh_token": refresh,
        "scope": " ".join(scopes),
    }
    if "openid" in scopes:
        answer["id_token"] = issuer.id_token(
            subject=subject,
            client_id=client.id,
            session=str(sign_in.id),
            authenticated_at=int(grant.authenticated_at.timestamp()),
            methods=grant.methods,
            now=moment,
            nonce=nonce,
        )
    return answer


def revoke(
    service: Service, db: Session, client: Client, issuer: Issuer, token: str, now: int
) -> bool:
    """RFC 7009, 2.1. Either token ends the whole grant. Another client's is left alone.

    It is not a sign-out (Back-Channel Logout, 2.5): the session goes on, for the other
    applications and for the other grants of this one. It is told when the session ends.
    But for a session that no browser has here: nothing is left of it.
    """
    query = select(RefreshToken.grant_id).where(RefreshToken.digest == digest(token))
    found = db.scalar(query)
    if found is None:
        try:
            claims = issuer.read(token, ACCESS, now, expired=True)
            found = uuid.UUID(claims["grant"])
        except (InvalidToken, KeyError, ValueError):
            return False
    grant = lock_grant(db, found)
    if grant is None or grant.client_id != client.id:
        return False
    sign_in = db.get_one(SignIn, grant.sign_in_id)
    if is_elsewhere(sign_in):
        end(service, db, sign_in)
    else:
        db.delete(grant)
    return True


@dataclass(frozen=True)
class Access:
    """An access token that is worth something now."""

    claims: dict[str, Any]
    account: Account
    grant: Grant
    client: Client


def read_access(
    service: Service, db: Session, issuer: Issuer, token: str
) -> Access | None:
    """The signature and the time, then what they do not say: the grant is still there."""
    now = service.now()
    try:
        claims = issuer.read(token, ACCESS, int(now.timestamp()))
        grant = db.get(Grant, uuid.UUID(claims["grant"]))
    except (InvalidToken, KeyError, ValueError):
        return None
    if grant is None:
        return None
    sign_in = alive(db, db.get(SignIn, grant.sign_in_id), now)
    client = service.settings.clients.get(grant.client_id)
    if sign_in is None or client is None:
        return None
    account = db.get_one(Account, sign_in.account_id)
    if not factors.enough(service, db, account, client, grant.methods):
        return None
    return Access(claims, account, grant, client)


def introspect(
    service: Service, db: Session, access: Access | None, caller: Client
) -> dict[str, Any]:
    """RFC 7662, 2.2. Who may not use a token only learns that it is not active for them."""
    if access is None or caller.id not in {
        access.claims["client_id"],
        *access.claims["aud"],
    }:
        return {"active": False}
    names = ("iss", "sub", "aud", "client_id", "scope", "exp", "iat", "jti")
    claims = {name: access.claims[name] for name in names}
    # What the token still gives, and to this service: the scopes of another one are not its
    # business. The application itself sees them all.
    own = caller.id == access.client.id
    given = access.claims["scope"].split(" ")
    scopes = allowed(
        access.client, service.settings.clients, given, access.grant.audiences
    )
    scopes = [
        name
        for name in scopes
        if own or ":" not in name or name.partition(":")[0] == caller.id
    ]
    claims["scope"] = " ".join(scopes)
    if "roles" in scopes:
        # The ones of now, and of the caller: a role that was taken away stops at the next
        # request, and nobody learns the roles of somebody in another application.
        claims["roles"] = roles_of(service, db, access.account.id, caller.id)
    # RFC 9470, 6.2: for an API that wants a second factor, or a recent sign-in.
    claims["acr"] = class_of(access.grant.methods)
    claims["auth_time"] = int(access.grant.authenticated_at.timestamp())
    return {"active": True, "token_type": "Bearer", **claims}
