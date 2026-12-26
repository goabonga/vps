# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What a person is told by email, and how they take their account back."""

import re

import pytest
from auth_world import ISSUER, ME, PASSWORD, Browser, World
from sqlalchemy import select

from vps_auth.models import Event, SignIn

NEW = "another long sentence"
THIEF = "thief@mail.test"


def link_in(text: str) -> str:
    found = re.search(r"https://auth\.test(/link\?token=\S+)", text)
    assert found, text
    return found[1]


def recover(world: World, email: str = ME) -> int:
    """From another place, with the emails of this address."""
    browser = world.browser("198.51.100.7")
    before = len(world.mailbox.messages)
    browser.submit("/recover", email=email)
    if not any("/link?" in text for _, _, text in world.mailbox.messages[before:]):
        return 0
    path = link_in(world.mailbox.messages[-1][2])
    return int(browser.submit("/link", path, password=NEW).status_code)


def enter(world: World, email: str = ME, password: str = NEW) -> str:
    answer = world.browser("198.51.100.7").submit(
        "/sign-in", email=email, password=password
    )
    return str(answer.headers.get("location"))


ADDRESSES = "/account/addresses"
AT_ONCE = {"at_once": "yes"}


def move(world: World, browser: Browser, email: str, **more: str) -> None:
    """Another address in the place of the default one."""
    found = re.search(r"<li>\s*<div><strong>([^<]+)<", browser.get(ADDRESSES).text)
    assert found
    world.add_address(browser, email)
    for path, chosen in (("default", email), ("remove", found[1])):
        form = {"email": chosen, **(more if path == "remove" else {})}
        done = browser.submit(f"{ADDRESSES}/{path}", ADDRESSES, **form)
        assert done.status_code == 303, done.text


def told(world: World) -> list[tuple[str, str]]:
    """Who received which sentence."""
    return [(to, text.partition("\n")[0]) for to, _, text in world.mailbox.messages]


def test_a_new_browser_is_told_once(world: World) -> None:
    browser = world.signed_in()
    (message,) = told(world)
    assert message[0] == ME
    assert "not used before" in message[1]
    assert "192.0.2.1" in message[1]
    for _ in range(2):
        browser.submit("/account/sign-out", "/account")
        browser.submit("/sign-in", email=ME, password=PASSWORD)
    assert len(world.mailbox.messages) == 1
    # Another browser, with the same name and the same address, is another one.
    world.signed_in()
    assert len(world.mailbox.messages) == 2


def test_what_changes_an_account_is_told(world: World) -> None:
    browser = world.signed_in()
    world.add_totp(browser)
    code = world.codes[0]
    browser.submit("/account/recovery-codes", "/account")
    other = world.browser()
    other.submit("/sign-in", email=ME, password=PASSWORD)
    other.submit("/second-factor", code=code)
    browser.submit("/account/password", "/account", current=PASSWORD, password=NEW)
    browser.submit("/account/authenticator/remove", "/account")
    move(world, browser, "new@mail.test")
    world.admin("reset-factors", "new@mail.test")

    sentences = [text for _, text in told(world)]
    for part in (
        "authenticator application was added",
        "new recovery codes",
        "password was changed",
        "authenticator was removed",
        "address was added",
        "another of its email addresses is the default",
        "address was removed",
        "second factors were removed by who administers",
    ):
        assert any(part in text.lower() for text in sentences), (part, sentences)
    # The change of address is told to the one that is left too.
    for part in ("address was added", "is the default", "address was removed"):
        assert {ME, "new@mail.test"} <= {to for to, text in told(world) if part in text}
    for to, subject, text in world.mailbox.messages:
        for secret in (PASSWORD, NEW, code, *world.codes):
            assert secret not in subject + text
        # Only the message that was asked for has a link that does something.
        links = set(re.findall(r"https?://\S+", text))
        if "Confirm" not in subject:
            assert links <= {f"{ISSUER}/recover"}, (to, links)


