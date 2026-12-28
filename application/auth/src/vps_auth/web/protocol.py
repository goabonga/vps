# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The endpoints of OAuth 2.0 and OpenID Connect."""

import re
from dataclasses import replace
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from vps_auth import accounts, devices, factors, personal_tokens
from vps_auth.grants import (
    Access,
    Refused,
    give_code,
    introspect,
    read_access,
    revoke,
    use_code,
    use_refresh_token,
)
from vps_auth.groups import roles_of
from vps_auth.models import Account, Consent, SignIn
from vps_auth.protocol.authorization import (
    SINCE,
    AuthorizationRequest,
    Returned,
    SignedIn,
    check,
    is_wrong_person,
    needs_consent,
    needs_sign_in,
    read_scopes,
)
from vps_auth.protocol.clients import DEVICE_GRANT, Client, authenticate
from vps_auth.protocol.discovery import document
from vps_auth.protocol.errors import ProtocolError, Untrusted
from vps_auth.protocol.parameters import decode
from vps_auth.protocol.redirects import add_parameters, is_registered, origin
from vps_auth.protocol.tokens import IDENTITY, InvalidToken, claims_of, jwks
from vps_auth.service import (
    ATTACKED_CLIENT,
    ATTACKED_DEVICE,
    CLIENT_ADDRESS,
    TOKEN_ADDRESS,
    TooMany,
)
from vps_auth.sign_ins import end
from vps_auth.watch import CLIENTS, DEVICES
from vps_auth.web.context import (
    FORM,
    SESSION,
    Body,
    Context,
    Ctx,
    answer_error,
    drop_cookie,
    page,
    policy,
    redirect,
)

router = APIRouter()
internal = APIRouter()
# RFC 6749, 5.1.
SECRET = {"Cache-Control": "no-store", "Pragma": "no-cache"}


@router.get("/.well-known/openid-configuration")
def discovery(ctx: Ctx) -> JSONResponse:
    """OpenID Connect Discovery, 4. Any page may read it."""
    settings = ctx.service.settings
    known = list(settings.clients.values())
    devices = any(client.device for client in known)
    challenge = any(client.authorization_challenge for client in known)
    return public(document(settings.issuer, devices, challenge))


@router.get("/jwks.json")
def keys(ctx: Ctx) -> JSONResponse:
    return public(jwks(ctx.keyring.get().published.values()))


def public(content: dict[str, Any]) -> JSONResponse:
    headers = {
        "Cache-Control": "public, max-age=3600",
        "Access-Control-Allow-Origin": "*",
    }
    return JSONResponse(content, headers=headers)


@router.post("/authorize")
def authorize_by_form(ctx: Ctx, content: Body) -> Response:
    """OpenID Connect Core, 3.1.2.1 wants both methods.

    The browser does not send the cookies with a form of another site: it comes back with
    them.
    """
    try:
        values = decode(content.decode("ascii"))
    except (ProtocolError, UnicodeDecodeError):
        return unreadable(ctx)
    return redirect(f"/authorize?{urlencode(values)}")


def unreadable(ctx: Context) -> Response:
    return page(ctx, "error.html", 400, message="The request cannot be read.")


@router.get("/authorize")
def authorize(ctx: Ctx) -> Response:
    try:
        asked = check(decode(ctx.request.url.query), ctx.service.settings.clients)
    except Returned as error:
        return answer_error(ctx, error)
    except Untrusted as error:
        return page(ctx, "error.html", 400, message=str(error))
    except ProtocolError:
        return unreadable(ctx)
    service, hint = ctx.service, hinted(ctx, asked)
    if not hint:
        # Nobody can satisfy one that cannot be read: it only asks for a sign-in.
        asked = replace(asked, id_token_hint=None)
    with service.sessions.begin() as db:
        found = ctx.signed_in(db)
        known = seen(found)
        now = int(service.now().timestamp())
        if needs_sign_in(asked, known, now, hint) or not found:
            if "none" in asked.prompts:
                return refuse(ctx, asked, "login_required", "the user is not signed in")
            if is_wrong_person(asked, known, hint):
                return refuse(ctx, asked, "login_required", "another user signed in")
            return redirect(f"/sign-in?{urlencode({'request': again(asked, now)})}")
        sign_in, account = found
        methods = sign_in.methods
        if needs_factor(ctx, db, account, asked, methods):
            if "none" in asked.prompts:
                return refuse(ctx, asked, "interaction_required", "a second factor")
            # With a factor, a new sign-in asks for it. Without one, it is added first.
            has_one = accounts.has_second_factor(db, account)
            path = "/sign-in" if has_one else "/factor"
            return redirect(f"{path}?{urlencode({'request': again(asked)})}")
        given = db.get(Consent, (account.id, asked.client.id))
        if needs_consent(asked, consented(given, asked.client)):
            if "none" in asked.prompts:
                return refuse(ctx, asked, "consent_required", "the user must accept")
            return redirect(f"/consent?{urlencode({'request': again(asked)})}")
        return accept(ctx, db, asked, sign_in)


