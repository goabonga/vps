# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The endpoints: a sign-in from the application and back, and what must be refused."""

import base64
import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from html import unescape
from typing import Any
from urllib.parse import urlencode, urlsplit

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
    WRITTEN,
    World,
    authorize,
    clients,
    request_in,
    returned,
)
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from vps_auth.models import Code, Consent, Grant, RefreshToken
from vps_auth.protocol.clients import digest
from vps_auth.web import pages


def claims_of(world: World, token: str, audience: str) -> dict[str, Any]:
    """As an application reads a token: with the published keys."""
    with world.browser() as browser:
        found = jwt.PyJWKSet.from_dict(browser.get("/jwks.json").json())
    key = found[jwt.get_unverified_header(token)["kid"]]
    options: Any = {"verify_exp": False, "verify_iat": False}
    return jwt.decode(token, key, ["RS256"], options, audience=audience, issuer=ISSUER)


def test_a_sign_in_goes_from_the_application_and_back(world: World) -> None:
    """OpenID Connect Core, 3.1."""
    browser = world.browser()

    asked = browser.get(authorize())
    page = asked.headers["location"]
    assert page.startswith("/sign-in?request=")
    entered = browser.submit("/sign-in", page, email=ME, password=PASSWORD)
    assert entered.headers["location"].startswith("/authorize?")
    found = returned(browser.get(entered.headers["location"]))
    assert (found["state"], found["iss"]) == ("the-state", ISSUER)
    answer = world.exchange(found["code"])

    assert answer.headers["cache-control"] == "no-store"
    tokens = answer.json()
    assert tokens["token_type"] == "Bearer"
    identity = claims_of(world, tokens["id_token"], "ours")
    assert (identity["nonce"], identity["amr"]) == ("the-nonce", ["pwd"])
    assert identity["sub"] == str(world.account().id)
    # They are on /userinfo, where they are the ones of now (OpenID Connect Core, 5.4).
    assert not {"email", "roles"} & set(identity)
    assert claims_of(world, tokens["access_token"], API)["client_id"] == "ours"
    header = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert browser.get("/userinfo", headers=header).json() == {
        "sub": identity["sub"],
        "email": ME,
        "email_verified": True,
        "roles": [],
    }


def test_an_error_never_goes_to_an_unknown_address(world: World) -> None:
    for changed in ({"redirect_uri": f"{OURS}/other"}, {"client_id": "unknown"}):
        answer = world.browser().get(authorize(**changed))
        assert answer.status_code == 400
        assert "location" not in answer.headers


def test_an_error_goes_back_with_the_state_and_the_issuer(world: World) -> None:
    found = returned(world.browser().get(authorize(response_type="token")))
    assert found["error"] == "unsupported_response_type"
    assert (found["state"], found["iss"]) == ("the-state", ISSUER)


