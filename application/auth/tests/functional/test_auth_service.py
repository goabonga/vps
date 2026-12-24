# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The keys, the work without a request, the emails, the losses, and other libraries."""

import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from itertools import count
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import joserfc.jwt
import jwt
import pytest
from auth_world import (
    API,
    APP,
    ISSUER,
    ME,
    OURS,
    PASSWORD,
    SECRETS,
    VERIFIER,
    World,
    authorize,
    returned,
)
from authlib.integrations.httpx_client import OAuth2Client
from joserfc.jwk import KeySet
from sqlalchemy import delete, func, select, text, update

from vps_auth import grants, sign_ins
from vps_auth.background import clean, tell
from vps_auth.keyring import Keyring
from vps_auth.main import create
from vps_auth.models import Grant, LogoutNotice, SignIn, StoredKey
from vps_auth.protocol.tokens import LOGOUT_EVENT
from vps_auth.service import (
    INTERNAL_CONNECTIONS,
    PUBLIC_CONNECTIONS,
    Service,
    connect,
)
from vps_bdd.engine import create_engine, create_sessions


def published(world: World) -> list[str]:
    with world.browser() as browser:
        return [key["kid"] for key in browser.get("/jwks.json").json()["keys"]]


def signer(world: World) -> str:
    token = world.tokens(world.signed_in())["access_token"]
    return str(jwt.get_unverified_header(token)["kid"])


def test_the_keys_change_and_overlap(world: World) -> None:
    keyring = world.public.state.keyring
    first = signer(world)
    assert published(world) == [first]

    def later(**parts: float) -> None:
        world.clock.advance(**parts)
        clean(world.service, keyring)
        world.clock.advance(minutes=1)

    later(days=88)
    # The next one is published before it signs.
    both = published(world)
    assert both[0] == first
    assert len(both) == 2
    assert signer(world) == first
    later(days=2)
    assert signer(world) == both[1]
    # What the first one signed is still accepted.
    assert published(world) == both
    later(days=7)
    assert published(world) == [both[1]]
    with world.service.sessions() as db:
        assert db.scalars(select(StoredKey.id)).all() == [both[1]]


def test_the_first_key_signs_at_once(world: World) -> None:
    """Even when the time goes on while it is made."""
    moments = count(world.clock.moment, 0.001)
    ticking = replace(world.service, clock=lambda: next(moments))
    assert Keyring(ticking).get().current.id


def test_the_private_keys_are_encrypted(world: World) -> None:
    keyring = world.public.state.keyring
    private = keyring.get().current.private.private_numbers()
    with world.service.sessions() as db:
        stored = db.scalars(select(StoredKey)).one()
    for number in (private.d, private.p, private.q):
        size = (number.bit_length() + 7) // 8
        assert number.to_bytes(size, "big") not in stored.sealed


def test_after_a_leak_every_token_is_refused(world: World) -> None:
    token = world.tokens(world.signed_in())["access_token"]
    world.admin("replace-keys")
    world.clock.advance(minutes=1)
    assert not world.is_active(token)
    assert signer(world) != jwt.get_unverified_header(token)["kid"]


def test_two_processes_make_one_key(world: World) -> None:
    keyrings = [Keyring(world.service) for _ in range(4)]
    threads = [threading.Thread(target=keyring.get) for keyring in keyrings]
    with world.service.sessions.begin() as db:
        db.execute(StoredKey.__table__.delete())  # type: ignore[attr-defined]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len({keyring.get().current.id for keyring in keyrings}) == 1


def app_session(world: World) -> tuple[Any, dict[str, Any]]:
    browser = world.signed_in()
    page = browser.get(authorize("app")).headers["location"]
    code = returned(browser.submit("/consent", page, answer="accept"))["code"]
    return browser, world.exchange(code, "app").json()