def consented(given: Consent | None, client: Client) -> frozenset[str]:
    """The scopes that the person accepted, for every service that the client calls now."""
    if given is None or not set(client.audiences) <= set(given.audiences):
        return frozenset()
    return frozenset(given.scopes)


def seen(found: tuple[SignIn, Account] | None) -> SignedIn | None:
    if found is None:
        return None
    return SignedIn(str(found[1].id), int(found[0].authenticated_at.timestamp()))


def needs_factor(
    ctx: Context,
    db: Session,
    account: Account,
    asked: AuthorizationRequest,
    methods: list[str],
) -> bool:
    if asked.wants_factor and not factors.proved(db, account, methods):
        return True
    return not factors.enough(ctx.service, db, account, asked.client, methods)


def hinted(ctx: Context, asked: AuthorizationRequest) -> str | None:
    """Who the application thinks is there (id_token_hint). The token may be over."""
    if asked.id_token_hint is None:
        return None
    try:
        claims = ctx.keyring.get().read(asked.id_token_hint, IDENTITY, 0, expired=True)
    except InvalidToken:
        # Nobody: the user is asked, or the application is told that it cannot be known.
        return ""
    return str(claims["sub"]) if claims["aud"] == asked.client.id else ""


def again(asked: AuthorizationRequest, since: int | None = None) -> str:
    """The same request, for our pages.

    prompt=login, and a max_age that is over, become the moment from which a sign-in counts:
    asked again as they came, they would never be satisfied.
    """
    values = {
        "client_id": asked.client.id,
        "redirect_uri": asked.redirect_uri,
        "response_type": "code",
        "scope": " ".join(asked.scopes),
        "code_challenge": asked.code_challenge,
        "code_challenge_method": "S256",
        "state": asked.state,
        "nonce": asked.nonce,
        "login_hint": asked.login_hint,
        "acr_values": asked.acr_values,
        "id_token_hint": asked.id_token_hint,
        SINCE: str(since or asked.since or ""),
        "prompt": "consent" if "consent" in asked.prompts else None,
    }
    return urlencode({name: value for name, value in values.items() if value})


def refuse(
    ctx: Context, asked: AuthorizationRequest, code: str, description: str
) -> Response:
    error = Returned(ProtocolError(code, description), asked.redirect_uri, asked.state)
    return answer_error(ctx, error)


def accept(
    ctx: Context, db: Session, asked: AuthorizationRequest, sign_in: SignIn
) -> Response:
    """OpenID Connect Core, 3.1.2.5, with the issuer (RFC 9207, 2)."""
    code = give_code(ctx.service, db, asked, sign_in)
    values = {"code": code, "iss": ctx.service.settings.issuer}
    if asked.state:
        values["state"] = asked.state
    return redirect(add_parameters(asked.redirect_uri, values))


def oauth_error(error: ProtocolError) -> JSONResponse:
    """RFC 6749, 5.2."""
    headers = dict(SECRET)
    if error.status == 401:
        headers["WWW-Authenticate"] = 'Basic realm="clients"'
    content = {"error": error.code, "error_description": error.description}
    return JSONResponse(content, error.status, headers)


def read_client_call(ctx: Context, content: bytes) -> tuple[Client, dict[str, str]]:
    """A call from the server of an application: who it is, and what it asks."""
    kind = ctx.request.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind != FORM or ctx.request.url.query:
        raise ProtocolError(
            "invalid_request", "the parameters go in a form, in the body"
        )
    try:
        parameters = decode(content.decode("ascii"))
    except UnicodeDecodeError as error:
        raise ProtocolError("invalid_request", "the request cannot be read") from error
    header = ctx.request.headers.get("authorization")
    try:
        client = authenticate(ctx.service.settings.clients, header, parameters)
    except ProtocolError as error:
        # Only the errors are counted: an application calls from one address for everybody.
        if error.status == 401:
            try:
                ctx.service.saw(CLIENTS)
                ctx.service.throttle_address(CLIENT_ADDRESS, ctx.address)
                if ctx.service.watch.attacked(CLIENTS):
                    ctx.service.throttle_address(ATTACKED_CLIENT, ctx.address)
            except TooMany:
                raise ProtocolError("invalid_client", "too many errors", 429) from error
        raise
    return client, parameters


