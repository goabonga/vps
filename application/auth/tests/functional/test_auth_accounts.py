# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The accounts: what their pages do, and what they must refuse."""

import json
import re
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import Any

import pytest
from auth_world import API, ISSUER, ME, PASSWORD, Browser, World
from sqlalchemy import func, select

from vps_auth.background import clean
from vps_auth.models import Account, Attempt, Event, Link, SignIn, Throttle
from vps_auth.passwords import Passwords
from vps_auth.protocol.clients import digest
from vps_auth.service import LINK_ADDRESS
from vps_auth.vault import Vault
from vps_auth.web.context import describe

OTHER = "friend@mail.test"
NEW = "another long sentence"


def link_in(text: str) -> str:
    found = re.search(r"https://auth\.test(/link\?token=\S+)", text)
    assert found, text
    return found[1]


def try_password(browser: Browser, password: str, email: str = ME) -> Any:
    return browser.submit("/sign-in", email=email, password=password)


def test_an_account_opens_once_its_address_is_proved(world: World) -> None:
    browser = world.browser()
    asked = browser.submit("/sign-up", email=" Friend@Mail.test ")
    ((to, _, text),) = world.mailbox.messages
    assert to == OTHER
    with world.service.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Account)) == 1

    # Opening the link changes nothing: programs that read the emails do it too.
    path = link_in(text)
    assert browser.get(path).status_code == browser.get(path).status_code == 200
    assert browser.submit("/link", path, password=NEW).status_code == 200
    assert try_password(browser, NEW, OTHER).headers["location"] == "/account"
    assert "Look at your emails" in asked.text
    assert browser.get(path).status_code == 400


def test_nothing_tells_whether_an_address_has_an_account(world: World) -> None:
    def seen(answer: Any) -> tuple[int, str, list[str]]:
        text = answer.text.replace(ME, OTHER)
        names = sorted(set(answer.headers) - {"set-cookie"})
        return answer.status_code, re.sub(r'value="\w{64}"', "", text), names

    pages = {
        "/sign-up": {},
        "/recover": {},
        "/sign-in": {"password": "wrong wrong wrong"},
    }
    for path, values in pages.items():
        known, unknown = (
            seen(world.browser().submit(path, email=email, **values))
            for email in (ME, OTHER)
        )
        assert known == unknown
    # The person learns it, in their mailbox.
    assert [to for to, _, _ in world.mailbox.messages] == [ME, OTHER, ME]
    assert "already have an account" in world.mailbox.messages[0][1]