def test_the_applications_are_told_that_a_session_ended(world: World) -> None:
    """OpenID Connect Back-Channel Logout, 2.4 and 2.5."""
    browser, tokens = app_session(world)
    told: list[httpx.Request] = []
    answers = iter([503, 200])

    def answer(request: httpx.Request) -> httpx.Response:
        told.append(request)
        return httpx.Response(next(answers))

    keyring = world.public.state.keyring
    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        browser.submit("/account/sign-out", "/account")
        assert tell(world.service, keyring, client) == 1
        # It did not answer well: it is asked again, a little later.
        assert tell(world.service, keyring, client) == 0
        world.clock.advance(minutes=1)
        assert tell(world.service, keyring, client) == 1
        world.clock.advance(days=1)
        assert tell(world.service, keyring, client) == 0

    assert str(told[1].url) == f"{APP}/logout"
    token = parse_qs(told[1].content.decode())["logout_token"][0]
    claims = jwt.decode(token, options={"verify_signature": False})
    identity = jwt.decode(tokens["id_token"], options={"verify_signature": False})
    assert jwt.get_unverified_header(token)["typ"] == "logout+jwt"
    assert claims["events"] == {LOGOUT_EVENT: {}}
    assert (claims["sub"], claims["sid"]) == (identity["sub"], identity["sid"])
    assert (claims["aud"], "nonce" in claims) == ("app", False)


def test_an_application_that_never_answers_is_given_up(world: World) -> None:
    browser, _ = app_session(world)
    browser.submit("/account/sign-out", "/account")

    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no", request=request)

    keyring = world.public.state.keyring
    with httpx.Client(transport=httpx.MockTransport(fail)) as client:
        for _ in range(9):
            tell(world.service, keyring, client)
            world.clock.advance(days=2)
    with world.service.sessions() as db:
        assert db.scalar(select(func.count()).select_from(LogoutNotice)) == 0


def test_a_code_that_nobody_uses_is_removed(world: World) -> None:
    browser = world.signed_in()
    kept = world.tokens(browser)
    world.give_code(browser)
    world.clock.advance(minutes=2)
    clean(world.service, world.public.state.keyring)
    with world.service.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Grant)) == 1
    assert world.is_active(kept["access_token"])


def test_nothing_is_accepted_without_the_database(world: World) -> None:
    token = world.tokens(world.signed_in())["access_token"]
    closed = create_engine({"DATABASE_URL": "postgresql://a@127.0.0.1:1/a"})
    lost = Service(world.service.settings, create_sessions(closed))
    lost_keyring = world.public.state.keyring
    world.public = create(lost, lost_keyring)
    world.internal = create(lost, lost_keyring, internal=True)

    answer = world.call("/introspect", API, token=token)
    assert (answer.status_code, "active" in answer.json()) == (503, False)
    assert world.refresh("any").status_code == 503
    browser = world.browser()
    answer = browser.submit("/sign-in", email=ME, password=PASSWORD)
    assert answer.status_code == 503
    assert "__Host-session" not in answer.headers.get("set-cookie", "")


