# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""Functional tests of the sign-in: the ssr, the api and the real accounts."""

import base64
import json
import logging
import re
import secrets
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit

import httpx
import jwt
import pytest
from auth_world import ISSUER, ME
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from redis.asyncio import Redis

from vps_ssr.main import Settings, create_app
from vps_ssr.sign_in import sessions as limits
from vps_ssr.sign_in.sealing import digest

SITE = "https://site.test"
PAGE = {"Sec-Fetch-Site": "same-origin", "X-Vps-Page": "1"}
SESSION, STARTED = "__Host-vps-session", "__Host-vps-sign-in"
EVENT = "http://schemas.openid.net/event/backchannel-logout"


def changed(address: str, **values: str) -> str:
    parts = urlsplit(address)
    query = {**dict(parse_qsl(parts.query)), **values}
    return parts._replace(query=urlencode(query)).geturl()


def record_of(browser: Any) -> str:
    return f"vps-ssr:session:{digest(browser.cookies[SESSION])}"


def open_record(site: Any, browser: Any) -> dict[str, Any]:
    """What only the ssr can read."""
    sealer = site.app.state.desk.sessions.sealer()
    sealed = site.store.get(record_of(browser))
    content = sealer.open(sealed, "session", browser.cookies[SESSION])
    found: dict[str, Any] = json.loads(content)
    return found


def count_sessions(site: Any) -> int:
    return len(site.store.keys("vps-ssr:session:*"))


def with_cookie(site: Any, name: str, value: str) -> Any:
    browser = site.browser()
    browser.cookies.set(name, value, domain="site.test", path="/")
    return browser


# --- the way in ---


def test_without_the_sign_in_nothing_of_it_exists(web_dist: Path) -> None:
    app = create_app(Settings(web_dist, "https://api.test"))
    with TestClient(app, base_url=SITE, follow_redirects=False) as browser:
        page = browser.get("/", headers=PAGE)
        assert page.status_code == 200
        assert "signUp" not in page.text
        assert "set-cookie" not in page.headers
        for path in ("/sign-in", "/sign-in/back", "/sign-up", "/api/me"):
            assert browser.get(path, headers=PAGE).status_code == 404
        for path in ("/sign-out", "/sign-in/ended"):
            headers = {**PAGE, "Origin": SITE}
            assert browser.post(path, headers=headers).status_code == 404


def test_somebody_signs_in_and_the_api_knows_them(site: Any) -> None:
    browser = site.sign_in(back="/?tab=1")

    answer = site.me(browser)

    assert answer.status_code == 200, answer.text
    assert answer.json() == {"id": str(site.world.account().id), "roles": []}
    assert answer.headers["cache-control"] == "no-store"


def test_what_is_asked_of_the_accounts(site: Any) -> None:
    first, second = (urlsplit(site.begin(site.browser())) for _ in range(2))
    asked, again = parse_qs(first.query), parse_qs(second.query)

    assert first.path == "/authorize"
    assert asked["scope"] == ["openid roles"]
    assert asked["code_challenge_method"] == ["S256"]
    assert asked["redirect_uri"] == [f"{SITE}/sign-in/back"]
    for name in ("state", "nonce", "code_challenge"):
        assert len(asked[name][0]) == 43
        assert asked[name] != again[name]


def test_the_cookies(site: Any) -> None:
    browser = site.browser()
    started = browser.get("/sign-in", headers={"Sec-Fetch-Site": "none"})
    ended = browser.get(site.authorize(started.headers["location"]))

    first = started.headers["set-cookie"].lower()
    session = ended.headers.get_list("set-cookie")[-1].lower()
    for cookie in (first, session):
        assert "; path=/" in cookie
        assert "; secure" in cookie
        assert "; httponly" in cookie
        assert "domain" not in cookie
    assert "samesite=lax" in first
    assert "samesite=strict" in session
    assert len(browser.cookies[SESSION]) == 43
    # The one of the start is over.
    assert STARTED not in browser.cookies


def test_a_sign_in_that_started_is_only_in_the_browser(site: Any) -> None:
    for _ in range(20):
        site.begin(site.browser())

    assert site.store.dbsize() == 0
    assert site.accounts.requests == []