def test_the_code_that_replaces_a_factor_is_told(world: World) -> None:
    world.add_totp(world.signed_in())
    browser = world.browser()
    browser.submit("/sign-in", email=ME, password=PASSWORD)
    browser.submit("/second-factor", code=world.codes[0])
    assert any("9 are left" in text for _, text in told(world))


def test_without_email_the_audit_log_still_has_it(world: World) -> None:
    object.__setattr__(world.service.settings, "mail", None)
    world.add_totp(world.signed_in())
    assert world.mailbox.messages == []
    with world.service.sessions() as db:
        assert "authenticator-added" in db.scalars(select(Event.kind)).all()


def test_a_recovery_removes_who_added_a_second_factor(world: World) -> None:
    """Somebody with the password adds a factor of theirs, to keep the account."""
    thief = world.signed_in()
    world.add_totp(thief)
    world.clock.advance(days=2)
    assert recover(world) == 200
    assert enter(world) == "/account"
    assert thief.get("/account").status_code == 303


def test_a_recovery_keeps_an_old_second_factor(world: World) -> None:
    """Who only reads the emails does not get an account that is protected."""
    world.add_totp(world.signed_in())
    world.clock.advance(days=4)
    assert recover(world) == 200
    assert enter(world) == "/second-factor"


def test_the_address_before_the_change_recovers_the_account(world: World) -> None:
    thief = world.signed_in()
    identifier = world.account().id
    move(world, thief, THIEF)
    move(world, thief, "thief-again@mail.test")
    world.clock.advance(days=2)
    # The addresses of the thief wait, also the one that was removed.
    assert recover(world, THIEF) == recover(world, "thief-again@mail.test") == 0

    assert recover(world) == 200
    assert world.account().id == identifier
    assert enter(world) == "/account"
    assert recover(world, THIEF) == recover(world, "thief-again@mail.test") == 0


def test_the_address_before_the_change_ends(world: World) -> None:
    move(world, world.signed_in(), "new@mail.test")
    world.clock.advance(days=3)
    assert recover(world) == 0


FORGET = "/account/former-addresses/remove"


def test_the_owner_ends_the_right_of_a_lost_address(world: World) -> None:
    browser = world.signed_in()
    secret = world.add_totp(browser)
    world.clock.advance(days=4)
    browser.submit("/sign-in", email=ME, password=PASSWORD)
    browser.submit("/second-factor", code=world.code(secret))
    move(world, browser, "new@mail.test")
    # Both addresses are told what the former one can do, and until when the page says.
    said = [text for to, text in told(world) if "take the account back" in text]
    assert len(said) == 2
    page = browser.get(ADDRESSES).text
    assert "Former addresses" in page and "End it now" in page
    # Who reads it already has a link.
    robber = world.browser("203.0.113.9")
    robber.submit("/recover", email=ME)
    path = link_in(world.mailbox.messages[-1][2])

    assert browser.submit(FORGET, ADDRESSES).status_code == 303
    assert {to for to, _ in told(world)[-2:]} == {ME, "new@mail.test"}
    assert robber.get(path).status_code == 400
    assert recover(world) == 0
    assert "Former addresses" not in browser.get(ADDRESSES).text
    with world.service.sessions() as db:
        assert "former-addresses-removed" in db.scalars(select(Event.kind)).all()


def with_an_old_factor(world: World) -> tuple[Browser, bytes]:
    """Signed in now with a second factor that the account has for four days."""
    browser = world.signed_in()
    secret = world.add_totp(browser)
    world.clock.advance(days=4)
    browser.submit("/sign-in", email=ME, password=PASSWORD)
    browser.submit("/second-factor", code=world.code(secret))
    return browser, secret