def test_an_independent_client_signs_somebody_in(world: World) -> None:
    """Authlib finds the endpoints, makes the request, and reads the tokens by itself."""
    browser = world.signed_in()
    found = browser.get("/.well-known/openid-configuration").json()

    def forward(request: httpx.Request) -> httpx.Response:
        with world.browser() as server:
            answer = server.request(
                request.method,
                str(request.url),
                content=request.read(),
                headers=dict(request.headers),
            )
        return httpx.Response(
            answer.status_code, headers=answer.headers, content=answer.content
        )

    client = OAuth2Client(
        "ours",
        SECRETS["ours"],
        scope="openid email",
        redirect_uri=f"{OURS}/back",
        code_challenge_method="S256",
        transport=httpx.MockTransport(forward),
    )
    url, state = client.create_authorization_url(
        found["authorization_endpoint"], code_verifier=VERIFIER, nonce="n"
    )
    location = browser.get(url).headers["location"]
    token = client.fetch_token(
        found["token_endpoint"],
        authorization_response=location,
        code_verifier=VERIFIER,
        state=state,
    )
    keys = KeySet.import_key_set(browser.get(found["jwks_uri"]).json())
    claims = joserfc.jwt.decode(token["id_token"], keys, ["RS256"]).claims
    rules = joserfc.jwt.JWTClaimsRegistry(
        now=int(world.clock.moment),
        iss={"essential": True, "value": ISSUER},
        aud={"essential": True, "value": "ours"},
        nonce={"essential": True, "value": "n"},
    )
    rules.validate(claims)
    assert client.get(found["userinfo_endpoint"]).json()["sub"] == claims["sub"]
    renewed = client.refresh_token(found["token_endpoint"])
    assert renewed["access_token"] != token["access_token"]
    revoked: Any = client.revoke_token(found["revocation_endpoint"])
    assert revoked.status_code == 200
    assert urlsplit(location).netloc == "ours.test"


def test_an_email_that_fails_changes_nothing(world: World, caplog: Any) -> None:
    def fail(*_: str) -> None:
        raise OSError("somebody@mail.test cannot be reached")

    object.__setattr__(world.mailbox, "send", fail)
    assert world.browser().submit("/recover", email=ME).status_code == 200
    assert "mail-failed" in caplog.text
    assert "somebody@" not in caplog.text


def test_no_request_waits_for_a_second_connection(
    world: World, auth_database_url: str
) -> None:
    """Else some requests at the same time hold every connection, and wait for each other."""
    engine = create_engine({"DATABASE_URL": auth_database_url}, connections=1)
    service = replace(world.service, sessions=create_sessions(engine))
    keyring = Keyring(service)
    alone = replace(
        world,
        service=service,
        public=create(service, keyring),
        internal=create(service, keyring, internal=True),
    )
    browser = alone.signed_in()
    tokens = alone.tokens(browser)
    header = {"Authorization": f"Bearer {tokens['access_token']}"}

    def forget_the_keys() -> None:
        keyring.issuer = None

    forget_the_keys()
    hint = authorize("ours", id_token_hint=tokens["id_token"])
    assert "code" in returned(browser.get(hint))
    forget_the_keys()
    assert alone.is_active(tokens["access_token"])
    forget_the_keys()
    assert browser.get("/userinfo", headers=header).status_code == 200
    forget_the_keys()
    assert alone.refresh(tokens["refresh_token"]).status_code == 200
    forget_the_keys()
    assert (
        "signed out" in browser.get(f"/logout?id_token_hint={tokens['id_token']}").text
    )
    engine.dispose()


def test_the_two_ports_share_no_connection(auth_database_url: str) -> None:
    environment = {"DATABASE_URL": auth_database_url}
    pages = connect(environment, PUBLIC_CONNECTIONS)
    applications = connect(environment, INTERNAL_CONNECTIONS)
    held = [pages() for _ in range(PUBLIC_CONNECTIONS)]
    for db in held:
        db.execute(text("SELECT 1"))
    with applications() as db:
        assert db.scalar(text("SELECT 1")) == 1
    for db in held:
        db.close()