def test_what_started_cannot_be_read_in_its_cookie(site: Any) -> None:
    browser = site.browser()
    state = parse_qs(urlsplit(site.begin(browser)).query)["state"][0]
    sealed = bytes.fromhex(browser.cookies[STARTED])

    assert state.encode() not in sealed
    assert b"verifier" not in sealed


@pytest.mark.parametrize(
    "values",
    [
        {"state": "another"},
        {"state": ""},
        {"iss": "https://other.test"},
        {"iss": ""},
        {"code": ""},
        {"code": "a-false-one"},
    ],
    ids=["state", "no state", "issuer", "no issuer", "no code", "code"],
)
def test_an_answer_that_was_changed_is_refused(
    site: Any, values: dict[str, str]
) -> None:
    browser = site.browser()
    address = changed(site.authorize(site.begin(browser)), **values)

    answer = browser.get(address)

    assert answer.status_code == 400
    assert SESSION not in browser.cookies
    assert count_sessions(site) == 0
    # The code goes nowhere before the answer is known to be ours.
    assert ("/token" in site.accounts.paths()) == (values.get("code") == "a-false-one")


def test_two_states_are_not_one(site: Any) -> None:
    browser = site.browser()
    address = site.authorize(site.begin(browser))

    assert browser.get(f"{address}&state=another").status_code == 400


def test_the_answer_for_another_browser_is_refused(site: Any) -> None:
    """Login CSRF: somebody is made to sign in with the account of another."""
    address = site.authorize(site.begin(site.browser()))
    victim = site.browser()
    assert victim.get(address).status_code == 400

    # Not even when this browser started one of its own.
    site.begin(victim)
    assert victim.get(address).status_code == 400
    assert SESSION not in victim.cookies


def test_a_code_needs_the_verifier_of_its_start(site: Any) -> None:
    """PKCE: the code of another sign-in, with the right state, is refused by the accounts."""
    browser = site.browser()
    stolen = site.authorize(site.begin(site.browser()))
    code = dict(parse_qsl(urlsplit(stolen).query))["code"]
    address = changed(site.authorize(site.begin(browser)), code=code)

    assert browser.get(address).status_code == 400
    assert "/token" in site.accounts.paths()
    assert SESSION not in browser.cookies


def test_an_answer_works_once(site: Any) -> None:
    browser = site.browser()
    location = site.begin(browser)
    kept = browser.cookies[STARTED]
    address = site.authorize(location)
    assert browser.get(address).status_code == 303
    assert browser.get(address).status_code == 400

    # With its cookie too: the accounts know that the code was used.
    again = with_cookie(site, STARTED, kept)
    assert again.get(address).status_code == 400
    assert SESSION not in again.cookies


def test_a_sign_in_that_takes_too_long_is_over(site: Any) -> None:
    browser = site.browser()
    address = site.authorize(site.begin(browser))
    site.world.clock.advance(minutes=10)

    assert browser.get(address).status_code == 400
    assert "/token" not in site.accounts.paths()


def test_a_changed_cookie_starts_nothing(site: Any) -> None:
    browser = site.browser()
    address = site.authorize(site.begin(browser))
    sealed = bytearray(bytes.fromhex(browser.cookies[STARTED]))
    values = ["", "zz", "00", sealed[:-1].hex(), sealed[:40].hex()]
    sealed[-1] ^= 1
    for value in (*values, sealed.hex()):
        assert with_cookie(site, STARTED, value).get(address).status_code == 400
    assert "/token" not in site.accounts.paths()


