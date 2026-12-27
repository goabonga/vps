# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The keys, the work without a request, the emails, the losses, and other libraries."""

import asyncio
import re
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
from fastapi.testclient import TestClient
from joserfc.jwk import KeySet
from sqlalchemy import delete, event, func, select, text, update
from sqlalchemy.exc import OperationalError

from vps_auth import accounts, admin, grants, sign_ins
from vps_auth.background import clean, tell
from vps_auth.keyring import LOCK, Keyring
from vps_auth.main import create
from vps_auth.models import (
    Account,
    Attempt,
    Event,
    Grant,
    LogoutNotice,
    SignIn,
    StoredKey,
    Throttle,
)
from vps_auth.protocol.clients import DEVICE_GRANT, digest
from vps_auth.protocol.tokens import LOGOUT_EVENT, SigningKey
from vps_auth.service import (
    BOUNDS,
    EVENTS,
    INTERNAL_CONNECTIONS,
    MAIL_TO,
    PUBLIC_CONNECTIONS,
    QUARTER,
    SECOND_FACTOR_AGAIN,
    Limit,
    Service,
    connect,
    lock,
)
from vps_auth.web import protocol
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
    assert "mail-delayed" in caplog.text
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
        "headers": [
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"x-forwarded-for", b"192.0.2.1"),
        ],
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


def test_a_line_that_is_held_does_not_keep_everybody_waiting(
    world: World, auth_database_url: str
) -> None:
    """The requests of one caller all wait for its count, each with a connection."""
    sessions = connect({"DATABASE_URL": auth_database_url}, PUBLIC_CONNECTIONS)
    service = replace(world.service, sessions=sessions)
    public = create(service, Keyring(service))
    bounded = replace(world, public=public, delivers=False)

    def ask(address: str) -> int:
        return int(bounded.browser(address).get("/link?token=wrong").status_code)

    assert ask("192.0.2.7") == 400
    with ThreadPoolExecutor(7) as pool, world.service.sessions() as holder:
        holder.execute(update(Throttle).values(count=Throttle.count))
        held = [pool.submit(ask, "192.0.2.7") for _ in range(6)]
        time.sleep(0.1)
        since = time.monotonic()
        assert ask("192.0.2.8") == 400
        assert time.monotonic() - since < 4
        assert {item.result() for item in held} == {503}
    assert ask("192.0.2.7") == 400