def test_an_unknown_account_takes_as_much_work(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = []
    check = Passwords.matches

    def matches(self: Passwords, password: str, known: str | None) -> bool:
        asked.append(known is not None)
        return check(self, password, known)

    monkeypatch.setattr(Passwords, "matches", matches)
    try_password(world.browser(), "wrong")
    try_password(world.browser(), "wrong", OTHER)
    world.admin("disable", ME)
    assert try_password(world.browser(), PASSWORD).status_code == 400
    assert asked == [True, False, True]


@pytest.mark.parametrize("email", [ME, OTHER])
def test_a_password_cannot_be_guessed(world: World, email: str) -> None:
    """Known or not, the account answers the same."""
    browser = world.browser()
    for _ in range(10):
        assert try_password(browser, "wrong", email).status_code == 400
    assert try_password(browser, PASSWORD, email).status_code == 429
    # Its owner, somewhere else, is not stopped.
    if email == ME:
        elsewhere = world.browser("198.51.100.7")
        assert try_password(elsewhere, PASSWORD).status_code == 303
    world.clock.advance(minutes=15)
    assert try_password(browser, "wrong", email).status_code == 400


def test_one_address_cannot_try_many_accounts(world: World) -> None:
    browser = world.browser("2001:db8:1:2::1")
    for number in range(50):
        try_password(browser, "wrong", f"a{number}@mail.test")
    # The same subscriber has many addresses.
    neighbour = world.browser("2001:db8:1:2:ffff::9")
    assert try_password(neighbour, PASSWORD).status_code == 429


def test_the_tries_at_the_same_time_are_all_counted(world: World) -> None:
    browser = world.browser()
    page = browser.get("/sign-in").text
    csrf = re.findall(r'name="csrf" value="(\w+)"', page)[0]

    def guess(_: int) -> int:
        mine = world.browser()
        mine.cookies = browser.cookies
        answer = mine.send_form("/sign-in", csrf=csrf, email=ME, password="wrong")
        return int(answer.status_code)

    # As many as one address has at the same time.
    with ThreadPoolExecutor(8) as pool:
        found = list(pool.map(guess, range(30)))
    assert sorted(found) == [400] * 10 + [429] * 20


def test_the_caller_cannot_choose_its_address(world: World) -> None:
    """Only what our proxy adds, at the end of the header, is read."""
    for number in range(10):
        browser = world.browser(f"203.0.113.{number}, 192.0.2.1")
        assert try_password(browser, "wrong").status_code == 400
    assert try_password(world.browser(), PASSWORD).status_code == 429
    # The header may also come several times: only the last value of the last one counts.
    limited, free = "192.0.2.1", "192.0.2.77"
    for written, status in (
        ([free, f"{free}, {limited}"], 429),
        ([limited, f"{limited}, {free}"], 303),
    ):
        browser = world.browser(free)
        form = {"email": ME, "password": PASSWORD}
        page = browser.get("/sign-in").text
        form["csrf"] = re.findall(r'name="csrf" value="(\w+)"', page)[0]
        del browser.headers["X-Forwarded-For"]
        headers = [("X-Forwarded-For", value) for value in written]
        answer = browser.post(
            "/sign-in", data=form, headers=[*headers, ("Origin", ISSUER)]
        )
        assert answer.status_code == status


@pytest.mark.parametrize(
    "wrong", ["no origin", "origin", "no value", "value", "cookie"]
)
def test_a_form_of_another_site_is_refused(world: World, wrong: str) -> None:
    browser = world.signed_in()
    page = browser.get("/account").text
    csrf = re.findall(r'name="csrf" value="(\w+)"', page)[0]
    headers, values = {"Origin": ISSUER}, {"csrf": csrf, "session": "others"}
    if wrong == "no origin":
        del headers["Origin"]
    elif wrong == "origin":
        headers["Origin"] = "https://evil.test"
    elif wrong == "no value":
        del values["csrf"]
    elif wrong == "value":
        values["csrf"] = "0" * 64
    else:
        del browser.cookies["__Host-visit"]
    for path in ("/account/sessions", "/account/sign-out", "/account/delete"):
        answer = browser.post(path, data=values, headers=headers)
        assert answer.status_code == 403
    assert browser.get("/account").status_code == 200


def test_the_cookies_and_the_pages_are_protected(world: World) -> None:
    browser = world.browser()
    browser.get("/sign-in")
    answer = try_password(browser, PASSWORD)
    cookies = answer.headers.get_list("set-cookie")
    session = next(c for c in cookies if c.startswith("__Host-session="))
    parts = {part.strip().lower() for part in session.split(";")[1:]}
    assert {"httponly", "secure", "path=/", "samesite=lax"} <= parts
    assert not any(part.startswith("domain") for part in parts)

    for path in ("/sign-in", "/account", "/nothing"):
        headers = browser.get(path).headers
        policy = headers["content-security-policy"]
        assert "default-src 'none'" in policy
        assert "frame-ancestors 'none'" in policy
        assert "unsafe" not in policy
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["cache-control"] == "no-store"


def test_what_is_typed_is_never_html(world: World) -> None:
    answer = try_password(world.browser(), "a", '"><script>alert(1)</script>')
    assert "<script>alert" not in answer.text


def test_a_session_is_new_at_each_sign_in(world: World) -> None:
    browser = world.browser()
    browser.cookies.set("__Host-session", "chosen-by-somebody", domain="auth.test")
    try_password(browser, PASSWORD)
    first = {c.value for c in browser.cookies.jar if c.name == "__Host-session"}
    assert first != {"chosen-by-somebody"}
    with world.service.sessions() as db:
        assert db.scalars(select(SignIn.digest)).one() in {
            digest(v or "") for v in first
        }


def test_a_session_ends(world: World) -> None:
    browser = world.signed_in()
    for _ in range(4):
        world.clock.advance(days=6)
        assert browser.get("/account").status_code == 200
    world.clock.advance(days=6)
    assert browser.get("/account").headers["location"] == "/sign-in"


def test_somebody_sees_and_ends_their_sessions(world: World) -> None:
    browser, other = world.signed_in(), world.signed_in()
    page = browser.get("/account").text
    assert page.count("192.0.2.1") == 2
    browser.submit("/account/sessions", "/account", session="others")
    assert other.get("/account").status_code == 303
    assert browser.get("/account").status_code == 200


@pytest.mark.parametrize(
    ("agent", "expected"),
    [
        (
            "Mozilla/5.0 (X11; Linux x86_64) Chrome/160.0 Safari/537.36",
            "Chrome on Linux",
        ),
        ("Mozilla/5.0 (Windows NT 10.0) Chrome/1 Safari/1 Edg/1", "Edge on Windows"),
        ("Mozilla/5.0 (Linux; Android 16) Firefox/150.0", "Firefox on Android"),
        ("<script>", "Unknown browser"),
        ("", "Unknown browser"),
    ],
)
def test_only_the_name_of_the_browser_is_kept(agent: str, expected: str) -> None:
    assert describe(agent) == expected


def test_nobody_ends_the_session_of_another(world: World) -> None:
    world.open_account(OTHER)
    theirs = world.signed_in(OTHER)
    with world.service.sessions() as db:
        found = str(db.scalars(select(SignIn.id)).one())
    world.signed_in().submit("/account/sessions", "/account", session=found)
    assert theirs.get("/account").status_code == 200


def test_what_is_sensitive_needs_a_recent_sign_in(world: World) -> None:
    browser = world.signed_in()
    world.clock.advance(minutes=10)
    paths = ("email", "delete", "export", "authenticator/remove", "recovery-codes")
    for path in (*paths, "passkeys", "passkeys/remove", "authenticator"):
        answer = browser.submit(f"/account/{path}", "/account", email=ME)
        assert answer.headers["location"] == "/sign-in", path
    assert browser.get("/account/authenticator").headers["location"] == "/sign-in"
    assert world.account().email == ME


def test_the_password_changes(world: World) -> None:
    browser, other = world.signed_in(), world.signed_in()
    for current, password in (("wrong", NEW), (PASSWORD, "short"), (PASSWORD, ME)):
        answer = browser.submit(
            "/account/password", "/account", current=current, password=password
        )
        assert answer.status_code == 400
    answer = browser.submit(
        "/account/password", "/account", current=PASSWORD, password=NEW
    )

    assert "was changed" in answer.text
    assert browser.get("/account").status_code == 200
    assert other.get("/account").status_code == 303
    assert try_password(world.browser(), PASSWORD).status_code == 400
    assert try_password(world.browser(), NEW).status_code == 303
    assert any("password was changed" in text for _, _, text in world.mailbox.messages)


def test_the_previous_password_opens_nothing_after_the_change(world: World) -> None:
    """Checked before the change, used after it: the session would outlive the change."""
    owner, thief = world.signed_in(), world.browser("203.0.113.9")
    passwords = world.service.passwords
    check = passwords.matches
    checked, changed = threading.Event(), threading.Event()

    def slowly(password: str, known: str | None) -> bool:
        right = check(password, known)
        if not checked.is_set():
            checked.set()
            assert changed.wait(20)
        return right

    passwords.matches = slowly  # type: ignore[method-assign]
    page = thief.get("/sign-in").text
    csrf = page.partition('name="csrf" value="')[2][:64]
    answers = []

    def steal() -> None:
        values = {"csrf": csrf, "email": ME, "password": PASSWORD}
        answers.append(thief.send_form("/sign-in", **values))

    thread = threading.Thread(target=steal)
    thread.start()
    assert checked.wait(20)
    owner.submit("/account/password", "/account", current=PASSWORD, password=NEW)
    changed.set()
    thread.join()

    assert answers[0].status_code == 400
    assert thief.get("/account").status_code == 303
    assert owner.get("/account").status_code == 200


def test_a_change_of_password_ends_the_sign_ins_that_wait_for_a_code(
    world: World,
) -> None:
    owner, thief = world.signed_in(), world.browser("203.0.113.9")
    world.add_totp(owner)
    asked = try_password(thief, PASSWORD)
    assert asked.headers["location"] == "/second-factor"
    owner.submit("/account/password", "/account", current=PASSWORD, password=NEW)

    csrf = thief.get("/sign-in").text.partition('name="csrf" value="')[2][:64]
    answer = thief.send_form("/second-factor", csrf=csrf, code=world.codes[0])
    assert answer.headers["location"] == "/sign-in"
    assert thief.get("/account").status_code == 303


def test_a_forgotten_password_is_replaced(world: World) -> None:
    browser = world.signed_in()
    world.browser().submit("/recover", email=ME)
    path = link_in(world.mailbox.messages[-1][2])
    assert world.browser().submit("/link", path, password="short").status_code == 400
    answer = world.browser().submit("/link", path, password=NEW)

    # Nobody is signed in by the link, and every session is over.
    assert "__Host-session" not in answer.headers.get("set-cookie", "")
    assert browser.get("/account").status_code == 303
    assert try_password(world.browser(), PASSWORD).status_code == 400
    assert try_password(world.browser(), NEW).status_code == 303
    assert world.browser().get(path).status_code == 400


def test_a_link_works_once_even_at_the_same_time(world: World) -> None:
    world.browser().submit("/sign-up", email=OTHER)
    path = link_in(world.mailbox.messages[-1][2])

    def use(_: int) -> int:
        answer = world.browser().submit("/link", path, password=NEW)
        return int(answer.status_code)

    with ThreadPoolExecutor(6) as pool:
        # Whoever comes late may already find no form.
        found = [pool.submit(use, number) for number in range(6)]
    assert [f.result() for f in found if not f.exception()].count(200) == 1


def test_a_link_ends(world: World) -> None:
    world.browser().submit("/recover", email=ME)
    path = link_in(world.mailbox.messages[-1][2])
    world.clock.advance(hours=1)
    assert world.browser().get(path).status_code == 400


def test_only_the_last_link_works(world: World) -> None:
    for _ in range(2):
        world.browser().submit("/sign-up", email=OTHER)
    old, new = (link_in(text) for _, _, text in world.mailbox.messages)
    assert world.browser().get(old).status_code == 400
    assert world.browser().get(new).status_code == 200


def test_a_mailbox_cannot_be_filled(world: World) -> None:
    for path, sent in (("/recover", 3), ("/sign-up", 6)):
        for number in range(4):
            answer = world.browser(f"192.0.2.{number}").submit(path, email=ME)
        assert answer.status_code == 429
        assert len(world.mailbox.messages) == sent


def test_a_stranger_does_not_delay_a_recovery(world: World) -> None:
    """They use up the emails: until the next one can be sent, a link in the mailbox works."""
    for number in range(3):
        world.browser(f"203.0.113.{number}").submit("/recover", email=ME)
        world.clock.advance(minutes=1)
    links = [link_in(text) for _, _, text in world.mailbox.messages]
    world.clock.advance(minutes=56)
    owner = world.browser()
    answer = owner.submit("/recover", email=ME)
    assert answer.status_code == 429
    assert "each link works for an hour, whoever asked" in answer.text
    # The same words for an address without an account.
    for _ in range(4):
        other = world.browser("192.0.2.9").submit("/recover", email=OTHER)
    assert other.text.count("each link works") == 1

    # Any of them, not only the last one. The first that is used ends the others.
    assert owner.submit("/link", links[0], password=NEW).status_code == 200
    assert all(owner.get(link).status_code == 400 for link in links)
    # The next recovery does not wait either.
    assert world.browser("192.0.2.8").submit("/recover", email=ME).status_code == 200


def test_a_known_browser_has_its_own_emails(world: World) -> None:
    owner = world.signed_in()
    for number in range(4):
        world.browser(f"203.0.113.{number}").submit("/recover", email=ME)
    before = len(world.mailbox.messages)
    assert owner.submit("/recover", email=ME).status_code == 200
    assert len(world.mailbox.messages) == before + 1
    # It is a count too, and only for the accounts where it signed in.
    assert [owner.submit("/recover", email=ME).status_code for _ in range(3)][-1] == 429
    found = [owner.submit("/recover", email=OTHER).status_code for _ in range(4)]
    assert found == [200, 200, 200, 429]


def test_the_address_changes_once_the_new_one_is_proved(world: World) -> None:
    browser = world.signed_in()
    browser.submit("/account/email", "/account", email=OTHER)
    assert world.account().email == ME
    path = link_in(world.mailbox.messages[-1][2])
    browser.submit("/link", path)

    assert world.account(OTHER)
    assert [to for to, _, _ in world.mailbox.messages[-2:]] == [ME, OTHER]
    assert try_password(world.browser(), PASSWORD, OTHER).status_code == 303


def test_the_address_of_another_account_cannot_be_taken(world: World) -> None:
    world.open_account(OTHER)
    browser = world.signed_in()
    answer = browser.submit("/account/email", "/account", email=OTHER)
    assert "Open the link" in answer.text
    assert "/link?" not in world.mailbox.messages[-1][2]


def test_an_account_goes_away_with_what_it_held(world: World) -> None:
    browser = world.signed_in()
    world.add_totp(browser)
    assert browser.submit("/account/delete", "/account", email=OTHER).status_code == 400
    assert browser.submit("/account/delete", "/account", email=ME).status_code == 200
    with world.service.sessions() as db:
        for model in (Account, SignIn, Attempt, Link):
            assert db.scalar(select(func.count()).select_from(model)) == 0
    assert try_password(world.browser(), PASSWORD).status_code == 400


def test_somebody_gets_what_is_kept_about_them(world: World) -> None:
    browser = world.signed_in()
    world.add_totp(browser)
    answer = browser.submit("/account/export", "/account")
    found = answer.json()
    assert "attachment" in answer.headers["content-disposition"]
    assert (found["email"], found["authenticator"]) == (ME, True)
    assert "sign-in" in {event["kind"] for event in found["events"]}
    account = world.account()
    assert account.password not in answer.text
    assert "$argon2" not in answer.text


def test_a_second_factor_is_asked_after_the_password(world: World) -> None:
    secret = world.add_totp(world.signed_in())
    browser = world.browser()
    answer = try_password(browser, PASSWORD)
    assert answer.headers["location"] == "/second-factor"
    assert browser.get("/account").status_code == 303

    # The code that added it was used: it does not work again (RFC 6238, 5.2).
    replayed = browser.submit("/second-factor", code=world.code(secret))
    assert replayed.status_code == 400
    world.clock.advance(seconds=30)
    code = world.code(secret)
    assert browser.submit("/second-factor", code=code).headers["location"] == "/account"
    other = world.browser()
    try_password(other, PASSWORD)
    assert other.submit("/second-factor", code=code).status_code == 400


def test_a_code_works_once_even_at_the_same_time(world: World) -> None:
    secret = world.add_totp(world.signed_in())
    world.clock.advance(seconds=60)
    browsers = [world.browser() for _ in range(6)]
    for browser in browsers:
        try_password(browser, PASSWORD)
    code = world.code(secret)

    def use(browser: Browser) -> int:
        return int(browser.submit("/second-factor", code=code).status_code)

    with ThreadPoolExecutor(6) as pool:
        assert sorted(pool.map(use, browsers)) == [303] + [400] * 5


def test_a_second_factor_cannot_be_guessed(world: World) -> None:
    secret = world.add_totp(world.signed_in())
    world.clock.advance(minutes=1)
    for number in range(10):
        browser = world.browser(f"192.0.2.{number}")
        try_password(browser, PASSWORD)
        assert browser.submit("/second-factor", code="000000").status_code == 400
    assert browser.submit("/second-factor", code=world.code(secret)).status_code == 429


def test_a_recovery_code_works_once(world: World) -> None:
    world.add_totp(world.signed_in())
    assert len(set(world.codes)) == 10
    typed = world.codes[0].lower().replace("-", " ")
    for expected in (303, 400):
        browser = world.browser()
        try_password(browser, PASSWORD)
        assert browser.submit("/second-factor", code=typed).status_code == expected


def test_a_new_password_does_not_remove_the_second_factor(world: World) -> None:
    world.add_totp(world.signed_in())
    # A new one goes away with a recovery: the emails that warn say so.
    world.clock.advance(days=4)
    world.browser().submit("/recover", email=ME)
    path = link_in(world.mailbox.messages[-1][2])
    world.browser().submit("/link", path, password=NEW)
    answer = try_password(world.browser(), NEW)
    assert answer.headers["location"] == "/second-factor"


def test_the_second_factor_needs_the_password_first(world: World) -> None:
    secret = world.add_totp(world.signed_in())
    world.clock.advance(minutes=1)
    browser = world.browser()
    browser.get("/sign-in")
    page = browser.get("/sign-in").text
    csrf = re.findall(r'name="csrf" value="(\w+)"', page)[0]
    answer = browser.send_form("/second-factor", csrf=csrf, code=world.code(secret))
    assert answer.headers["location"] == "/sign-in"


def test_the_secret_of_the_authenticator_is_encrypted(world: World) -> None:
    secret = world.add_totp(world.signed_in())
    stored = world.account().totp
    assert stored is not None
    assert secret not in stored


def test_without_email_the_service_works_and_stays_closed(
    make_world: Callable[..., World],
) -> None:
    world = make_world(mail=None)
    world.open_account()
    browser = world.signed_in()
    assert browser.get("/account").status_code == 200
    assert "by invitation" in browser.get("/sign-up").text
    assert "no email" in browser.get("/recover").text
    csrf = re.findall(r'name="csrf" value="(\w+)"', browser.get("/sign-in").text)[0]
    for path in ("/sign-up", "/recover"):
        assert browser.send_form(path, csrf=csrf, email=OTHER).status_code == 403


def test_the_sign_up_is_closed_unless_it_is_opened(
    make_world: Callable[..., World],
) -> None:
    world = make_world(sign_up=False)
    browser = world.browser()
    csrf = re.findall(r'name="csrf" value="(\w+)"', browser.get("/sign-in").text)[0]
    assert browser.send_form("/sign-up", csrf=csrf, email=ME).status_code == 403
    world.open_account()


def test_the_administrator_is_made_by_a_command(world: World) -> None:
    world.open_account("boss@mail.test", PASSWORD, "--administrator")
    assert world.account("boss@mail.test").administrator
    assert not world.account().administrator


def test_the_commands(world: World) -> None:
    secret = world.add_totp(world.signed_in())
    shown = json.loads(world.admin("show", ME))
    assert (shown["authenticator"], shown["sessions"]) == (True, 1)
    assert json.loads(world.admin("export", ME))["email"] == ME

    world.admin("reset-factors", ME)
    browser = world.signed_in()
    world.admin("sign-out", ME)
    assert browser.get("/account").status_code == 303
    world.admin("disable", ME)
    assert try_password(world.browser(), PASSWORD).status_code == 400
    world.admin("enable", ME)
    assert try_password(world.browser(), PASSWORD).status_code == 303
    world.admin("delete", ME)
    for arguments in (("show", ME), ("invite", "wrong"), ("show", "wrong")):
        with pytest.raises(SystemExit):
            world.admin(*arguments)
    assert secret


def test_the_audit_log_has_no_secret_and_ends(world: World) -> None:
    browser = world.signed_in()
    try_password(world.browser(), "wrong")
    tokens = world.tokens(browser)
    with world.service.sessions() as db:
        rows = db.scalars(select(Event)).all()
        text = " ".join(str(vars(row)) for row in rows)
    for secret in (ME, PASSWORD, *map(str, tokens.values())):
        if secret not in {"Bearer", "300"}:
            assert secret not in text
    assert {"account-opened", "sign-in", "sign-in-refused"} <= {r.kind for r in rows}

    world.clock.advance(days=90)
    clean(world.service, world.public.state.keyring)
    with world.service.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Event)) == 0
        assert db.scalar(select(func.count()).select_from(Throttle)) == 0
        assert db.scalar(select(func.count()).select_from(SignIn)) == 0


