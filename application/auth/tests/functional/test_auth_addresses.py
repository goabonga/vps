# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The email addresses of an account."""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from auth_world import ME, PASSWORD, Browser, World
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from vps_auth import accounts, addresses
from vps_auth.background import report
from vps_auth.models import Account, Throttle
from vps_auth.vault import Vault
from vps_auth.watch import ACCOUNT_GUESSED

OTHER, SECOND = "friend@mail.test", "second@mail.test"


def give(world: World, email: str, to: str = ME) -> None:
    """One more confirmed address, without the pages."""
    with world.service.sessions.begin() as db:
        account = addresses.account_of(db, to)
        assert account
        addresses.give(world.service, db, account, email)


def test_an_address_has_one_account(world: World) -> None:
    """The database refuses the second one, whatever comes at the same time."""
    world.open_account(OTHER)
    give(world, SECOND)
    with pytest.raises(IntegrityError, match="uq_address_used"):
        give(world, SECOND, to=OTHER)
    with (
        pytest.raises(IntegrityError, match="uq_address_used"),
        world.service.sessions.begin() as db,
    ):
        accounts.open_account(world.service, db, SECOND, "a hash")


@pytest.mark.parametrize("default", [None, OTHER])
def test_the_default_address_is_one_of_the_account(
    world: World, default: str | None
) -> None:
    world.open_account(OTHER)
    world.admin("delete", OTHER)
    with (
        pytest.raises(IntegrityError, match="fk_account_id_email_address"),
        world.service.sessions.begin() as db,
    ):
        if default:
            db.get_one(Account, world.account().id).email = default
        else:
            db.add(Account(id=uuid.uuid4(), email=OTHER, password="a hash"))


def try_password(browser: Browser, email: str, password: str = "") -> Any:
    return browser.submit("/sign-in", email=email, password=password)


@pytest.mark.parametrize("email", [ME, SECOND])
def test_every_address_signs_in(world: World, email: str) -> None:
    give(world, SECOND)
    assert try_password(world.browser(), email, PASSWORD).status_code == 303


def test_more_addresses_give_no_more_guesses(world: World) -> None:
    """From one place, on one account: ten, whichever address is typed."""
    give(world, SECOND)
    thief = world.browser()
    for number in range(10):
        email = (ME, SECOND)[number % 2]
        assert try_password(thief, email).status_code == 400
    # The right password is refused like a wrong one: nothing says that both addresses are of
    # the same account.
    refused = [try_password(thief, email, PASSWORD) for email in (ME, SECOND)]
    wrong = try_password(thief, SECOND)
    assert [answer.status_code for answer in refused] == [400, 400]
    assert refused[1].text == wrong.text
    assert "After many tries" in wrong.text
    assert try_password(world.browser("198.51.100.7"), ME, PASSWORD).status_code == 303
    world.clock.advance(minutes=15)
    assert try_password(thief, SECOND, PASSWORD).status_code == 303


def test_more_addresses_do_not_open_a_closed_account(world: World) -> None:
    """A hundred tries in an hour from everywhere, for the account."""
    give(world, SECOND)
    owner = world.signed_in()
    for number in range(100):
        guess = world.browser(f"2001:db8:{number // 5:x}::1")
        assert try_password(guess, (ME, SECOND)[number % 2]).status_code == 400
    stranger = world.browser("198.51.100.7")
    assert try_password(stranger, SECOND, PASSWORD).status_code == 400
    # Its own count, for all the addresses too.
    owner.submit("/account/sign-out", "/account")
    assert try_password(owner, SECOND, PASSWORD).status_code == 303
    owner.submit("/account/sign-out", "/account")
    for number in range(20):
        owner.headers["X-Forwarded-For"] = f"192.0.2.{number}"
        assert try_password(owner, (ME, SECOND)[number % 2]).status_code == 400
    assert try_password(owner, ME, PASSWORD).status_code == 400


def test_guesses_that_are_spread_over_the_addresses_are_an_attack(
    world: World,
) -> None:
    give(world, SECOND)
    emails = (ME, SECOND)
    for number in range(20):
        guess = world.browser(f"198.51.100.{number % 5}")
        try_password(guess, emails[number % 2])
    (began,) = report(world.service)
    assert (began.sign, began.account) == (ACCOUNT_GUESSED, str(world.account().id))
    # Three more tries for one more place, and the answers do not say it.
    late = world.browser("203.0.113.9")
    said = [try_password(late, emails[number % 2]).status_code for number in range(3)]
    assert said == [400] * 3
    assert try_password(late, SECOND, PASSWORD).status_code == 400


def test_a_try_costs_the_same_without_an_account(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As many counts and as many macs: the time does not say who has an account."""
    give(world, SECOND)
    made: list[int] = []
    all_macs = Vault.all_macs

    def count(self: Vault, text: str) -> list[str]:
        made.append(len(text))
        return all_macs(self, text)

    monkeypatch.setattr(Vault, "all_macs", count)

    def counts() -> int:
        with world.service.sessions() as db:
            return db.scalar(select(func.sum(Throttle.count))) or 0

    work = {}
    for email in (ME, SECOND, OTHER):
        browser = world.browser()
        browser.get("/sign-in")
        browser.cookies.set("__Host-known", "a." + "b." * 5)
        before = counts()
        made.clear()
        assert try_password(browser, email).status_code == 400
        work[email] = (counts() - before, list(made))
    assert work[ME] == work[SECOND] == work[OTHER]
    assert work[ME][0] == 5


def told(world: World, since: int) -> set[str]:
    """Who received an email since then."""
    return {to for to, _, _ in world.mailbox.messages[since:]}


def test_every_address_is_told_what_changes(world: World) -> None:
    """Who added one address reads the emails there, and the owner at the others."""
    browser = world.signed_in()
    give(world, SECOND)

    def add() -> None:
        world.add_totp(browser)

    def change() -> None:
        form = {"current": PASSWORD, "password": "another long sentence"}
        browser.submit("/account/password", "/account", **form)

    def enter() -> None:
        last.cookies.clear()
        try_password(last, SECOND, "another long sentence")

    steps: list[Callable[[], Any]] = [
        lambda: try_password(world.browser(), SECOND, PASSWORD),
        *(add, lambda: browser.submit("/account/recovery-codes", "/account"), change),
        lambda: browser.submit("/account/authenticator/remove", "/account"),
        *(enter, lambda: world.admin("reset-factors", ME)),
        lambda: accounts.warn_attacked(world.service, world.account().id, True),
        enter,
        lambda: last.submit("/account/delete", "/account", email=ME),
    ]
    last = world.browser("198.51.100.7")
    for number, step in enumerate(steps):
        since = len(world.mailbox.messages)
        step()
        assert told(world, since) == {ME, SECOND}, number
    assert len(world.mailbox.messages) == 1 + 2 * len(steps)
    # Nobody learns the other addresses by an email.
    for to, subject, text in world.mailbox.messages:
        for email in {ME, SECOND} - {to}:
            assert email not in subject + text
