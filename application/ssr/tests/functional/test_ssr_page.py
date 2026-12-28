# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""Functional tests of the sign-in on our page, with the real accounts."""

import asyncio
import json
import logging
import re
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
from auth_world import ME, PASSWORD
from fastapi.testclient import TestClient

from vps_ssr.main import Settings, create_app
from vps_ssr.sign_in import page
from vps_ssr.sign_in.settings import SignInSettings

SITE = "https://site.test"
HOME = "203.0.113.30"
OURS = {
    "Sec-Fetch-Site": "same-origin",
    "X-Vps-Page": "1",
    "Origin": SITE,
    "X-Forwarded-For": HOME,
}
SESSION, STEP = "__Host-vps-session", "__Host-vps-step"
KNOWN, HERE = "__Host-vps-known", "__Host-vps-here"


def send(browser: Any, path: str, content: Any, **headers: str) -> Any:
    return browser.post(path, json=content, headers={**OURS, **headers})


def password(browser: Any, typed: str = PASSWORD, email: str = ME, **more: str) -> Any:
    values = {"email": email, "password": typed}
    return send(browser, "/sign-in/password", values, **more)


def result(answer: Any) -> tuple[int, str]:
    return answer.status_code, answer.json()["result"]


def asked(site: Any, path: str = "/authorize-challenge") -> list[dict[str, str]]:
    """What went to the accounts there."""
    return [
        {name: values[0] for name, values in parse_qs(one.content.decode()).items()}
        for one in site.accounts.requests
        if one.url.path == path
    ]


def add_totp(site: Any) -> bytes:
    """Before: the code that adds it is not taken twice, and the tokens have the real time."""
    site.world.clock.advance(minutes=-2)
    secret: bytes = site.world.add_totp(site.world.signed_in())
    site.world.clock.advance(minutes=2)
    return secret


def test_somebody_signs_in_on_the_page(site: Any) -> None:
    browser = site.browser()
    answer = password(browser)
    assert (answer.status_code, answer.json()) == (200, {"result": "done"})
    assert answer.headers["cache-control"] == "no-store"
    assert site.me(browser).json()["id"] == str(site.world.account().id)
    for cookie in answer.headers.get_list("set-cookie"):
        text = cookie.lower()
        if "max-age=0" in text:
            continue
        assert text.startswith("__host-")
        for part in ("; httponly", "; secure", "; path=/", "samesite=strict"):
            assert part in text
        assert "domain" not in text


def test_the_accounts_know_who_types(site: Any) -> None:
    browser = site.browser()
    # What comes before the last address was written by the caller.
    both = {"X-Forwarded-For": f"192.0.2.1, {HOME}", "User-Agent": "Firefox/1 Linux"}
    password(browser, **both)
    (sent,) = asked(site)
    assert sent["client_address"] == HOME
    assert sent["user_agent"] == "Firefox/1 Linux"
    assert "client_secret" not in sent
    (exchanged,) = asked(site, "/token")
    assert "redirect_uri" not in exchanged


def test_without_an_address_nobody_signs_in(site: Any) -> None:
    for wrong in ("", "unknown", f"{HOME}, somebody"):
        answer = password(site.browser(), **{"X-Forwarded-For": wrong})
        assert answer.status_code == 503
    assert site.accounts.requests == []


def test_a_wrong_password_opens_nothing(site: Any) -> None:
    browser = site.browser()
    answers = [
        password(browser, "wrong"),
        password(browser, email="nobody@mail.test"),
        password(browser, ""),
        password(browser, "a\0b"),
        password(browser, "\ud800") if False else password(browser, "b"),
    ]
    assert {(a.status_code, a.text) for a in answers} == {(400, '{"result":"refused"}')}
    assert SESSION not in browser.cookies


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"[]",
        b"{",
        b'{"email": "a@b.test"}',
        b'{"email": "a@b.test", "password": 1}',
        b'{"email": "a@b.test", "password": "\\ud800"}',
        b'{"email": "a@b.test", "password": "' + b"a" * 1001 + b'"}',
        b'{"email": "a@b.test", "password": "' + b"a" * 9000 + b'"}',
        b"[" * 8000,
    ],
)
def test_what_cannot_be_read_goes_nowhere(site: Any, content: bytes) -> None:
    headers = {**OURS, "Content-Type": "application/json"}
    answer = site.browser().post("/sign-in/password", content=content, headers=headers)
    assert (answer.status_code, answer.text) == (400, '{"result":"refused"}')
    assert site.accounts.requests == []


def test_a_form_is_not_read(site: Any) -> None:
    values = {"email": ME, "password": PASSWORD}
    answer = site.browser().post("/sign-in/password", data=values, headers=OURS)
    assert result(answer) == (400, "refused")


