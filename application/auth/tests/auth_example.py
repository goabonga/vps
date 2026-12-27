# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""An application that uses the provider: a page with its server, and an API.

The browser only has the cookie of the page: the tokens stay on its server. The API asks the
provider about each token that it receives, and refuses when nobody answers.
"""

import secrets
from dataclasses import dataclass, field
from typing import Annotated, Any
from urllib.parse import parse_qs

import httpx
import joserfc.jwt
from authlib.integrations.httpx_client import OAuth2Client
from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from joserfc.jwk import KeySet

LOGOUT_EVENT = "http://schemas.openid.net/event/backchannel-logout"
# Shorter than what a person waits for: without an answer, the API refuses.
TIMEOUT = 2.0


def make_api(introspection: str, name: str, secret: str) -> FastAPI:
    """Every route that needs somebody takes `Somebody`."""
    app = FastAPI()
    provider = httpx.Client(auth=(name, secret), timeout=TIMEOUT)

    def check(
        bearer: Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())],
    ) -> dict[str, Any]:
        """Asks at each request, and keeps nothing: a sign-out counts at once."""
        try:
            answer = provider.post(introspection, data={"token": bearer.credentials})
            answer.raise_for_status()
            claims: dict[str, Any] = answer.json()
        except (httpx.HTTPError, ValueError) as error:
            # Not a check of the signature instead: it does not know who signed out.
            raise HTTPException(503, "the sign-in service does not answer") from error
        if claims.get("active") is not True or name not in claims.get("aud", []):
            headers = {"WWW-Authenticate": 'Bearer error="invalid_token"'}
            raise HTTPException(401, "the token is not valid", headers)
        return claims

    @app.get("/me")
    def me(somebody: Annotated[dict[str, Any], Depends(check)]) -> dict[str, Any]:
        return {"id": somebody["sub"], "roles": somebody["roles"]}

    @app.delete("/links")
    def remove(somebody: Annotated[dict[str, Any], Depends(check)]) -> dict[str, str]:
        """The roles are the ones of this API, and of now."""
        if "editor" not in somebody.get("roles", []):
            raise HTTPException(403, "this needs the role editor")
        return {"status": "removed"}

    return app


@dataclass
class Page:
    """The server of the page. Its sessions would be in Redis or PostgreSQL."""

    address: str
    issuer: str
    api: str
    name: str
    secret: str
    started: dict[str, dict[str, str]] = field(default_factory=dict)
    sessions: dict[str, dict[str, Any]] = field(default_factory=dict)

    def client(self, token: Any = None) -> Any:
        return OAuth2Client(
            self.name,
            self.secret,
            token=token,
            scope="openid email roles",
            redirect_uri=f"{self.address}/back",
            code_challenge_method="S256",
        )

    def read(self, token: str) -> dict[str, Any]:
        """The signature, the issuer and the audience. The caller checks the rest."""
        keys = KeySet.import_key_set(httpx.get(f"{self.issuer}/jwks.json").json())
        claims = joserfc.jwt.decode(token, keys, ["RS256"]).claims
        joserfc.jwt.JWTClaimsRegistry(
            iss={"essential": True, "value": self.issuer},
            aud={"essential": True, "value": self.name},
            exp={"essential": True},
        ).validate(claims)
        return claims

    def make(self) -> FastAPI:
        app = FastAPI()

        @app.get("/")
        def home(request: Request) -> HTMLResponse:
            session = self.sessions.get(request.cookies.get("session", ""))
            if session is None:
                return HTMLResponse('<a href="/enter">Sign in</a>')
            answer = httpx.get(
                f"{self.api}/me",
                headers={"Authorization": f"Bearer {session['access_token']}"},
            )
            return HTMLResponse(
                f"<p id=email>{session['email']}</p><p id=api>{answer.status_code}</p>"
                '<a href="/leave">Sign out</a>'
            )

        @app.get("/enter")
        def enter() -> RedirectResponse:
            started = {
                name: secrets.token_urlsafe(48) for name in ("verifier", "nonce")
            }
            url, state = self.client().create_authorization_url(
                f"{self.issuer}/authorize",
                code_verifier=started["verifier"],
                nonce=started["nonce"],
            )
            visit = secrets.token_urlsafe(32)
            self.started[visit] = {**started, "state": state}
            response = RedirectResponse(url, 303)
            response.set_cookie("visit", visit, httponly=True, samesite="lax")
            return response

        @app.get("/back")
        def back(request: Request) -> Response:
            started = self.started.pop(request.cookies.get("visit", ""), None)
            if started is None or request.query_params.get("iss") != self.issuer:
                raise HTTPException(400, "this sign-in did not start here")
            if request.query_params.get("state") != started["state"]:
                raise HTTPException(400, "this answer is for another sign-in")
            token = self.client().fetch_token(
                f"{self.issuer}/token",
                code=request.query_params.get("code", ""),
                code_verifier=started["verifier"],
            )
            claims = self.read(token["id_token"])
            if claims.get("nonce") != started["nonce"]:
                raise HTTPException(400, "this token is for another sign-in")
            identifier = secrets.token_urlsafe(32)
            # The ID token says who it is. What is known about them is asked, and is of now.
            header = {"Authorization": f"Bearer {token['access_token']}"}
            known = httpx.get(f"{self.issuer}/userinfo", headers=header).json()
            if known.get("sub") != claims["sub"]:
                raise HTTPException(400, "this answer is about somebody else")
            self.sessions[identifier] = {**token, **claims, **known}
            response = RedirectResponse("/", 303)
            response.set_cookie("session", identifier, httponly=True, samesite="lax")
            return response

        @app.get("/leave")
        def leave(request: Request) -> RedirectResponse:
            session = self.sessions.pop(request.cookies.get("session", ""), None)
            hint = f"id_token_hint={session['id_token']}&" if session else ""
            after = f"post_logout_redirect_uri={self.address}/"
            return RedirectResponse(
                f"{self.issuer}/logout?{hint}client_id={self.name}&{after}", 303
            )

        @app.post("/logout")
        def told(content: Annotated[bytes, Body()]) -> Response:
            """OpenID Connect Back-Channel Logout, 2.6."""
            claims = self.read(parse_qs(content.decode())["logout_token"][0])
            if LOGOUT_EVENT not in claims.get("events", {}) or "nonce" in claims:
                raise HTTPException(400, "this is not a logout token")
            for identifier, session in list(self.sessions.items()):
                if session["sid"] == claims["sid"]:
                    del self.sessions[identifier]
            return Response(status_code=200)

        return app