def test_a_request_by_form_comes_back_with_the_cookies(world: World) -> None:
    browser = world.signed_in()
    query = urlsplit(authorize()).query
    answer = browser.post(
        "/authorize",
        content=query,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert answer.status_code == 303
    assert "code" in returned(browser.get(answer.headers["location"]))


def test_an_application_can_ask_without_a_page(world: World) -> None:
    """prompt=none (OpenID Connect Core, 3.1.2.6)."""
    found = returned(world.browser().get(authorize(prompt="none")))
    assert found["error"] == "login_required"
    browser = world.signed_in()
    assert "code" in returned(browser.get(authorize(prompt="none")))
    found = returned(browser.get(authorize("app", prompt="none")))
    assert found["error"] == "consent_required"


def test_a_new_sign_in_is_asked_once(world: World) -> None:
    browser = world.signed_in()
    before = claims_of(world, world.tokens(browser)["id_token"], "ours")
    world.clock.advance(minutes=30)
    for changed in ({"prompt": "login"}, {"max_age": "60"}):
        asked = browser.get(authorize(**changed))
        page = asked.headers["location"]
        assert page.startswith("/sign-in")
    entered = browser.submit("/sign-in", page, email=ME, password=PASSWORD)
    code = returned(browser.get(entered.headers["location"]))["code"]
    after = claims_of(world, world.exchange(code).json()["id_token"], "ours")
    assert after["auth_time"] - before["auth_time"] >= 1800
    assert after["sid"] == before["sid"]


def test_a_hint_for_somebody_else_asks_again(world: World) -> None:
    world.open_account("other@mail.test", PASSWORD)
    mine = world.tokens(world.signed_in())["id_token"]
    other = world.signed_in("other@mail.test")

    assert "code" in returned(world.signed_in().get(authorize(id_token_hint=mine)))
    assert "/sign-in" in other.get(authorize(id_token_hint=mine)).headers["location"]
    found = returned(other.get(authorize(id_token_hint="forged", prompt="none")))
    assert found["error"] == "login_required"


def test_somebody_else_than_the_one_who_was_asked(world: World) -> None:
    """id_token_hint: an error for the application, and never the code of another person."""
    world.open_account("other@mail.test", PASSWORD)
    mine = world.tokens(world.signed_in())["id_token"]
    for email, expected in (("other@mail.test", "login_required"), (ME, None)):
        browser = world.signed_in("other@mail.test")
        world.clock.advance(minutes=1)
        page = browser.get(authorize(id_token_hint=mine)).headers["location"]
        entered = browser.submit("/sign-in", page, email=email, password=PASSWORD)
        found = returned(browser.get(entered.headers["location"]))
        assert found.get("error") == expected
        assert ("code" in found) == (expected is None)


@pytest.mark.parametrize("wanted", [{"prompt": "login"}, {"max_age": "60"}])
def test_no_page_goes_around_a_new_sign_in(
    world: World, wanted: dict[str, str]
) -> None:
    """OpenID Connect Core, 3.1.2.1, when the pages are asked in another order."""
    browser = world.signed_in()
    world.clock.advance(minutes=30)
    asked = browser.get(authorize("app", **wanted)).headers["location"]
    carried = asked.partition("?")[2]
    first = authorize("app", **wanted).partition("?")[2]
    for request in (carried, urlencode({"request": first})):
        page = f"/consent?{request}"
        answer = browser.submit("/consent", page, answer="accept").headers["location"]
        assert answer.startswith("/authorize?")
        assert browser.get(answer).headers["location"].startswith("/sign-in?")
    # Once the person signed in, the same request goes on.
    entered = browser.submit("/sign-in", asked, email=ME, password=PASSWORD)
    page = browser.get(entered.headers["location"]).headers["location"]
    assert page.startswith("/consent?")
    assert "code" in returned(browser.submit("/consent", page, answer="accept"))


def test_the_user_accepts_another_application_once(world: World) -> None:
    browser = world.signed_in()
    asked = browser.get(authorize("app"))
    page = asked.headers["location"]
    assert page.startswith("/consent?")
    assert "Some application" in browser.get(page).text

    refused = browser.submit("/consent", page, answer="refuse")
    assert returned(refused)["error"] == "access_denied"
    accepted = browser.submit("/consent", page, answer="accept")
    assert accepted.headers["location"].startswith(f"{APP}/back?")
    assert world.exchange(returned(accepted)["code"], "app").status_code == 200
    assert "code" in returned(browser.get(authorize("app")))
    again = browser.get(authorize("app", prompt="consent"))
    assert again.headers["location"].startswith("/consent?")


def test_an_application_only_gets_the_scopes_that_it_asked(world: World) -> None:
    tokens = world.tokens(world.signed_in(), scope="openid")
    assert tokens["scope"] == "openid"
    assert "email" not in claims_of(world, tokens["id_token"], "ours")


@pytest.mark.parametrize(
    ("changed", "error"),
    [
        ({"code_verifier": ""}, "invalid_request"),
        ({"code_verifier": "w" * 43}, "invalid_grant"),
        ({"redirect_uri": ""}, "invalid_grant"),
        ({"redirect_uri": f"{OURS}/back/"}, "invalid_grant"),
        ({"code": "unknown"}, "invalid_grant"),
        ({"code": ""}, "invalid_request"),
        ({"grant_type": ""}, "invalid_request"),
        ({"grant_type": "password"}, "unsupported_grant_type"),
        ({"grant_type": "client_credentials"}, "unsupported_grant_type"),
        ({"grant_type": "implicit"}, "unsupported_grant_type"),
    ],
)
def test_a_code_needs_everything_it_was_given_with(
    world: World, changed: dict[str, str], error: str
) -> None:
    code = world.give_code(world.signed_in())
    answer = world.exchange(**{"code": code, **changed})
    assert (answer.status_code, answer.json()["error"]) == (400, error)
    # An error does not use the code.
    assert world.exchange(code).status_code == 200


def test_a_code_is_for_one_application(world: World) -> None:
    code = world.give_code(world.signed_in())
    answer = world.exchange(code, "app", redirect_uri=f"{OURS}/back")
    assert answer.json()["error"] == "invalid_grant"
    assert world.exchange(code).status_code == 200


def test_a_code_ends(world: World) -> None:
    code = world.give_code(world.signed_in())
    world.clock.advance(seconds=60)
    assert world.exchange(code).json()["error"] == "invalid_grant"


def test_a_code_used_again_ends_what_it_gave(world: World) -> None:
    """RFC 6749, 4.1.2 and 10.5."""
    code = world.give_code(world.signed_in())
    tokens = world.exchange(code).json()
    assert world.is_active(tokens["access_token"])

    assert world.exchange(code).json()["error"] == "invalid_grant"
    assert not world.is_active(tokens["access_token"])
    assert world.refresh(tokens["refresh_token"]).status_code == 400


def test_a_refresh_token_gives_the_next_one(world: World) -> None:
    first = world.tokens(world.signed_in())
    world.clock.advance(minutes=10)
    assert not world.is_active(first["access_token"])
    second = world.refresh(first["refresh_token"]).json()

    assert second["refresh_token"] != first["refresh_token"]
    assert world.is_active(second["access_token"])
    before = claims_of(world, first["id_token"], "ours")
    after = claims_of(world, second["id_token"], "ours")
    assert {before[n] == after[n] for n in ("sub", "aud", "auth_time", "sid")} == {True}
    assert "nonce" not in after


def test_a_refresh_token_used_again_ends_the_grant(world: World) -> None:
    """RFC 9700, 4.14.2: whoever comes second, both lose it."""
    first = world.tokens(world.signed_in())
    second = world.refresh(first["refresh_token"]).json()

    assert world.refresh(first["refresh_token"]).json()["error"] == "invalid_grant"
    assert world.refresh(second["refresh_token"]).status_code == 400
    assert not world.is_active(second["access_token"])


def test_a_refresh_token_is_for_one_application(world: World) -> None:
    tokens = world.tokens(world.signed_in())
    answer = world.refresh(tokens["refresh_token"], "app")
    assert answer.json()["error"] == "invalid_grant"
    assert world.refresh(tokens["refresh_token"]).status_code == 200


def test_a_refresh_token_never_gives_more(world: World) -> None:
    tokens = world.tokens(world.signed_in(), scope="openid email")
    more = world.refresh(tokens["refresh_token"], scope="openid email roles")
    assert more.json()["error"] == "invalid_scope"
    less = world.refresh(tokens["refresh_token"], scope="openid")
    assert less.json()["scope"] == "openid"


@pytest.mark.parametrize("kind", ["code", "refresh"])
def test_only_one_of_many_requests_at_the_same_time_wins(
    world: World, kind: str
) -> None:
    """On real connections to PostgreSQL. The others are reuses: they end the grant."""
    browser = world.signed_in()
    if kind == "code":
        given = world.give_code(browser)
    else:
        given = world.tokens(browser)["refresh_token"]
    use: Any = world.exchange if kind == "code" else world.refresh
    with ThreadPoolExecutor(12) as pool:
        answers = list(pool.map(lambda _: use(given), range(12)))

    won = [answer.json() for answer in answers if answer.status_code == 200]
    lost = [answer.json()["error"] for answer in answers if answer.status_code == 400]
    assert len(won) == 1
    assert lost == ["invalid_grant"] * 11
    assert not world.is_active(won[0]["access_token"])
    with world.service.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Grant)) == 0