class Signer:
    """Accounts whose key the test holds."""

    def __init__(self) -> None:
        self.key = rsa.generate_private_key(65537, 2048)
        self.other = rsa.generate_private_key(65537, 2048)

    def sign(self, claims: dict[str, Any], kind: str, change: str = "") -> str:
        now = int(time.time())
        whole = {
            "iss": ISSUER,
            "aud": "vps-ssr",
            "sub": "somebody",
            "sid": "a-session",
            "iat": now,
            "exp": now + 100,
            **claims,
        }
        whole = {name: value for name, value in whole.items() if value is not None}
        headers = {"kid": "ours", "typ": "at+jwt" if change == "type" else kind}
        if change == "none":
            return jwt.encode(whole, "", "none", headers)
        if change == "hs256":
            return jwt.encode(whole, "k" * 32, "HS256", headers)
        key = self.other if change == "key" else self.key
        return jwt.encode(whole, key, "RS256", headers)

    def answers(
        self, claims: dict[str, Any], change: str = ""
    ) -> Callable[[httpx.Request], httpx.Response]:
        public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key()))
        tokens = {
            "access_token": "access",
            "refresh_token": "refresh",
            "token_type": "Bearer",
            "expires_in": 300,
            "id_token": self.sign(claims, "JWT", change),
        }

        def answer(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/jwks.json":
                keys = [{**public, "kid": "ours", "use": "sig", "alg": "RS256"}]
                return httpx.Response(200, json={"keys": keys})
            return httpx.Response(200, json=tokens)

        return answer


@pytest.fixture(scope="module")
def signer() -> Signer:
    return Signer()


@pytest.mark.parametrize(
    "claims",
    [
        {"nonce": "another"},
        {"nonce": None},
        {"iss": "https://other.test"},
        {"aud": "another"},
        {"aud": ["vps-ssr", "another"]},
        {"exp": 1},
        {"sub": None},
        {"sid": None},
    ],
    ids=["nonce", "no nonce", "issuer", "audience", "two", "expired", "sub", "sid"],
)
def test_an_identity_for_something_else_is_refused(
    site: Any, claims: dict[str, Any], signer: Signer
) -> None:
    """The accounts answer something else, with a signature that is good."""
    browser = site.browser()
    address = site.begin(browser)
    nonce = parse_qs(urlsplit(address).query)["nonce"][0]
    back = site.authorize(address)
    site.accounts.instead = signer.answers({"nonce": nonce, **claims})

    assert browser.get(back).status_code == 400
    assert SESSION not in browser.cookies
    assert count_sessions(site) == 0
    # What was given is given back.
    assert site.accounts.paths()[-1] == "/revoke"


def test_the_same_answer_with_the_right_claims_is_accepted(
    site: Any, signer: Signer
) -> None:
    """Else the test above would prove nothing."""
    browser = site.browser()
    address = site.begin(browser)
    nonce = parse_qs(urlsplit(address).query)["nonce"][0]
    back = site.authorize(address)
    site.accounts.instead = signer.answers({"nonce": nonce})

    assert browser.get(back).status_code == 303


@pytest.mark.parametrize("change", ["type", "none", "key", "hs256"])
def test_an_identity_that_the_accounts_did_not_sign_is_refused(
    site: Any, signer: Signer, change: str
) -> None:
    browser = site.browser()
    address = site.begin(browser)
    nonce = parse_qs(urlsplit(address).query)["nonce"][0]
    back = site.authorize(address)
    site.accounts.instead = signer.answers({"nonce": nonce}, change)

    assert browser.get(back).status_code == 400
    assert SESSION not in browser.cookies


# --- session fixation ---


def test_each_sign_in_has_a_new_identifier(site: Any) -> None:
    person = site.world.signed_in()
    fixed = secrets.token_urlsafe(32)
    browser = with_cookie(site, SESSION, fixed)
    address = site.authorize(site.begin(browser), person)
    # The jar of the tests would keep both.
    browser.cookies.delete(SESSION)

    browser.get(address)
    first = browser.cookies[SESSION]
    assert first != fixed

    browser.get(site.authorize(site.begin(browser), person))
    assert browser.cookies[SESSION] != first
    # The one before is over, on the server too.
    assert count_sessions(site) == 1
    assert site.me(with_cookie(site, SESSION, first)).status_code == 401
    assert site.me(browser).status_code == 200


# --- where the browser goes back ---


@pytest.mark.parametrize(
    "back",
    [
        "//other.test",
        "///other.test",
        "/\\other.test",
        "\\\\other.test",
        "https://other.test/",
        "javascript:alert(1)",
        "other",
        "",
        "/\t/other.test",
        "/\r\nSet-Cookie: a=b",
        "/a\n",
        "/é",
        "/" + "a" * 600,
    ],
)
def test_only_a_path_of_this_site_is_kept(site: Any, back: str) -> None:
    browser = site.browser()
    address = site.authorize(site.begin(browser, back))

    assert browser.get(address).headers["location"] == "/"


def test_another_site_does_not_start_a_sign_in(site: Any) -> None:
    for path in ("/sign-in", "/sign-up"):
        for value in ("cross-site", "same-site"):
            answer = site.browser().get(path, headers={"Sec-Fetch-Site": value})
            assert answer.status_code == 403
            assert "set-cookie" not in answer.headers
        assert site.browser().get(path).status_code == 403


def test_an_account_is_opened_at_the_accounts(site: Any) -> None:
    answer = site.browser().get("/sign-up", headers={"Sec-Fetch-Site": "same-origin"})

    assert answer.status_code == 303
    assert answer.headers["location"] == f"{ISSUER}/sign-up"


# --- CSRF, from another name of the same domain ---


@pytest.mark.parametrize(
    "headers",
    [
        {"Sec-Fetch-Site": "same-site"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": ""},
        {"X-Vps-Page": ""},
        {"Origin": "https://other.site.test"},
        {"Origin": "http://site.test"},
        {"Origin": "https://site.test:444"},
        {"Origin": "https://SITE.test"},
        {"Origin": "null"},
    ],
)
def test_only_our_page_signs_out_and_asks(site: Any, headers: dict[str, str]) -> None:
    browser = site.sign_in()

    assert site.sign_out(browser, **headers).status_code == 403
    assert site.me(browser, **headers).status_code == 403
    assert site.me(browser).status_code == 200


def test_signing_out_needs_an_origin(site: Any) -> None:
    browser = site.sign_in()

    assert browser.post("/sign-out", headers=PAGE).status_code == 403
    assert browser.get("/sign-out", headers=PAGE).status_code == 405
    assert site.me(browser).status_code == 200


# --- the way to the api ---


def test_only_some_paths_go_to_the_api(site: Any) -> None:
    browser = site.sign_in()
    before = len(site.api.requests)
    for path in ("/api/admin", "/api/ready", "/api/docs", "/api/me/", "/api/me%2Fx"):
        assert browser.get(path, headers=PAGE).status_code in {307, 404}
    for method in ("POST", "PUT", "DELETE", "PATCH"):
        headers = {**PAGE, "Origin": SITE}
        assert browser.request(method, "/api/me", headers=headers).status_code == 405

    assert len(site.api.requests) == before


def test_the_api_only_receives_the_token(site: Any) -> None:
    browser = site.sign_in()
    sent = {
        "Authorization": "Bearer of-the-browser",
        "Cookie": f"{SESSION}={browser.cookies[SESSION]}; other=1",
        "X-Forwarded-For": "203.0.113.9",
        "Connection": "keep-alive, X-Other",
        "X-Other": "1",
    }

    assert browser.get("/api/me?a=b", headers={**PAGE, **sent}).status_code == 200

    asked = site.api.requests[-1]
    assert str(asked.url) == "https://api.test/api/me"
    assert set(asked.headers) == {
        *("host", "accept", "accept-encoding", "connection", "user-agent"),
        "authorization",
    }
    token = open_record(site, browser)["access_token"]
    assert asked.headers["authorization"] == f"Bearer {token}"


def test_the_public_routes_go_without_a_name(site: Any) -> None:
    browser = site.sign_in()
    for path in ("/api/version", "/api/health"):
        assert browser.get(path).status_code == 200
        assert "authorization" not in site.api.requests[-1].headers


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(302, headers={"Location": "https://other.test"}),
        httpx.Response(200, text="<script>"),
        httpx.Response(200, json="a" * 1024 * 1024),
    ],
    ids=["redirection", "page", "too large"],
)
def test_what_the_api_never_says_is_not_passed(
    site: Any, answer: httpx.Response
) -> None:
    browser = site.sign_in()
    site.api.instead = lambda _: answer

    assert site.me(browser).status_code == 503