def test_an_address_can_end_when_it_is_removed(world: World) -> None:
    browser, secret = with_an_old_factor(world)
    world.add_address(browser, "second@mail.test")
    world.clock.advance(days=3)
    browser.submit("/sign-in", email=ME, password=PASSWORD)
    browser.submit("/second-factor", code=world.code(secret))
    form = {"email": "second@mail.test"}
    browser.submit(f"{ADDRESSES}/default", ADDRESSES, **form)
    browser.submit(f"{ADDRESSES}/remove", ADDRESSES, email=ME)
    robber = world.browser("203.0.113.9")
    links = []
    for email in (ME, "second@mail.test"):
        robber.submit("/recover", email=email)
        links.append(link_in(world.mailbox.messages[-1][2]))
    # The box is empty, and says what it does.
    world.add_address(browser, "third@mail.test")
    page = browser.get(ADDRESSES).text
    assert re.search(r'name="at_once" value="yes"[^>]*>', page) is None
    form = {"email": "third@mail.test"}
    browser.submit(f"{ADDRESSES}/default", ADDRESSES, **form)
    page = browser.get(ADDRESSES).text
    assert re.search(r'name="at_once" value="yes"[^>]*>', page)
    assert " checked" not in page and "disabled" not in page
    before = len(world.mailbox.messages)
    form = {"email": "second@mail.test", **AT_ONCE}
    browser.submit(f"{ADDRESSES}/remove", ADDRESSES, **form)

    said = {to: text for to, _, text in world.mailbox.messages[before:]}
    assert set(said) == {"second@mail.test", "third@mail.test"}
    assert "cannot take it back" in " ".join(said["second@mail.test"].split())
    assert "nor take the account back" in said["third@mail.test"]
    # Only this one: the other former address has its own days.
    assert [robber.get(link).status_code for link in links] == [200, 400]
    assert recover(world, "second@mail.test") == 0
    assert recover(world) == 200


@pytest.mark.parametrize("how", ["password", "new factor", "without the factor"])
def test_who_stole_the_password_cannot_end_an_address(world: World, how: str) -> None:
    """Nor a factor that they add, nor a session that did not show the old one."""
    if how == "without the factor":
        thief, _ = with_an_old_factor(world)
        world.add_address(thief, THIEF)
        with world.service.sessions.begin() as db:
            db.scalars(select(SignIn)).one().methods = ["pwd"]
    else:
        thief = world.signed_in()
        if how == "new factor":
            world.add_totp(thief)
        world.add_address(thief, THIEF)
        page = thief.submit(f"{ADDRESSES}/default", ADDRESSES, email=THIEF)
        page = thief.get(ADDRESSES).text
        assert re.search(r'name="at_once"[^>]* disabled>', page)
        assert "more than 3 days ago" in page
    before = len(world.mailbox.messages)
    form = {"email": ME, **AT_ONCE}
    answer = thief.submit(f"{ADDRESSES}/remove", ADDRESSES, **form)
    refused = answer.headers.get("location") == "/sign-in"
    assert refused if how == "without the factor" else answer.status_code == 403
    assert len(world.mailbox.messages) == before
    assert recover(world) == 200


def test_a_factor_that_went_away_does_not_end_an_address(world: World) -> None:
    """The page was shown with the old factor, that somebody replaced since."""
    browser, _ = with_an_old_factor(world)
    world.add_address(browser, "new@mail.test")
    browser.submit(f"{ADDRESSES}/default", ADDRESSES, email="new@mail.test")
    page = browser.get(ADDRESSES).text
    csrf = page.partition('name="csrf" value="')[2][:64]
    browser.submit("/account/authenticator/remove", "/account")
    world.add_totp(browser)
    form = {"csrf": csrf, "email": ME, **AT_ONCE}
    assert browser.send_form(f"{ADDRESSES}/remove", **form).status_code == 403
    assert recover(world) == 200


def test_who_stole_the_password_does_not_end_it(world: World) -> None:
    """They move the account, and add a factor to look like its owner."""
    thief = world.signed_in()
    move(world, thief, THIEF)
    csrf = thief.get(ADDRESSES).text.partition('name="csrf" value="')[2][:64]
    assert thief.send_form(FORGET, csrf=csrf).status_code == 403
    world.add_totp(thief)
    page = thief.get(ADDRESSES).text
    assert "Former addresses" in page and "End it now" not in page
    assert thief.send_form(FORGET, csrf=csrf).status_code == 403
    assert recover(world) == 200
    assert enter(world) == "/account"