@router.post("/token")
def token(ctx: Ctx, content: Body) -> JSONResponse:
    try:
        client, parameters = read_client_call(ctx, content)
        kind = parameters.get("grant_type")
        if kind is None:
            raise ProtocolError("invalid_request", "grant_type is required")
        use = {
            "authorization_code": use_code,
            "refresh_token": use_refresh_token,
            DEVICE_GRANT: devices.use_device_code,
        }
        if kind not in use:
            raise ProtocolError("unsupported_grant_type", "grant_type is not supported")
        # A client without a secret only has the grant that a person accepts by a code, and
        # the others do not have that one.
        if kind == ("authorization_code" if client.device else DEVICE_GRANT):
            raise ProtocolError("unauthorized_client", "not for this client")
        issuer = ctx.keyring.get()
        with ctx.service.sessions.begin() as db:
            try:
                answer = use[kind](ctx.service, db, client, issuer, parameters)
            except Refused as refused:
                error = refused.error
            else:
                return JSONResponse(answer, headers=SECRET)
        raise error
    except ProtocolError as error:
        return oauth_error(error)


@router.post("/device_authorization")
def start_device(ctx: Ctx, content: Body) -> JSONResponse:
    """RFC 8628, 3.1. For the clients that are declared for it."""
    try:
        client, parameters = read_client_call(ctx, content)
        if not client.device:
            raise ProtocolError("unauthorized_client", "not for this client")
        clients = ctx.service.settings.clients
        scopes = read_scopes(parameters.get("scope", ""), client, clients)
        if not scopes:
            raise ProtocolError("invalid_scope", "scope has nothing for this client")
        ctx.service.throttle_address(devices.START_ADDRESS, ctx.address)
        if ctx.service.watch.attacked(DEVICES):
            ctx.service.throttle_address(ATTACKED_DEVICE, ctx.address)
        ctx.service.saw(DEVICES)
        with ctx.service.sessions.begin() as db:
            answer = devices.start(ctx.service, db, client, scopes, ctx.address)
    except TooMany:
        return oauth_error(ProtocolError("slow_down", "too many requests", 429))
    except ProtocolError as error:
        return oauth_error(error)
    return JSONResponse(answer, headers=SECRET)


@router.post("/revoke")
def revocation(ctx: Ctx, content: Body) -> Response:
    """RFC 7009, 2.2: the answer is the same for a token that is not known."""
    try:
        client, parameters = read_client_call(ctx, content)
        if not (given := parameters.get("token")):
            raise ProtocolError("invalid_request", "token is required")
    except ProtocolError as error:
        return oauth_error(error)
    issuer, now = ctx.keyring.get(), int(ctx.service.now().timestamp())
    with ctx.service.sessions.begin() as db:
        if revoke(ctx.service, db, client, issuer, given, now):
            ctx.service.record(db, "token-revoked", client=client.id)
    return Response(status_code=200, headers=SECRET)


@internal.post("/introspect")
def introspection(ctx: Ctx, content: Body) -> JSONResponse:
    """RFC 7662, for our own services: it does not answer on the public port."""
    try:
        client, parameters = read_client_call(ctx, content)
        if client.device:
            # It proves nothing: anybody could ask in its name.
            raise ProtocolError("invalid_client", "the client is not known", 401)
        if not (given := parameters.get("token")):
            raise ProtocolError("invalid_request", "token is required")
    except ProtocolError as error:
        return oauth_error(error)
    if given.startswith(personal_tokens.PREFIX):
        with ctx.service.sessions.begin() as db:
            found = personal_tokens.introspect(ctx.service, db, given, client)
            return JSONResponse(found, headers=SECRET)
    issuer = ctx.keyring.get()
    with ctx.service.sessions.begin() as db:
        access = read_access(ctx.service, db, issuer, given)
        return JSONResponse(introspect(ctx.service, db, access, client), headers=SECRET)


@router.api_route("/userinfo", methods=["GET", "POST"])
def userinfo(ctx: Ctx) -> JSONResponse:
    """OpenID Connect Core, 5.3. The token goes in its header, that is required.

    In a body or an address it is only allowed (RFC 6750, 2.2 and 2.3), and not recommended.
    """
    header = ctx.request.headers.get("authorization", "")
    found = re.fullmatch(r"(?i:bearer) +([A-Za-z0-9._~+/-]+=*)", header)
    if not found:
        return bearer_error()
    issuer = ctx.keyring.get()
    with ctx.service.sessions.begin() as db:
        access = read_access(ctx.service, db, issuer, found[1])
        if access is not None:
            return userinfo_of(ctx, db, access)
    # Only the errors are counted, as for the secrets: the good tokens still work.
    ctx.service.throttle_address(TOKEN_ADDRESS, ctx.address)
    return bearer_error("invalid_token")