# --- the end ---


def test_signing_out_ends_the_session_and_the_tokens(site: Any) -> None:
    browser = site.sign_in()
    identifier = browser.cookies[SESSION]
    token = open_record(site, browser)["access_token"]
    assert site.world.is_active(token)

    answer = site.sign_out(browser)

    assert answer.status_code == 200
    end = urlsplit(answer.json()["next"])
    assert f"{end.scheme}://{end.netloc}{end.path}" == f"{ISSUER}/logout"
    assert dict(parse_qsl(end.query)) == {
        "client_id": "vps-ssr",
        "post_logout_redirect_uri": f"{SITE}/",
    }
    assert SESSION not in browser.cookies
    assert count_sessions(site) == 0
    assert not site.world.is_active(token)
    assert site.me(with_cookie(site, SESSION, identifier)).status_code == 401


def test_the_accounts_accept_the_address_of_the_end(site: Any) -> None:
    """They ask first, then bring the person back to our page."""
    person = site.world.signed_in()
    address = urlsplit(site.sign_out(site.sign_in(person)).json()["next"])

    answer = person.submit("/logout/answer", f"{address.path}?{address.query}")

    assert answer.status_code == 303, answer.text
    assert answer.headers["location"] == f"{SITE}/"


def test_the_accounts_end_the_sessions_of_the_site(site: Any) -> None:
    person = site.world.signed_in()
    browsers = [site.sign_in(person), site.sign_in(person)]
    other = site.sign_in()

    person.submit("/logout/answer", "/logout")
    assert site.tell() >= 1

    assert count_sessions(site) == 1
    assert [site.me(one).status_code for one in browsers] == [401, 401]
    assert site.me(other).status_code == 200
    # They were received: they are not sent again.
    site.world.clock.advance(minutes=1)
    assert site.tell() == 0