def test_a_former_address_does_not_go_around_a_second_factor(world: World) -> None:
    browser = world.signed_in()
    secret = world.add_totp(browser)
    world.clock.advance(days=4)
    browser.submit("/sign-in", email=ME, password=PASSWORD)
    # Without the code, nothing changes: neither the address nor its right.
    csrf = browser.get("/sign-in").text.partition('name="csrf" value="')[2][:64]
    for path in (ADDRESSES, f"{ADDRESSES}/default", f"{ADDRESSES}/remove", FORGET):
        led = browser.send_form(path, csrf=csrf, email="new@mail.test")
        assert led.headers["location"] == "/sign-in"
    browser.submit("/second-factor", code=world.code(secret))
    move(world, browser, "new@mail.test")
    assert recover(world) == 200
    assert enter(world) == "/second-factor"


def test_a_command_ends_the_right_of_a_lost_address(world: World) -> None:
    """For who has no second factor, once who runs the service knows who they are."""
    move(world, world.signed_in(), "new@mail.test")
    world.mailbox.messages.clear()
    world.admin("forget-addresses", "new@mail.test")
    [(to, _, text)] = world.mailbox.messages
    assert to == ME
    assert "who administers the accounts ended it" in " ".join(text.split())
    assert recover(world) == 0


@pytest.mark.parametrize("who", ["nobody", "somebody else"])
def test_an_address_is_only_given_to_the_account_that_asked(
    world: World, who: str
) -> None:
    """The person who receives the link opens it: the account of a thief gets nothing."""
    world.open_account(THIEF)
    thief = world.signed_in(THIEF)
    thief.submit(ADDRESSES, email="victim@mail.test")
    path = link_in(world.mailbox.messages[-1][2])
    victim = world.browser() if who == "nobody" else world.signed_in()
    csrf = victim.get("/sign-in").text.partition('name="csrf" value="')[2][:64]
    answer = victim.send_form("/link", csrf=csrf, token=path.partition("=")[2])
    assert answer.status_code == 403
    assert "Not confirmed" in thief.get(ADDRESSES).text
    assert thief.submit("/link", path).status_code == 200


def test_a_thief_cannot_close_the_recovery(world: World) -> None:
    """With the password, they use up the emails and change it again: the last link works."""
    thief, password = world.signed_in(), PASSWORD
    move(world, thief, "thief@mail.test")
    other = world.browser("203.0.113.9")
    for _ in range(3):
        other.submit("/recover", email=ME)
    path = link_in([text for to, _, text in world.mailbox.messages if to == ME][-1])
    for number in range(2):
        chosen = f"another long sentence {number}"
        form = {"current": password, "password": chosen}
        assert (
            "was changed" in thief.submit("/account/password", "/account", **form).text
        )
        password = chosen
    assert world.browser().submit("/link", path, password=NEW).status_code == 200
    assert enter(world) == "/account"
    assert thief.get("/account").status_code == 303


@pytest.mark.parametrize(("email", "later"), [(ME, 0), ("mine@mail.test", 1)])
def test_every_address_that_was_just_left_recovers(
    world: World, email: str, later: int
) -> None:
    """The owner moves, then somebody else moves the account away: there is always a way back.

    The older address for its three days, then the other one.
    """
    browser = world.signed_in()
    move(world, browser, "mine@mail.test")
    world.clock.advance(days=2)
    thief = world.signed_in("mine@mail.test")
    move(world, thief, "thief@mail.test")
    assert recover(world, "mine@mail.test") == recover(world, "thief@mail.test") == 0
    world.clock.advance(days=later)
    assert recover(world, email) == 200
    assert enter(world, email) == "/account"
    assert recover(world, "thief@mail.test") == 0