def test_the_database_only_has_hashes(world: World) -> None:
    code = world.give_code(world.signed_in())
    tokens = world.exchange(code).json()
    with world.service.sessions() as db:
        assert db.scalars(select(Code.digest)).all() == [digest(code)]
        found = db.scalars(select(RefreshToken.digest)).all()
        assert found == [digest(tokens["refresh_token"])]


@pytest.mark.parametrize("path", ["/token", "/revoke", "/introspect"])
def test_a_client_must_prove_who_it_is(world: World, path: str) -> None:
    app = world.internal if path == "/introspect" else world.public
    with TestClient(app, base_url=ISSUER, headers=WRITTEN) as caller:
        for wrong in (None, ("ours", "wrong"), ("unknown", SECRETS["ours"])):
            answer = caller.post(path, data={"token": "a"}, auth=wrong)
            assert (answer.status_code, answer.json()["error"]) == (
                401,
                "invalid_client",
            )
            assert answer.headers["www-authenticate"].startswith("Basic")
        for header in (b"Basic \xe9", b"Basic a", b"Basic " + b"\xff" * 3):
            answer = caller.post(
                path, data={"token": "a"}, headers={"Authorization": header}
            )
            assert answer.status_code == 401


def test_a_secret_cannot_be_guessed(world: World) -> None:
    with TestClient(world.public, base_url=ISSUER, headers=WRITTEN) as caller:
        for _ in range(100):
            assert (
                caller.post("/token", data={"a": "b"}, auth=("ours", "a")).status_code
                == 401
            )
        assert (
            caller.post("/token", data={"a": "b"}, auth=("ours", "a")).status_code
            == 429
        )
    # The right one is still accepted: nobody can stop an application.
    assert world.call("/token").json()["error"] == "invalid_request"