@pytest.mark.parametrize("command", ["sign-out", "disable"])
def test_what_the_accounts_ended_opens_nothing_before_the_notice(
    site: Any, command: str
) -> None:
    """The api asks the accounts each time: the notice may be late."""
    browser = site.sign_in()
    site.world.admin(command, ME)

    assert site.me(browser).status_code == 401
    assert count_sessions(site) == 0


def test_a_disabled_account_gets_no_new_token(site: Any) -> None:
    browser = site.sign_in()
    site.world.admin("disable", ME)
    site.world.clock.advance(minutes=5)
    asked = len(site.api.requests)

    assert site.me(browser).status_code == 401
    assert count_sessions(site) == 0
    assert len(site.api.requests) == asked


def test_a_role_that_was_taken_away_counts_at_once(site: Any) -> None:
    browser = site.sign_in()
    site.world.admin("group", "create", "readers")
    site.world.admin("group", "give", "readers", "api", "reader")
    site.world.admin("group", "add", "readers", ME)
    assert site.me(browser).json()["roles"] == ["reader"]

    site.world.admin("group", "remove", "readers", ME)

    assert site.me(browser).json()["roles"] == []


def test_a_notice_works_once(site: Any, signer: Signer) -> None:
    site.accounts.instead = signer.answers({})
    claims = {"events": {EVENT: {}}, "jti": secrets.token_hex(8)}
    token = signer.sign(claims, "logout+jwt")

    def tell() -> int:
        answer = site.browser().post("/sign-in/ended", data={"logout_token": token})
        return int(answer.status_code)

    assert [tell(), tell()] == [200, 400]