def test_an_address_that_another_account_took_recovers_only_that_one(
    world: World,
) -> None:
    move(world, world.signed_in(), "new@mail.test")
    world.browser().submit("/recover", email=ME)
    path = link_in(world.mailbox.messages[-1][2])
    world.open_account(ME)
    assert world.browser().submit("/link", path, password=NEW).status_code == 400
    assert enter(world, "new@mail.test", PASSWORD) == "/account"


def test_the_address_that_a_recovery_removes_is_told(world: World) -> None:
    move(world, world.signed_in(), "new@mail.test")
    assert recover(world) == 200
    messages = {to: text for to, _, text in world.mailbox.messages[-2:]}
    assert "password was changed" in messages[ME]
    assert "does not open it any more" in messages["new@mail.test"]
    assert "/recover" not in messages["new@mail.test"]


def test_signing_up_again_does_not_close_the_way_back(world: World) -> None:
    """The owner does not find their account, and opens another one."""
    owner = world.account().id
    move(world, world.signed_in(), "thief@mail.test")
    world.browser().submit("/sign-up", email=ME)
    text = world.mailbox.messages[-1][2]
    assert "/link?" not in text
    assert f"{ISSUER}/recover" in text
    assert recover(world) == 200
    assert world.account().id == owner


def test_an_address_is_free_once_its_way_back_is_closed(world: World) -> None:
    move(world, world.signed_in(), "new@mail.test")
    world.clock.advance(days=3)
    world.browser().submit("/sign-up", email=ME)
    assert "/link?" in world.mailbox.messages[-1][2]


def test_a_recovery_removes_the_codes_that_were_just_made(world: World) -> None:
    owner = world.signed_in()
    secret = world.add_totp(owner)
    old = world.codes
    world.clock.advance(days=4)
    thief = world.browser()
    thief.submit("/sign-in", email=ME, password=PASSWORD)
    thief.submit("/second-factor", code=old[0])
    page = thief.submit("/account/recovery-codes", "/account").text
    made = re.findall(r"<code>([\w-]+)</code>", page)
    assert len(made) == 10
    assert recover(world) == 200
    browser = world.browser()
    browser.submit("/sign-in", email=ME, password=NEW)
    assert browser.submit("/second-factor", code=made[0]).status_code == 400
    entered = browser.submit("/second-factor", code=world.code(secret))
    assert entered.headers["location"] == "/account"


@pytest.mark.parametrize("how", ["change", "recovery"])
def test_a_new_password_makes_every_other_browser_new(world: World, how: str) -> None:
    """Whoever used the previous password has no limit of their own left, and is told."""
    thief, owner = world.signed_in(), world.signed_in()
    if how == "recovery":
        assert recover(world) == 200
    else:
        form = {"current": PASSWORD, "password": NEW}
        owner.submit("/account/password", "/account", **form)
    before = len(world.mailbox.messages)
    for browser, told_of in ((thief, 1), (owner, how == "recovery")):
        browser.submit("/account/sign-out", "/sign-in")
        browser.submit("/sign-in", email=ME, password=NEW)
        assert len(world.mailbox.messages) == before + told_of
        before = len(world.mailbox.messages)


def test_a_recovery_opens_the_codes_again_once_a_day(world: World) -> None:
    secret = world.add_totp(world.signed_in())
    world.clock.advance(days=4)

    def use_up(password: str) -> None:
        # From many addresses: one alone has fewer tries once the first ones are seen.
        for _ in range(5):
            for number in range(10):
                thief = world.browser(f"203.0.113.{number}")
                thief.submit("/sign-in", email=ME, password=password)
                thief.submit("/second-factor", code="000000")
            world.clock.advance(minutes=16)

    def try_code(password: str) -> int:
        browser = world.browser()
        browser.submit("/sign-in", email=ME, password=password)
        answer = browser.submit("/second-factor", code=world.code(secret))
        return int(answer.status_code)

    use_up(PASSWORD)
    assert try_code(PASSWORD) == 429
    assert recover(world) == 200
    assert try_code(NEW) == 303
    # Who only reads the emails does not get 50 tries with each of them.
    use_up(NEW)
    assert recover(world) == 200
    assert try_code(NEW) == 429