@pytest.mark.parametrize("path", ["/sign-in/password", "/sign-in/code"])
@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://other.test"},
        {"Origin": "https://www.site.test"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "same-site"},
        {"X-Vps-Page": ""},
    ],
)
def test_only_our_page_brings_a_password(
    site: Any, path: str, headers: dict[str, str]
) -> None:
    """Else another site signs somebody in with an account that is not theirs."""
    values = {"email": ME, "password": PASSWORD, "code": "1"}
    answer = send(site.browser(), path, values, **headers)
    assert answer.status_code == 403
    assert site.accounts.requests == []


def test_a_second_factor_is_the_next_step(site: Any) -> None:
    secret = add_totp(site)
    browser = site.browser()
    first = password(browser)
    assert first.json() == {
        "result": "code",
        "factors": ["authenticator", "recovery-code"],
    }
    assert SESSION not in browser.cookies

    assert result(send(browser, "/sign-in/code", {"code": "000000"}))[1] == "refused"
    code = {"code": site.world.code(secret)}
    assert result(send(browser, "/sign-in/code", code)) == (200, "done")
    assert STEP not in browser.cookies
    assert site.me(browser).status_code == 200


def test_a_step_that_did_not_begin_here_is_over(site: Any) -> None:
    secret = add_totp(site)
    browser = site.browser()
    code = {"code": site.world.code(secret)}
    assert result(send(browser, "/sign-in/code", code)) == (400, "over")
    password(browser)
    kept = browser.cookies[STEP]
    for wrong in (kept[:-2], "zz", kept[:-2] + "00"):
        other = site.browser()
        other.cookies.set(STEP, wrong, domain="site.test", path="/")
        assert result(send(other, "/sign-in/code", code)) == (400, "over")
    site.world.clock.advance(minutes=10)
    code = {"code": site.world.code(secret)}
    assert result(send(browser, "/sign-in/code", code)) == (400, "over")


def test_what_the_page_cannot_do_is_for_the_accounts(site: Any) -> None:
    """An administrator without a second factor adds one there."""
    site.world.open_account("boss@mail.test", PASSWORD, "--administrator")
    browser = site.browser()
    assert result(password(browser, email="boss@mail.test")) == (200, "accounts")
    assert SESSION not in browser.cookies


def test_the_limits_are_for_each_person(site: Any) -> None:
    for _ in range(10):
        assert password(site.browser(), "wrong").status_code == 400
    refused = password(site.browser())
    assert result(refused) == (429, "too-many")
    assert refused.headers["retry-after"]
    other = {"X-Forwarded-For": "203.0.113.31"}
    assert password(site.browser(), **other).status_code == 200


def test_a_browser_is_known_the_second_time(site: Any) -> None:
    browser = site.browser()
    password(browser)
    site.world.deliver()
    count = len(site.world.mailbox.messages)
    site.sign_out(browser)
    assert KNOWN in browser.cookies
    password(browser)
    site.world.deliver()
    assert len(site.world.mailbox.messages) == count
    # Neither the page nor who finds the cookie reads what the accounts wrote.
    assert asked(site)[-1]["known_browser"].split(".")[0].encode() not in bytes.fromhex(
        browser.cookies[KNOWN]
    )


def test_signing_out_leaves_nothing_at_the_accounts(site: Any) -> None:
    browser = site.browser()
    password(browser)
    answer = site.sign_out(browser)
    assert answer.json() == {"next": ""}
    assert HERE not in browser.cookies
    assert site.accounts.paths()[-1] == "/revoke"
    assert site.me(browser).status_code == 401
    # The way by the accounts still ends their session too.
    assert "/logout" in site.sign_out(site.sign_in()).json()["next"]


def test_a_new_sign_in_ends_the_one_before(site: Any) -> None:
    browser = site.browser()
    password(browser)
    first = browser.cookies[SESSION]
    password(browser)
    assert browser.cookies[SESSION] != first
    old = site.browser()
    old.cookies.set(SESSION, first, domain="site.test", path="/")
    assert site.me(old).status_code == 401
    assert len(site.store.keys("vps-ssr:session:*")) == 1


def test_the_accounts_end_a_session_of_the_page(site: Any) -> None:
    browser = site.browser()
    password(browser)
    site.world.admin("sign-out", ME)
    site.tell()
    assert site.me(browser).status_code == 401