@pytest.mark.parametrize(
    ("claims", "kind", "change"),
    [
        ({}, "JWT", ""),
        ({}, "at+jwt", ""),
        ({}, "logout+jwt", "none"),
        ({}, "logout+jwt", "key"),
        ({}, "logout+jwt", "hs256"),
        ({"iss": "https://other.test"}, "logout+jwt", ""),
        ({"aud": "another"}, "logout+jwt", ""),
        ({"exp": 1}, "logout+jwt", ""),
        ({"iat": None}, "logout+jwt", ""),
        ({"iat": 4102444800}, "logout+jwt", ""),
        ({"jti": None}, "logout+jwt", ""),
        ({"nonce": "a"}, "logout+jwt", ""),
        ({"events": None}, "logout+jwt", ""),
        ({"events": {"other": {}}}, "logout+jwt", ""),
        ({"events": EVENT}, "logout+jwt", ""),
    ],
)
def test_a_false_notice_ends_nothing(
    site: Any, signer: Signer, claims: dict[str, Any], kind: str, change: str
) -> None:
    """Each one names a session that exists."""
    opened = open_record(site, site.sign_in())
    provider = site.app.state.desk.provider
    # It read the keys of the real accounts.
    provider.keys_at = provider.tried_at = float("-inf")
    site.accounts.instead = signer.answers({})
    whole = {
        "events": {EVENT: {}},
        "jti": secrets.token_hex(8),
        "sub": opened["person"],
        "sid": opened["sid"],
    }

    def tell(token: str) -> int:
        answer = site.browser().post("/sign-in/ended", data={"logout_token": token})
        return int(answer.status_code)

    assert tell(signer.sign({**whole, **claims}, kind, change)) == 400
    assert count_sessions(site) == 1

    # The good one does end it.
    assert tell(signer.sign(whole, "logout+jwt")) == 200
    assert count_sessions(site) == 0


def test_a_notice_is_a_small_form(site: Any) -> None:
    browser = site.browser()
    form = {"Content-Type": "application/x-www-form-urlencoded"}

    def send(content: str, headers: dict[str, str]) -> int:
        answer = browser.post("/sign-in/ended", content=content, headers=headers)
        return int(answer.status_code)

    assert send("logout_token=a", {}) == 400
    assert send("other=a", form) == 400
    assert send("logout_token=a&logout_token=b", form) == 400
    assert send("logout_token=" + "a" * 20000, form) == 400
    assert site.accounts.requests == []


# --- time ---


def test_a_session_ends_without_a_visit(site: Any) -> None:
    browser = site.sign_in()
    for _ in range(2):
        site.world.clock.advance(minutes=59)
        assert site.me(browser).status_code == 200

    site.world.clock.advance(minutes=60)

    assert site.me(browser).status_code == 401
    assert count_sessions(site) == 0


def test_a_session_ends_after_twelve_hours_of_visits(site: Any) -> None:
    browser = site.sign_in()
    for _ in range(14):
        site.world.clock.advance(minutes=50)
        assert site.me(browser).status_code == 200
    # Eleven hours and forty minutes: twenty are left, whatever the visits.
    site.world.clock.advance(minutes=10)
    assert site.me(browser).status_code == 200
    site.world.clock.advance(minutes=10)

    assert site.me(browser).status_code == 401


def test_the_tokens_are_renewed_once_by_many_requests(site: Any) -> None:
    """The accounts end everything when a refresh token is used twice."""
    browser = site.sign_in()
    before = open_record(site, browser)
    site.world.clock.advance(minutes=5)
    site.accounts.requests.clear()

    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda _: site.me(browser).status_code, range(8)))

    assert answers == [200] * 8
    assert site.accounts.paths() == ["/token"]
    after = open_record(site, browser)
    for name in ("access_token", "refresh_token"):
        assert after[name] != before[name]
    site.world.clock.advance(minutes=5)
    assert site.me(browser).status_code == 200