def test_the_cleaning_holds_no_count_while_it_makes_a_key(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    keyring = world.public.state.keyring
    keyring.get()
    world.browser().get("/link?token=wrong")
    world.clock.advance(days=89)
    made = []

    def generate() -> SigningKey:
        with world.service.sessions() as db:
            lines = select(Throttle.key).with_for_update(nowait=True)
            made.append(db.scalars(lines).all())
        return original()

    original = SigningKey.generate
    # The other connection of the test is wanted here: it stands for another request.
    with ThreadPoolExecutor(1) as pool:
        monkeypatch.setattr(
            SigningKey, "generate", lambda: pool.submit(generate).result()
        )
        clean(world.service, keyring)
    assert len(made) == 1
    with world.service.sessions() as db:
        assert not db.scalars(select(Throttle.key)).all()


def test_nothing_waits_for_ever_in_the_database(auth_database_url: str) -> None:
    sessions = connect({"DATABASE_URL": auth_database_url}, 1)
    with sessions() as db:
        for name, value in BOUNDS.items():
            assert db.scalar(text(f"SHOW {name}")) == value


@pytest.mark.parametrize("what", ["password", "code", "device"])
def test_a_try_that_cannot_be_counted_is_not_made(world: World, what: str) -> None:
    """Even the right one: else the limits would stop when the database is slow."""
    browser = world.signed_in()
    secret = world.add_totp(browser)
    world.clock.advance(minutes=1)
    asked = {"client_id": "tool", "scope": "openid"}
    shown = world.browser().post("/device_authorization", data=asked).json()
    entering = world.browser()
    entering.submit("/sign-in", email=ME, password=PASSWORD)
    # One wrong try of each, so that its count exists.
    fresh = world.browser()
    fresh.submit("/sign-in", email=ME, password="wrong")
    entering.submit("/second-factor", code="000000")
    browser.submit("/device", user_code="BCDF-BCDF")

    def attempt() -> int:
        if what == "password":
            answer = fresh.submit("/sign-in", email=ME, password=PASSWORD)
        elif what == "code":
            answer = entering.submit("/second-factor", code=world.code(secret))
        else:
            answer = browser.submit("/device", user_code=shown["user_code"])
        return int(answer.status_code)

    # This thread holds a connection.
    world.delivers = False
    with world.service.sessions() as holder:
        holder.execute(update(Throttle).values(count=Throttle.count))
        assert attempt() == 503
        assert fresh.get("/account").status_code == 303
        assert entering.get("/account").status_code == 303
    assert attempt() in {200, 303}


def test_what_is_done_does_not_fail_for_a_count(world: World) -> None:
    """A recovery is finished before the counts are started again."""
    world.browser().submit("/recover", email=ME)
    path = re.findall(r"/link\?token=\S+", world.mailbox.messages[-1][2])[0]
    known = digest(f"{SECOND_FACTOR_AGAIN.name}\n{world.account().id}")
    browser = world.browser()
    page = browser.get(path).text
    with world.service.sessions.begin() as db:
        db.add(Throttle(key=known, count=1, ends_at=world.service.now()))
    kept = [
        digest("\n".join([MAIL_TO.name, accounts.RECOVERY, ME])),
        known,
    ]
    csrf = re.findall(r'name="csrf" value="(\w+)"', page)[0]
    token = path.partition("=")[2]
    # This thread holds a connection.
    world.delivers = False
    with world.service.sessions() as holder:
        rows = select(Throttle).where(Throttle.key.in_(kept)).with_for_update()
        assert len(holder.scalars(rows).all()) == 2
        form = {"csrf": csrf, "token": token, "password": "another long sentence"}
        assert browser.send_form("/link", **form).status_code == 200
    entered = world.browser().submit(
        "/sign-in", email=ME, password="another long sentence"
    )
    assert entered.headers["location"] == "/account"


def test_many_counts_at_the_same_time_are_all_taken(
    world: World, auth_database_url: str
) -> None:
    """Who sends many requests does not make the ones of somebody else fail: only as many as
    connections wait for a line, for the time of a commit."""
    sessions = connect({"DATABASE_URL": auth_database_url}, PUBLIC_CONNECTIONS)
    service = replace(world.service, sessions=sessions)
    limit = Limit("test", 10_000, timedelta(hours=1))
    with ThreadPoolExecutor(40) as pool:
        tries = [pool.submit(service.throttle, limit, "one") for _ in range(400)]
        for item in tries:
            item.result()
    with sessions() as db:
        key = digest("test\none")
        assert db.scalar(select(Throttle.count).where(Throttle.key == key)) == 400


def test_a_change_of_key_that_stops_in_the_middle_changes_nothing(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    keyring = world.public.state.keyring
    before = published(world)

    def fail() -> SigningKey:
        raise RuntimeError("stopped")

    with monkeypatch.context() as patch:
        patch.setattr(SigningKey, "generate", fail)
        with pytest.raises(RuntimeError), world.service.sessions.begin() as db:
            keyring.replace(db)
        world.clock.advance(days=88)
        with pytest.raises(RuntimeError):
            clean(world.service, keyring)
    # Somebody else has the turn for too long.
    monkeypatch.setattr("vps_auth.service.TURN_LASTS", "100ms")
    with world.service.sessions() as holder:
        lock(holder, LOCK)
        with ThreadPoolExecutor(1) as pool, pytest.raises(OperationalError):
            pool.submit(clean, world.service, keyring).result()
    world.clock.advance(minutes=2)
    assert published(world) == before
    # The next turn does it.
    clean(world.service, keyring)
    world.clock.advance(minutes=2)
    assert len(published(world)) == 2


def spoil(world: World, table: Any, column: str, how: str) -> None:
    """What somebody who writes in the database, or a disk, can do to a sealed value."""
    with world.service.sessions.begin() as db:
        row = db.scalars(select(table)).first()
        sealed = getattr(row, column)
        moved = world.service.settings.vault.seal(b"a" * 20, "totp somebody else")
        changed = {
            "damaged": sealed[:-1] + bytes([sealed[-1] ^ 1]),
            "cut": sealed[:5],
            "moved": moved,
        }
        setattr(row, column, changed[how])


@pytest.mark.parametrize("how", ["damaged", "cut", "moved"])
def test_a_factor_that_cannot_be_read_is_never_passed_over(
    world: World, caplog: pytest.LogCaptureFixture, how: str
) -> None:
    secret = world.add_totp(world.signed_in())
    world.clock.advance(minutes=1)
    spoil(world, Account, "totp", how)
    before = EVENTS.labels("unreadable")._value.get()
    browser = world.browser()
    entered = browser.submit("/sign-in", email=ME, password=PASSWORD)
    assert entered.headers["location"] == "/second-factor"
    answer = browser.submit("/second-factor", code=world.code(secret))
    assert answer.status_code == 400
    assert browser.get("/account").status_code == 303
    assert '"event": "unreadable", "what": "totp"' in caplog.text
    assert EVENTS.labels("unreadable")._value.get() == before + 1
    # The codes that replace it still do.
    answer = browser.submit("/second-factor", code=world.codes[0])
    assert answer.headers["location"] == "/account"


def test_a_new_factor_that_cannot_be_read_is_made_again(world: World) -> None:
    browser = world.signed_in()
    shown = browser.get("/account/authenticator").text
    spoil(world, Attempt, "challenge", "damaged")
    csrf = shown.partition('name="csrf" value="')[2][:64]
    code = world.code(world.read_secret(shown))
    answer = browser.send_form("/account/authenticator", csrf=csrf, code=code)
    assert answer.headers["location"] == "/account/authenticator"
    assert world.account().totp is None


def test_without_a_key_that_can_be_read_no_token_is_worth_anything(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    browser = world.signed_in()
    token = world.tokens(browser)["access_token"]
    code = world.give_code(browser)
    spoil(world, StoredKey, "sealed", "damaged")
    world.clock.advance(minutes=2)
    assert world.browser().get("/jwks.json").status_code == 503
    assert world.call("/introspect", API, token=token).status_code == 503
    assert world.exchange(code).status_code == 503
    assert '"event": "unreadable", "what": "signing key"' in caplog.text
    # The command does not need the key that is lost.
    world.admin("replace-keys")
    world.clock.advance(minutes=2)
    assert world.is_active(world.tokens(browser)["access_token"])


def test_after_a_leak_one_command_ends_everything(world: World) -> None:
    world.open_account("friend@mail.test")
    browser, friend = world.signed_in(), world.signed_in("friend@mail.test")
    path = browser.get(authorize("app")).headers["location"]
    browser.submit("/consent", path, answer="accept")
    tokens = world.tokens(browser, "app")
    code = world.give_code(friend)
    form = {"name": "mine", "audience": API, "days": "7", "scope.read": "yes"}
    made = browser.submit("/account/tokens", **form).text
    personal = re.search(r"vps_pat_[\w-]+", made)
    assert personal, made
    world.browser().submit("/recover", email=ME)
    link = re.findall(r"/link\?token=\S+", world.mailbox.messages[-1][2])[0]
    invited = world.admin("invite", "new@mail.test").removeprefix(ISSUER)
    asked = {"client_id": "tool", "scope": "openid"}
    device = world.browser().post("/device_authorization", data=asked).json()
    waiting = world.browser()
    waiting.submit("/sign-in", email=ME, password="wrong")

    # What a command that stops in the middle leaves: everything.
    with pytest.MonkeyPatch.context() as patch, pytest.raises(RuntimeError):
        patch.setattr(Keyring, "replace", stop)
        world.admin("replace-keys", "--end-everything")
    assert world.is_active(personal[0]) and world.is_active(tokens["access_token"])

    world.admin("replace-keys", "--end-everything")
    for who in (browser, friend):
        assert who.get("/account").headers["location"].startswith("/sign-in")
    assert not world.is_active(tokens["access_token"])
    assert not world.is_active(personal[0])
    assert world.refresh(tokens["refresh_token"], "app").status_code == 400
    assert world.exchange(code).status_code == 400
    for path in (link, invited):
        assert world.browser().get(path).status_code == 400
    values = {"grant_type": DEVICE_GRANT, "device_code": device["device_code"]}
    assert world.call("/token", "tool", **values).status_code == 400
    with world.service.sessions() as db:
        for model in admin.GIVEN:
            assert db.scalar(select(func.count()).select_from(model)) == 0, model
        # The applications are told, and the log has it.
        assert db.scalars(select(LogoutNotice.client_id)).all() == ["app"]
        assert "everything-ended" in db.scalars(select(Event.kind)).all()
    # The accounts and their factors stay.
    world.clock.advance(minutes=2)
    assert world.is_active(world.tokens(world.signed_in())["access_token"])


def stop(*_: Any) -> None:
    raise RuntimeError("stopped")


def test_nothing_that_was_begun_survives_the_command(world: World) -> None:
    """A request that already has its account, and gives a token once the command is done."""
    browser = world.signed_in()
    with world.service.sessions.begin() as db, ThreadPoolExecutor(1) as pool:
        db.execute(select(Account.id).with_for_update())
        db.execute(update(SignIn).values(seen_at=SignIn.seen_at))
        ending = pool.submit(world.admin, "replace-keys", "--end-everything")
        time.sleep(0.3)
        assert not ending.done()
        db.rollback()
        ending.result()
    assert browser.get("/account").status_code == 303


@pytest.mark.parametrize("written", [None, "", "not an address", "192.0.2.1, "])
def test_a_request_without_the_address_of_who_calls_is_refused(
    world: World, caplog: pytest.LogCaptureFixture, written: str | None
) -> None:
    """The gateway writes it. When it does not, every limit would be wrong."""
    browser = world.browser()
    del browser.headers["X-Forwarded-For"]
    headers = {} if written is None else {"X-Forwarded-For": written}
    assert browser.get("/sign-in", headers=headers).status_code == 400
    assert '"event": "no-address"' in caplog.text
    # What the caller wrote before the address of the gateway changes nothing.
    headers = {"X-Forwarded-For": "not an address, 192.0.2.1"}
    assert browser.get("/sign-in", headers=headers).status_code == 200
    # The applications, on the other port, are not behind the gateway.
    assert TestClient(world.internal).get("/health").status_code == 200


def test_who_was_refused_is_refused_again_without_the_database(world: World) -> None:
    """The limits of one address. They count again a little later."""
    asked: list[str] = []
    world.delivers = False

    def ask_link() -> int:
        asked.clear()
        return int(world.browser().get("/link?token=wrong").status_code)

    engine = world.service.sessions.kw["bind"]
    event.listen(engine, "before_cursor_execute", lambda *a: asked.append(a[2]))
    first = [ask_link() for _ in range(60)]
    assert 429 not in first and asked
    assert ask_link() == 429 and asked
    assert ask_link() == 429 and asked == []
    world.clock.advance(seconds=11)
    assert ask_link() == 429 and asked
    world.clock.advance(hours=1)
    assert ask_link() == first[0]


def test_a_count_does_not_wait_for_the_disk(world: World) -> None:
    said: list[str] = []
    engine = world.service.sessions.kw["bind"]
    event.listen(engine, "before_cursor_execute", lambda *a: said.append(a[2]))
    world.call("/introspect", API, token="unknown")
    assert not any("synchronous_commit" in item for item in said)
    world.browser().get("/link?token=wrong")
    assert any("synchronous_commit = off" in item for item in said)


def test_tokens_that_are_worth_nothing_are_counted(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(protocol, "TOKEN_ADDRESS", Limit("token address", 3, QUARTER))
    good = world.tokens(world.signed_in())["access_token"]

    def ask(token: str) -> int:
        headers = {"Authorization": f"Bearer {token}"}
        status: int = world.browser().get("/userinfo", headers=headers).status_code
        return status

    assert [ask("false") for _ in range(4)] == [401, 401, 401, 429]
    # Whoever calls for everybody from the same address still has its answers.
    assert ask(good) == 200


def test_the_owner_of_the_service_chooses_the_limits(world: World) -> None:
    world.limit(emails_of_one_address=2)
    asked = [world.browser().submit("/recover", email=f"a{n}@mail.test") for n in "123"]
    assert [item.status_code for item in asked] == [200, 200, 429]
    assert asked[-1].headers["retry-after"] == "60"