def guess(world: World, times: int = 100) -> None:
    """Wrong passwords from many networks: the count of the account is reached."""
    for number in range(times // 10):
        browser = world.browser(f"2001:db8:0:{number:x}::1")
        csrf = browser.get("/sign-in").text.partition('name="csrf" value="')[2][:64]
        for _ in range(10):
            values = {"csrf": csrf, "email": ME, "password": "wrong"}
            browser.send_form("/sign-in", **values)


def test_guessing_does_not_close_the_account_to_its_owner(world: World) -> None:
    owner = world.signed_in()
    owner.submit("/account/sign-out", "/account")
    guess(world)
    stranger = world.browser("198.51.100.7")
    assert try_password(stranger, PASSWORD).status_code == 429

    # In a browser where they signed in before, or after a recovery.
    assert try_password(owner, PASSWORD).headers["location"] == "/account"
    stranger.submit("/recover", email=ME)
    path = link_in(world.mailbox.messages[-1][2])
    stranger.submit("/link", path, password=NEW)
    assert try_password(stranger, NEW).headers["location"] == "/account"


def test_a_known_browser_cannot_guess_for_ever(world: World) -> None:
    browser = world.signed_in()
    answers = []
    for number in range(21):
        browser.headers["X-Forwarded-For"] = f"192.0.2.{number}"
        answers.append(try_password(browser, "wrong").status_code)
    assert answers == [400] * 20 + [429]


def test_the_cookie_of_a_browser_is_for_its_address(world: World) -> None:
    """Made up, or given for somebody else, it changes nothing."""
    world.open_account(OTHER)
    known = world.signed_in(OTHER).cookies["__Host-known"]
    guess(world)
    for value in (known, "a", "a.b", "." * 3000):
        browser = world.browser("198.51.100.7")
        browser.cookies.set("__Host-known", value)
        assert try_password(browser, PASSWORD).status_code == 429


def test_asking_for_one_email_does_not_stop_another(world: World) -> None:
    stranger = world.browser("203.0.113.9")
    for _ in range(3):
        assert stranger.submit("/sign-up", email=ME).status_code == 200
    assert world.browser().submit("/recover", email=ME).status_code == 200
    assert "new password" in world.mailbox.messages[-1][1]


def test_a_new_invitation_replaces_the_previous_one(world: World) -> None:
    """Also when the first one was, by mistake, the one of an administrator."""
    first = world.admin("invite", "new@mail.test", "--administrator")
    second = world.admin("invite", "new@mail.test")
    browser = world.browser()
    assert browser.get(first.removeprefix(ISSUER)).status_code == 400
    assert browser.get(second.removeprefix(ISSUER)).status_code == 200


def test_wrong_codes_do_not_close_the_account_to_its_owner(world: World) -> None:
    """Somebody has the password, and tries codes until the limit of the day, from many
    addresses: one alone does not reach it."""
    owner = world.signed_in()
    secret = world.add_totp(owner)
    for _ in range(5):
        for number in range(10):
            thief = world.browser(f"203.0.113.{number}")
            thief.submit("/sign-in", email=ME, password=PASSWORD)
            assert thief.submit("/second-factor", code="000000").status_code == 400
        world.clock.advance(minutes=16)
    thief.submit("/sign-in", email=ME, password=PASSWORD)
    assert thief.submit("/second-factor", code="000000").status_code == 429
    owner.submit("/account/sign-out", "/account")
    owner.submit("/sign-in", email=ME, password=PASSWORD)
    entered = owner.submit("/second-factor", code=world.code(secret))
    assert entered.headers["location"] == "/account"
    # Its own tries are counted too.
    owner.submit("/account/sign-out", "/account")
    owner.submit("/sign-in", email=ME, password=PASSWORD)
    for _ in range(10):
        assert owner.submit("/second-factor", code="000000").status_code == 400
    assert owner.submit("/second-factor", code="000000").status_code == 429


def test_a_false_cookie_does_not_tell_who_has_an_account(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same work with and without an account, and none once the limit is reached."""
    made: list[int] = []
    all_macs = Vault.all_macs

    def count(self: Vault, text: str) -> list[str]:
        made.append(len(text))
        return all_macs(self, text)

    monkeypatch.setattr(Vault, "all_macs", count)
    work = {}
    for email in (ME, OTHER):
        browser = world.browser()
        browser.get("/sign-in")
        browser.cookies.set("__Host-known", "a." + "b." * 5)
        for _ in range(10):
            made.clear()
            assert try_password(browser, "wrong", email).status_code == 400
        work[email] = list(made)
        made.clear()
        assert try_password(browser, "wrong", email).status_code == 429
        assert made == []
    assert work[ME] == work[OTHER] != []


def test_a_large_network_does_not_guess_without_end(world: World) -> None:
    """A /48 has 65536 networks of a home, and ten times the tries of one of them."""

    def ask(address: str) -> int:
        return int(world.browser(address).get("/link?token=wrong").status_code)

    limit = replace(LINK_ADDRESS, most=2)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("vps_auth.web.pages.LINK_ADDRESS", limit)
        answers = [ask(f"2001:db8:7:{number:x}::1") for number in range(25)]
        assert answers == [answers[0]] * 20 + [429] * 5
        assert ask("2001:db8:8::1") == ask("192.0.2.77") == answers[0] != 429


FORMS = {
    "/account/tokens": {"name": "n", "audience": API, "days": "3", "scope.read": "yes"},
    "/account/email": {"email": "new@mail.test"},
    "/account/authenticator/remove": {},
    "/account/recovery-codes": {},
    "/account/export": {},
}


@pytest.mark.parametrize("path", FORMS)
def test_a_page_does_nothing_to_who_signed_in_since(world: World, path: str) -> None:
    """Two people with one browser: the page of the first one is still open."""
    world.open_account(OTHER)
    secret = world.add_totp(world.signed_in(OTHER))
    browser = world.signed_in()
    page = browser.get("/account").text
    assert ME in page
    csrf = re.findall(r'name="csrf" value="(\w+)"', page)[0]
    world.clock.advance(minutes=1)
    browser.submit("/sign-in", email=OTHER, password=PASSWORD)
    browser.submit("/second-factor", code=world.code(secret))
    assert OTHER in browser.get("/account").text
    assert browser.send_form(path, csrf=csrf, **FORMS[path]).status_code == 403
    assert world.account(OTHER).totp is not None