def test_the_parameters_are_only_read_in_the_body(world: World) -> None:
    with TestClient(world.public, base_url=ISSUER, headers=WRITTEN) as caller:
        auth = ("ours", SECRETS["ours"])
        answer = caller.post("/token?grant_type=refresh_token", data={}, auth=auth)
        assert answer.json()["error"] == "invalid_request"
        answer = caller.post("/token", json={"grant_type": "a"}, auth=auth)
        assert answer.json()["error"] == "invalid_request"
        body = "grant_type=a&grant_type=b"
        kind = {"Content-Type": "application/x-www-form-urlencoded"}
        answer = caller.post("/token", content=body, headers=kind, auth=auth)
        assert "repeated" in answer.json()["error_description"]
        assert caller.post("/token", content="a" * 99999, auth=auth).status_code == 413


def test_either_token_can_be_revoked(world: World) -> None:
    """RFC 7009, 2.1."""
    browser = world.signed_in()
    for name in ("access_token", "refresh_token"):
        tokens = world.tokens(browser)
        assert world.call("/revoke", "app", token=tokens[name]).status_code == 200
        assert world.is_active(tokens["access_token"])
        assert world.call("/revoke", token=tokens[name]).status_code == 200
        assert not world.is_active(tokens["access_token"])
        assert world.refresh(tokens["refresh_token"]).status_code == 400
    assert world.call("/revoke", token="unknown").status_code == 200


def test_who_receives_a_token_learns_what_it_is(world: World) -> None:
    """RFC 7662, 2.2."""
    token = world.tokens(world.signed_in())["access_token"]
    found = world.call("/introspect", API, token=token).json()

    assert found["active"] is True
    assert (found["client_id"], found["iss"]) == ("ours", ISSUER)
    assert found["sub"] == str(world.account().id)
    assert found["roles"] == []


def test_a_caller_only_learns_about_its_own_tokens(world: World) -> None:
    token = world.tokens(world.signed_in())["access_token"]
    answer = world.call("/introspect", "app", token=token)
    assert answer.json() == {"active": False}


def test_only_access_tokens_are_active(world: World) -> None:
    tokens = world.tokens(world.signed_in())
    for name in ("id_token", "refresh_token"):
        assert not world.is_active(tokens[name])
    head, body, end = tokens["access_token"].split(".")
    changed = json.loads(base64.urlsafe_b64decode(body + "=="))
    changed["sub"] = "somebody else"
    text = base64.urlsafe_b64encode(json.dumps(changed).encode()).decode().rstrip("=")
    assert not world.is_active(f"{head}.{text}.{end}")
    none = base64.urlsafe_b64encode(b'{"alg":"none","typ":"at+jwt"}').decode()
    assert not world.is_active(f"{none.rstrip('=')}.{body}.")