def test_signing_out_during_a_renewal_wins(site: Any) -> None:
    browser = site.sign_in()
    site.world.clock.advance(minutes=5)
    real = site.accounts.inside

    class SignsOut(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            if request.url.path == "/token":
                site.store.delete(record_of(browser))
            answer: httpx.Response = await real.handle_async_request(request)
            return answer

    site.accounts.inside = SignsOut()

    assert site.me(browser).status_code == 401
    assert count_sessions(site) == 0
    assert site.accounts.paths()[-1] == "/revoke"


def test_a_refresh_token_is_not_sent_again_when_nobody_knows(site: Any) -> None:
    browser = site.sign_in()
    site.world.clock.advance(minutes=5)
    site.accounts.requests.clear()

    def cut(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("no answer", request=request)

    site.accounts.instead = cut

    assert site.me(browser).status_code == 401
    assert site.me(browser).status_code == 401
    assert site.accounts.paths() == ["/token"]
    assert count_sessions(site) == 0


def test_a_refresh_token_leaves_the_session_before_it_is_sent(site: Any) -> None:
    """This server may stop in the middle: the next one must not send it again."""
    browser = site.sign_in()
    site.world.clock.advance(minutes=5)
    kept: list[bytes] = []

    def stops(request: httpx.Request) -> httpx.Response:
        assert open_record(site, browser)["refresh_token"] is None
        kept.append(site.store.get(record_of(browser)))
        raise httpx.ReadTimeout("no answer", request=request)

    site.accounts.instead = stops
    assert site.me(browser).status_code == 401
    assert len(kept) == 1


# --- somebody who holds Redis ---


def test_redis_has_no_identifier_and_no_token(site: Any) -> None:
    browser = site.sign_in()
    opened = open_record(site, browser)

    names = site.store.keys("*")
    assert len(names) == 4
    everything = b" ".join(names) + site.store.get(record_of(browser))
    for name in names:
        if site.store.type(name) == b"zset":
            everything += b" ".join(site.store.zrange(name, 0, -1))
        elif site.store.type(name) == b"set":
            everything += b" ".join(site.store.smembers(name))

    for secret in (browser.cookies[SESSION], "access_token", *opened.values()):
        if isinstance(secret, str):
            assert secret.encode() not in everything
    assert all(name.startswith(b"vps-ssr:") for name in names)
    assert all(site.store.ttl(name) > 0 for name in names if name != b"vps-ssr:all")


def test_a_session_moved_to_another_identifier_opens_nothing(site: Any) -> None:
    victim, thief = site.sign_in(), site.sign_in()
    site.store.set(record_of(thief), site.store.get(record_of(victim)))

    assert site.me(thief).status_code == 401
    assert site.me(victim).status_code == 200


@pytest.mark.parametrize("place", [0, 20, 40, -1])
def test_a_changed_session_opens_nothing(site: Any, place: int) -> None:
    browser = site.sign_in()
    content = bytearray(site.store.get(record_of(browser)))
    content[place] ^= 1
    site.store.set(record_of(browser), bytes(content))

    assert site.me(browser).status_code == 401
    assert count_sessions(site) == 0


def test_a_session_that_is_put_back_is_over_with_its_time(site: Any) -> None:
    browser = site.sign_in()
    kept = site.store.get(record_of(browser))
    site.world.clock.advance(hours=2)
    site.store.set(record_of(browser), kept)

    assert site.me(browser).status_code == 401
    assert count_sessions(site) == 0


def test_a_key_is_replaced_without_ending_the_sessions(site: Any) -> None:
    browser = site.sign_in()
    file = site.settings.keys_file
    old, new = file.read_text(), base64.b64encode(secrets.token_bytes(32)).decode()

    file.write_text(f"{new}\n{old}")
    assert site.me(browser).status_code == 200
    # Written with the new one at the next renewal.
    site.world.clock.advance(minutes=5)
    assert site.me(browser).status_code == 200
    file.write_text(new)
    assert site.me(browser).status_code == 200

    file.write_text(base64.b64encode(secrets.token_bytes(32)).decode())
    assert site.me(browser).status_code == 401


# --- limits ---


def test_one_person_has_ten_sessions(site: Any) -> None:
    person = site.world.signed_in()
    browsers = []
    for _ in range(12):
        browsers.append(site.sign_in(person))
        site.world.clock.advance(seconds=0.1)

    found = [site.me(one).status_code for one in browsers]

    assert found == [401] * 2 + [200] * 10


def test_there_is_a_most(site: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(limits, "MOST", 1)
    first, second = site.sign_in(), site.browser()

    answer = second.get(site.authorize(site.begin(second)))

    assert answer.status_code == 503
    assert SESSION not in second.cookies
    assert site.me(first).status_code == 200
    # An ended one leaves its place.
    site.sign_out(first)
    site.sign_in()


# --- what is away ---


def away(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused", request=request)


def test_without_the_accounts_the_page_answers(site: Any) -> None:
    signed, browser = site.sign_in(), site.browser()
    back = site.authorize(site.begin(browser))
    site.accounts.instead = away

    assert browser.get("/").status_code == 200
    assert browser.get("/health").status_code == 200
    assert browser.get("/api/version").status_code == 200
    assert browser.get(back).status_code == 503
    assert SESSION not in browser.cookies
    # The session waits for them: its refresh token was not used.
    site.world.clock.advance(minutes=5)
    assert site.me(signed).status_code == 503
    site.accounts.instead = None
    assert site.me(signed).status_code == 200


def test_without_redis_the_page_answers(site: Any) -> None:
    signed, browser = site.sign_in(), site.browser()
    back = site.authorize(site.begin(browser))
    nothing = Redis(host="127.0.0.1", port=1, socket_connect_timeout=1)
    keys, clock = site.settings.keys_file, site.world.clock
    site.app.state.desk.sessions = limits.Sessions(nothing, keys, clock)

    assert browser.get("/").status_code == 200
    assert browser.get("/health").status_code == 200
    assert browser.get("/api/version").status_code == 200
    assert browser.get(back).status_code == 503
    assert site.me(signed).status_code == 503
    assert site.sign_out(signed).status_code == 503
    assert SESSION not in signed.cookies


def test_without_the_api_nothing_is_said(site: Any) -> None:
    browser = site.sign_in()
    site.api.instead = away

    assert site.me(browser).status_code == 503
    assert browser.get("/api/version").status_code == 503
    assert browser.get("/").status_code == 200


def test_without_its_secrets_the_page_answers(site: Any) -> None:
    signed, browser = site.sign_in(), site.browser()
    back = site.authorize(site.begin(browser))
    site.settings.secret_file.unlink()
    assert browser.get(back).status_code == 503

    site.settings.keys_file.unlink()
    headers = {"Sec-Fetch-Site": "same-origin"}
    assert browser.get("/sign-in", headers=headers).status_code == 503
    assert site.me(signed).status_code == 503
    assert browser.get("/").status_code == 200


# --- what leaves ---


def test_no_token_leaves(site: Any, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    browser = site.browser()
    answers = [browser.get("/sign-in", headers={"Sec-Fetch-Site": "none"})]
    back = site.authorize(answers[0].headers["location"])
    code = dict(parse_qsl(urlsplit(back).query))["code"]
    answers += [browser.get(back), browser.get("/"), site.me(browser)]
    identifier, opened = browser.cookies[SESSION], open_record(site, browser)
    answers += [site.sign_out(browser)]

    said = "".join(f"{one.text}{one.headers}" for one in answers)
    logged = "\n".join(record.getMessage() for record in caplog.records)
    for name in ("access_token", "refresh_token"):
        assert len(opened[name]) > 20
        assert opened[name] not in said + logged
    # Nor any other token of the accounts, such as the one that says who signed in.
    assert "eyJ" not in said + logged
    # The client of the tests writes the addresses that it calls: they are not ours.
    ours = [one for one in caplog.records if not one.name.startswith("httpx")]
    for secret in (code, identifier):
        assert secret not in "\n".join(record.getMessage() for record in ours)


def test_the_log_of_the_requests_has_no_question(site: Any) -> None:
    """uvicorn writes the address of each request: the one that ends a sign-in has a code."""
    logger = logging.getLogger("uvicorn.access")
    arguments = (
        "192.0.2.1:1",
        "GET",
        "/sign-in/back?code=a-secret&state=b",
        "1.1",
        303,
    )
    text = '%s - "%s %s HTTP/%s" %d'
    record = logger.makeRecord(logger.name, 20, "", 0, text, arguments, None)

    assert logger.filter(record)
    assert record.getMessage() == '192.0.2.1:1 - "GET /sign-in/back HTTP/1.1" 303'


def test_the_headers(site: Any) -> None:
    browser = site.sign_in()
    page = browser.get("/")

    assert page.headers["strict-transport-security"].startswith("max-age=")
    assert page.headers["referrer-policy"] == "same-origin"
    policy = page.headers["content-security-policy"]
    assert re.search(r"connect-src 'self'\s*$", policy)
    refused = browser.get("/sign-in/back")
    assert "default-src 'none'" in refused.headers["content-security-policy"]
    assert refused.headers["cache-control"] == "no-store"


def test_the_page_is_the_same_for_everybody(site: Any) -> None:
    assert site.sign_in().get("/").text == site.browser().get("/").text