def userinfo_of(ctx: Context, db: Session, access: Access) -> JSONResponse:
    scopes = access.claims["scope"].split(" ")
    if "openid" not in scopes:
        return bearer_error("insufficient_scope", 403)
    client = access.claims["client_id"]
    roles = roles_of(ctx.service, db, access.account.id, client)
    claims = claims_of(scopes, access.account.email, roles)
    return JSONResponse({"sub": access.claims["sub"], **claims}, headers=SECRET)


def bearer_error(code: str | None = None, status: int = 401) -> JSONResponse:
    """RFC 6750, 3: no code of error for who brings no token."""
    challenge = 'Bearer realm="accounts"' + (f', error="{code}"' if code else "")
    headers = {**SECRET, "WWW-Authenticate": challenge}
    return JSONResponse({"error": code} if code else {}, status, headers)


@router.post("/logout")
def logout_by_form(ctx: Ctx, content: Body) -> Response:
    """As for /authorize: the browser comes back with its cookies."""
    try:
        values = decode(content.decode("ascii"))
    except (ProtocolError, UnicodeDecodeError):
        return unreadable(ctx)
    return redirect(f"/logout?{urlencode(values)}")


@router.get("/logout")
def logout(ctx: Ctx) -> Response:
    """OpenID Connect RP-Initiated Logout, 2 and 3.

    The session ends at once when the application proves whose it is. Otherwise the user is
    asked: else any site could sign them out.
    """
    try:
        values = decode(ctx.request.url.query)
        client, claims = read_logout(ctx, values)
        target = read_target(values, client)
    except (ProtocolError, Untrusted) as error:
        return no_logout(ctx, error)
    with ctx.service.sessions.begin() as db:
        found = ctx.signed_in(db)
        if found and (not claims or claims.get("sid") != str(found[0].id)):
            asked = page(ctx, "logout.html", carried=urlencode(values))
            if target:
                # The answer to the form goes there.
                name = "Content-Security-Policy"
                asked.headers[name] = policy(f" {origin(target)}")
            return asked
        return close(ctx, db, found, target)


@router.post("/logout/answer")
def answer_logout(ctx: Ctx, content: Body) -> Response:
    """The user said yes. The address of the application is checked again."""
    form = ctx.form(content)
    try:
        values = decode(form.get("logout", ""))
        target = read_target(values, read_logout(ctx, values)[0])
    except (ProtocolError, Untrusted) as error:
        return no_logout(ctx, error)
    with ctx.service.sessions.begin() as db:
        return close(ctx, db, ctx.signed_in(db), target)


def no_logout(ctx: Context, error: Exception) -> Response:
    """Section 4: after an error, the browser is sent nowhere."""
    if isinstance(error, WrongTarget):
        return page(ctx, "error.html", 400, message=str(error))
    return unreadable(ctx)


class WrongTarget(Untrusted):
    pass


def read_target(values: dict[str, str], client: Client | None) -> str:
    """Section 3: only an address that the application declared. It named itself, or its
    token did: without either, the user stays here."""
    target = values.get("post_logout_redirect_uri", "")
    if client is None and values.get("id_token_hint"):
        return ""
    allowed = client.post_logout_redirect_uris if client else frozenset()
    if target and not is_registered(target, allowed):
        raise WrongTarget("The application gave an address that it did not declare.")
    if target and (state := values.get("state")):
        return add_parameters(target, {"state": state})
    return target


def close(
    ctx: Context, db: Session, found: tuple[SignIn, Account] | None, target: str = ""
) -> Response:
    if found:
        end(ctx.service, db, found[0])
        ctx.service.record(db, "sign-out", found[1].id, address=ctx.address)
    response = redirect(target) if target else page(ctx, "signed-out.html")
    drop_cookie(response, SESSION)
    return response


def read_logout(
    ctx: Context, values: dict[str, str]
) -> tuple[Client | None, dict[str, Any] | None]:
    """The application, and what its ID token says. An expired one is accepted."""
    claims = None
    if hint := values.get("id_token_hint"):
        try:
            claims = ctx.keyring.get().read(hint, IDENTITY, 0, expired=True)
        except InvalidToken:
            # Signed by a key that is gone, or by nobody: it proves nothing. The user is
            # asked, and stays here.
            return None, None
    name = values.get("client_id") or (claims["aud"] if claims else "")
    if claims and claims["aud"] != name:
        raise Untrusted("client_id is not the one of id_token_hint")
    return ctx.service.settings.clients.get(name), claims