@pytest.mark.parametrize(
    "how",
    [
        "sign out",
        "end the session",
        "end the others",
        "change the password",
        "delete the account",
        "disable",
        "sign-out",
        "delete",
        "let it end",
    ],
)
def test_a_token_is_refused_at_the_next_request(world: World, how: str) -> None:
    """The applications ask at each request: nothing is left after the session."""
    browser, other = world.signed_in(), world.signed_in()
    token = world.tokens(browser)["access_token"]
    refresh = world.tokens(browser)["refresh_token"]
    assert world.is_active(token)

    if how == "sign out":
        browser.submit("/account/sign-out", "/account")
    elif how == "end the session":
        page = other.get("/account").text
        session = page.partition('name="session" value="')[2].partition('"')[0]
        other.submit("/account/sessions", "/account", session=session)
    elif how == "end the others":
        other.submit("/account/sessions", "/account", session="others")
    elif how == "change the password":
        values = {"current": PASSWORD, "password": "another long sentence"}
        other.submit("/account/password", "/account", **values)
    elif how == "delete the account":
        other.submit("/account/delete", "/account", email=ME)
    elif how == "let it end":
        world.clock.advance(days=8)
    else:
        world.admin(how, ME)

    assert not world.is_active(token)
    assert world.refresh(refresh).json()["error"] == "invalid_grant"
    with world.browser() as anybody:
        header = {"Authorization": f"Bearer {token}"}
        assert anybody.get("/userinfo", headers=header).status_code == 401


def test_a_token_goes_in_its_header_only(world: World) -> None:
    """RFC 6750, 2 and 3."""
    token = world.tokens(world.signed_in())["access_token"]
    with world.browser() as browser:
        answer = browser.get(f"/userinfo?access_token={token}")
        assert answer.status_code == 401
        assert "error" not in answer.headers["www-authenticate"]
        answer = browser.get("/userinfo", headers={"Authorization": "Bearer wrong"})
        assert 'error="invalid_token"' in answer.headers["www-authenticate"]


def test_the_public_port_does_not_have_the_internal_endpoints(world: World) -> None:
    with world.browser() as browser:
        assert browser.post("/introspect").status_code in {404, 405}
        for path in ("/metrics", "/health", "/ready", "/docs", "/openapi.json"):
            assert browser.get(path).status_code == 404


def test_an_application_signs_out_its_user(world: World) -> None:
    """OpenID Connect RP-Initiated Logout, 2."""
    browser = world.signed_in()
    tokens = world.tokens(browser)
    world.clock.advance(hours=1)
    # The address must be the one of the application that has the token.
    wrong = browser.get(
        "/logout",
        params={
            "id_token_hint": tokens["id_token"],
            "post_logout_redirect_uri": f"{APP}/bye",
        },
    )
    assert wrong.status_code == 400
    answer = browser.get("/logout", params={"id_token_hint": tokens["id_token"]})
    assert "You are signed out" in answer.text
    assert "/sign-in" in browser.get("/account").headers["location"]


def test_the_user_goes_back_after_a_sign_out(world: World) -> None:
    browser = world.signed_in()
    page = browser.get(authorize("app")).headers["location"]
    code = returned(browser.submit("/consent", page, answer="accept"))["code"]
    values = {
        "id_token_hint": world.exchange(code, "app").json()["id_token"],
        "post_logout_redirect_uri": f"{APP}/bye",
        "state": "mine",
    }
    answer = browser.get("/logout", params=values)
    assert answer.headers["location"] == f"{APP}/bye?state=mine"
    other = {**values, "post_logout_redirect_uri": "https://evil.test"}
    assert browser.get("/logout", params=other).status_code == 400


def test_who_says_yes_goes_back_to_the_application(world: World) -> None:
    """RP-Initiated Logout, 2 and 3: without the token of this session, the user is asked."""
    values = {
        "client_id": "app",
        "post_logout_redirect_uri": f"{APP}/bye",
        "state": "b",
    }
    path = f"/logout?{urlencode(values)}"
    browser = world.signed_in()
    asked = browser.get(path)
    assert "Sign out?" in asked.text
    assert f"form-action 'self' {APP};" in asked.headers["content-security-policy"]
    answer = browser.submit("/logout/answer", path)
    assert answer.headers["location"] == f"{APP}/bye?state=b"
    assert browser.get("/account").status_code == 303