def test_the_password_stays_nowhere(
    site: Any, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    typed = "a wrong sentence to look for"
    said = []
    for one in (PASSWORD, typed):
        browser = site.browser()
        answer = password(browser, one)
        said += [answer.text, str(answer.headers), str(dict(browser.cookies))]
    site.accounts.instead = lambda _: httpx.Response(500, text=typed)
    said.append(password(site.browser(), typed).text)
    stored = [
        str(site.store.get(name))
        for name in site.store.keys("*")
        if site.store.type(name) == b"string"
    ]
    logged = [record.getMessage() for record in caplog.records]
    for one in (PASSWORD, typed):
        for text in (one, one.replace(" ", "+"), one.replace(" ", "%20")):
            assert text not in "\n".join([*said, *stored, *logged])
    # It went to one place, in the body.
    for request in site.accounts.requests:
        assert "sentence" not in str(request.url)


@pytest.mark.parametrize(
    "instead",
    [
        lambda _: httpx.Response(401, json={"error": "invalid_client"}),
        lambda _: httpx.Response(503, json={"error": "temporarily_unavailable"}),
        lambda _: httpx.Response(200, text="a page"),
        lambda _: httpx.Response(303, headers={"location": "https://other.test"}),
        lambda _: httpx.Response(400, json=["a"]),
    ],
)
def test_accounts_that_do_not_answer_open_nothing(site: Any, instead: Any) -> None:
    site.accounts.instead = instead
    browser = site.browser()
    assert password(browser).status_code == 503
    assert SESSION not in browser.cookies


NEW, SENTENCE = "new@mail.test", "a sentence that is long"


def token_of(site: Any) -> str:
    """In the link of the last email."""
    site.world.deliver()
    found = re.search(rf"{SITE}/#token=(\S+)", site.world.mailbox.messages[-1][2])
    assert found
    return found[1]


def test_somebody_opens_an_account_on_the_page(site: Any) -> None:
    browser = site.browser()
    asked_for = send(browser, "/sign-up/email", {"email": NEW})
    assert asked_for.json() == {"result": "sent"}
    token = token_of(site)
    looked = send(browser, "/sign-up/link", {"token": token})
    assert looked.json() == {"result": "link", "email": NEW}

    weak = send(browser, "/sign-up/password", {"token": token, "password": "short"})
    assert result(weak) == (400, "weak")
    assert weak.json()["reason"]
    chosen = {"token": token, "password": SENTENCE}
    done = send(browser, "/sign-up/password", chosen)
    assert done.json() == {"result": "done"}
    assert SESSION not in browser.cookies
    assert KNOWN in browser.cookies

    assert result(send(browser, "/sign-up/password", chosen)) == (400, "over")
    assert result(password(browser, SENTENCE, NEW)) == (200, "done")


def test_nobody_learns_whether_an_account_exists(site: Any) -> None:
    answers = [
        send(site.browser(), "/sign-up/email", {"email": email}) for email in (NEW, ME)
    ]
    assert {(one.status_code, one.text) for one in answers} == {
        (200, '{"result":"sent"}')
    }


def test_what_is_wrong_in_a_sign_up_is_said(site: Any) -> None:
    browser = site.browser()
    refused = send(browser, "/sign-up/email", {"email": "new"})
    assert result(refused) == (400, "refused")
    assert result(send(browser, "/sign-up/link", {"token": "a"})) == (400, "over")


@pytest.mark.parametrize("path", ["email", "link", "password"])
def test_only_our_page_signs_up(site: Any, path: str) -> None:
    values = {"email": NEW, "token": "a", "password": "b"}
    elsewhere = {"Origin": "https://other.test"}
    answer = send(site.browser(), f"/sign-up/{path}", values, **elsewhere)
    assert answer.status_code == 403
    assert site.accounts.requests == []


def test_a_few_ask_at_the_same_time() -> None:
    line = page.Line()

    async def ask() -> None:
        async with line.place("a"), line.place("a"):
            with pytest.raises(page.Crowded):
                async with line.place("a"):
                    pass
            async with line.place("b"):
                pass

    asyncio.run(ask())
    assert not line.counts


def test_a_network_is_one_person() -> None:
    assert page.network_of("2001:db8::1") == page.network_of("2001:db8::ffff:1")
    assert page.network_of("192.0.2.1") == "192.0.2.1"


def test_it_only_exists_when_it_is_chosen(site: Any, web_dist: Path) -> None:
    settings: SignInSettings = replace(site.settings, on_page=False)
    with TestClient(create_app(Settings(web_dist, "", settings)), SITE) as browser:
        assert password(browser).status_code == 404
        assert json.loads(config_of(browser))["onPage"] is False
    assert json.loads(config_of(site.browser()))["onPage"] is True


def config_of(browser: Any) -> str:
    text: str = browser.get("/").text
    return text.partition('type="application/json">')[2].partition("</script>")[0]