def test_a_refresh_and_a_sign_out_wait_for_each_other(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In the same order: else PostgreSQL ends one of them, and the user stays signed in."""
    browser = world.signed_in()
    tokens = world.tokens(browser)
    look = sign_ins.alive
    inside, going = threading.Event(), threading.Event()

    def slowly(*arguments: Any) -> Any:
        inside.set()
        going.wait(20)
        return look(*arguments)

    monkeypatch.setattr(grants, "alive", slowly)
    with ThreadPoolExecutor(2) as pool:
        refreshed = pool.submit(world.refresh, tokens["refresh_token"])
        assert inside.wait(20)
        path = f"/logout?id_token_hint={tokens['id_token']}"
        left = pool.submit(browser.get, path)
        time.sleep(0.3)
        going.set()
        assert refreshed.result().status_code == 200
        assert left.result().status_code == 200
    assert browser.get("/account").status_code == 303
    assert not world.is_active(refreshed.result().json()["access_token"])


def test_a_session_that_ends_during_a_check_gives_no_error(world: World) -> None:
    token = world.tokens(world.signed_in())["access_token"]
    # The date of the last visit must be written again.
    world.clock.advance(minutes=4)
    world.clock.advance(seconds=59)
    with world.service.sessions.begin() as db:
        db.execute(update(SignIn).values(seen_at=SignIn.seen_at - timedelta(hours=1)))
    db = world.service.sessions()
    db.execute(delete(SignIn))
    with ThreadPoolExecutor(1) as pool:
        asked = pool.submit(world.is_active, token)
        time.sleep(0.3)
        db.commit()
        asked.result()
    db.close()
    assert not world.is_active(token)


@pytest.mark.parametrize("why", ["taken back", "reused"])
def test_an_application_is_told_when_it_loses_its_tokens(
    world: World, why: str
) -> None:
    """Else its own session goes on, and a later sign-out would not know it any more."""
    browser, tokens = app_session(world)
    if why == "taken back":
        browser.submit("/account/applications/remove", "/account", client="app")
    else:
        world.refresh(tokens["refresh_token"], "app")
        world.refresh(tokens["refresh_token"], "app")
    with world.service.sessions() as db:
        assert db.scalars(select(LogoutNotice.client_id)).all() == ["app"]
    assert not world.is_active(tokens["access_token"])


@pytest.mark.parametrize("path", ["/account/", "/link/?token=a", "/sign-in/"])
def test_an_address_that_is_almost_right_leads_nowhere(world: World, path: str) -> None:
    answer = world.browser().get(path, headers={"Host": "other.test"})
    assert answer.status_code == 404
    assert "location" not in answer.headers


def test_a_body_that_does_not_come_is_not_waited_for(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("vps_auth.web.context.BODY_LASTS", 0.05)
    scope: dict[str, Any] = {
        "type": "http",
        "method": "POST",
        "path": "/token",
        "query_string": b"",
        "headers": [(b"content-type", b"application/x-www-form-urlencoded")],
        "client": ("192.0.2.1", 1),
        "server": ("auth.test", 443),
        "scheme": "https",
        "http_version": "1.1",
    }

    async def never() -> dict[str, Any]:
        await asyncio.sleep(60)
        raise AssertionError("it was waited for")

    async def gone() -> dict[str, Any]:
        return {"type": "http.disconnect"}

    async def call(receive: Any) -> list[int]:
        answered: list[int] = []

        async def send(message: Any) -> None:
            if message["type"] == "http.response.start":
                answered.append(message["status"])

        await world.public(dict(scope), receive, send)
        return answered

    assert asyncio.run(call(never)) == [408]
    # Who left reads no answer, and it is not an error of the service.
    assert asyncio.run(call(gone)) in ([], [400])


@pytest.mark.parametrize("end", ["sign-out", "take back"])
def test_an_application_that_gave_its_tokens_back_is_told_too(
    world: World, end: str
) -> None:
    """Back-Channel Logout, 2.3: it may have a session of its own, without tokens."""
    browser, tokens = app_session(world)
    world.call("/revoke", "app", token=tokens["refresh_token"])
    query = select(LogoutNotice.client_id)
    with world.service.sessions() as db:
        assert not db.scalars(query).all()
        assert db.scalars(select(SignIn)).one()
    assert browser.get("/account").status_code == 200
    if end == "sign-out":
        browser.submit("/account/sign-out", "/account")
    else:
        browser.submit("/account/applications/remove", "/account", client="app")
    with world.service.sessions() as db:
        assert db.scalars(query).all() == ["app"]