@pytest.mark.parametrize(
    "changed",
    [
        {"post_logout_redirect_uri": "https://evil.test/"},
        {"client_id": "ours"},
        {"client_id": ""},
        {"client_id": "unknown"},
    ],
)
def test_the_answer_leads_to_a_declared_address_only(
    world: World, changed: dict[str, str]
) -> None:
    values = {"client_id": "app", "post_logout_redirect_uri": f"{APP}/bye"}
    browser = world.signed_in()
    sent = urlencode({**values, **changed})
    answer = browser.submit("/logout/answer", "/logout", logout=sent)
    assert answer.status_code == 400
    assert "location" not in answer.headers
    assert browser.get("/account").status_code == 200
    # Nor does another site answer for the user.
    good = {"logout": urlencode(values), "csrf": "forged"}
    assert browser.send_form("/logout/answer", **good).status_code == 403
    assert browser.get("/account").status_code == 200


def test_another_site_cannot_sign_somebody_out(world: World) -> None:
    browser = world.signed_in()
    world.open_account("other@mail.test", PASSWORD)
    theirs = world.tokens(world.signed_in("other@mail.test"))["id_token"]
    for values in ({}, {"id_token_hint": theirs}):
        assert "Sign out?" in browser.get("/logout", params=values).text
    assert browser.get("/account").status_code == 200


def test_the_carried_request_leads_nowhere_else(world: World) -> None:
    """No open redirection by the pages."""
    for wrong in ("https://evil.test", "//evil.test", "client_id=ours", "a=%ff"):
        browser = world.browser()
        browser.get("/sign-in")
        answer = browser.submit(
            "/sign-in", "/sign-in", request=wrong, email=ME, password=PASSWORD
        )
        assert answer.headers["location"] == "/account"
    changed = request_in(world.browser().get(authorize())).replace(
        "ours.test", "evil.t"
    )
    browser = world.browser()
    answer = browser.submit(
        "/sign-in", "/sign-in", request=changed, email=ME, password=PASSWORD
    )
    assert answer.headers["location"] == "/account"


@pytest.mark.parametrize("hint", ["old", "forged"])
def test_a_hint_that_cannot_be_read_proves_nothing(world: World, hint: str) -> None:
    """The user can still sign out, by their own answer, and is sent nowhere."""
    browser = world.signed_in()
    token = world.tokens(browser)["id_token"]
    if hint == "old":
        world.admin("replace-keys")
        world.clock.advance(minutes=2)
    else:
        token = token[:-6] + "AAAAAA"
    path = f"/logout?id_token_hint={token}&post_logout_redirect_uri={APP}/bye"
    answer = browser.get(path)
    assert "Sign out?" in answer.text
    assert browser.get("/account").status_code == 200
    answer = browser.submit("/logout/answer", path)
    assert "You are signed out" in answer.text
    assert browser.get("/account").status_code == 303
    # Nobody is signed in: still no way to somewhere else.
    assert browser.get(path).status_code == 200


def test_only_the_header_brings_a_token(world: World) -> None:
    """RFC 6750, 2.1 is required, 2.2 is not. Both methods answer (Core, 5.3.1)."""
    browser = world.signed_in()
    token = world.tokens(browser)["access_token"]
    header = {"Authorization": f"Bearer {token}"}
    for method in ("GET", "POST"):
        answer = browser.request(method, "/userinfo", headers=header)
        assert answer.status_code == 200
        # Core, 5.3.2: a claim that is not there is left out, and is not an error.
        assert "name" not in answer.json()
    refused = browser.post("/userinfo", data={"access_token": token})
    assert refused.status_code == 401
    assert "error" not in refused.headers["www-authenticate"]


def test_the_provider_does_not_promise_a_name(world: World) -> None:
    found = world.browser().get("/.well-known/openid-configuration").json()
    assert "name" not in found["claims_supported"]
    assert "profile" not in found["scopes_supported"]
    assert found["claims_parameter_supported"] is False
    # Core, 3.1.2.1: a scope that is not known is ignored.
    asked = authorize(scope="openid profile")
    code = returned(world.signed_in().get(asked))["code"]
    assert world.exchange(code).json()["scope"] == "openid"


def test_the_consent_names_what_the_application_can_call(make_world: Any) -> None:
    more = replace(clients()["app"], audiences=(API, "ours"))
    world = make_world()
    world.open_account()
    world.admin("group", "create", "writers")
    world.admin("group", "give", "writers", API, "editor")
    world.admin("group", "add", "writers", ME)
    browser = world.signed_in()

    def shown(**changed: str) -> str:
        path = browser.get(authorize("app", **changed)).headers["location"]
        assert path.startswith("/consent?"), path
        found: str = browser.get(path).text
        browser.submit("/consent", path, answer="accept")
        return found

    without = shown(scope="openid")
    assert "<strong>The API</strong>, without your roles" in without
    assert "You then go to <strong>app.test</strong>" in without
    assert "The API</strong>, with the roles that you have there, now editor" in shown()
    old = world.tokens(browser, "app")

    # One more service: the person is asked again, and what was given before does not have it.
    world.service.settings.clients["app"] = more
    refreshed = world.refresh(old["refresh_token"], "app").json()["access_token"]
    assert world.call("/introspect", "ours", token=refreshed).json() == {
        "active": False
    }
    assert world.is_active(refreshed)
    assert "<strong>Ours</strong>" in shown()
    token = world.tokens(browser, "app")["access_token"]
    assert world.call("/introspect", "ours", token=token).json()["active"]


@pytest.mark.parametrize(
    ("address", "host"),
    [
        ("https://known.test@evil.test/back", "evil.test"),
        ("https://known.test:secret@evil.test:8443/", "evil.test:8443"),
        ("http://127.0.0.1:8000/back", "127.0.0.1:8000"),
    ],
)
def test_the_consent_shows_where_people_really_go(address: str, host: str) -> None:
    assert pages.host_of(address) == host


def test_a_consent_is_for_what_its_page_said(world: World) -> None:
    """A page that says less than an earlier one, for one more service, gives less."""
    browser = world.signed_in()

    def accept(scope: str) -> None:
        path = browser.get(authorize("app", scope=scope)).headers["location"]
        assert path.startswith("/consent?"), path
        browser.submit("/consent", path, answer="accept")

    def silent(scope: str) -> dict[str, str]:
        return returned(browser.get(authorize("app", scope=scope, prompt="none")))

    accept("openid roles")
    # For the same services, the second one is added to the first one.
    accept("openid email")
    assert "code" in silent("openid email roles")

    more = replace(clients()["app"], audiences=(API, "ours"))
    declared: Any = world.service.settings.clients
    declared["app"] = more
    accept("openid")
    assert "code" in silent("openid")
    assert silent("openid roles")["error"] == "consent_required"


def test_a_page_that_is_too_old_accepts_nothing(world: World) -> None:
    """The service starts again with one more service while somebody reads the page."""
    browser = world.signed_in()
    path = browser.get(authorize("app")).headers["location"]
    old = browser.get(path).text
    form = dict(re.findall(r'type="hidden" name="(\w+)" value="([^"]*)"', old))
    form = {name: unescape(value) for name, value in form.items()}
    declared: Any = world.service.settings.clients
    declared["app"] = replace(declared["app"], audiences=(API, "ours"))
    for changed in (form, {**form, "shown": ""}):
        again = browser.send_form("/consent", **changed, answer="accept")
        assert again.status_code == 409
        assert "has changed" in again.text and "<strong>Ours</strong>" in again.text
        with world.service.sessions() as db:
            assert not db.scalars(select(Consent)).all()
    # The scopes too. A refusal needs nothing.
    fewer = {**form, "request": form["request"].replace("+roles", "")}
    assert browser.send_form("/consent", **fewer, answer="accept").status_code == 409
    refused = browser.send_form("/consent", **form, answer="refuse")
    assert returned(refused)["error"] == "access_denied"
    assert "code" in returned(browser.submit("/consent", path, answer="accept"))


def test_a_service_can_read_what_the_application_knows(world: World) -> None:
    """The bearer of a token is not known at /userinfo (RFC 6750): the page says so."""
    world.admin("group", "create", "owners")
    world.admin("group", "give", "owners", "ours", "owner")
    world.admin("group", "add", "owners", ME)
    browser = world.signed_in()
    path = browser.get(authorize("app")).headers["location"]
    said = "Each of them can also read what Some application knows about you."
    assert said in browser.get(path).text

    received = world.tokens(browser, "ours")["access_token"]
    # What the API is told about the token is only its own.
    assert world.call("/introspect", API, token=received).json()["roles"] == []
    header = {"Authorization": f"Bearer {received}"}
    known = world.browser().get("/userinfo", headers=header).json()
    assert (known["email"], known["roles"]) == (ME, ["owner"])
