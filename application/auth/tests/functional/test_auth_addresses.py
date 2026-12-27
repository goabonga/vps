# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The email addresses of an account."""

import json
import re
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any

import pytest
from auth_world import ME, PASSWORD, Browser, World
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from vps_auth import accounts, addresses
from vps_auth.background import report
from vps_auth.models import Account, Address, Event, Throttle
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

    def warn() -> None:
        accounts.warn_attacked(world.service, world.account().id, True)
        world.deliver()

    steps: list[Callable[[], Any]] = [
        lambda: try_password(world.browser(), SECOND, PASSWORD),
        *(add, lambda: browser.submit("/account/recovery-codes", "/account"), change),
        lambda: browser.submit("/account/authenticator/remove", "/account"),
        *(enter, lambda: world.admin("reset-factors", ME)),
        warn,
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


PAGE = "/account/addresses"
NEW, THIEF = "another long sentence", "thief@mail.test"


def choose(browser: Browser, email: str) -> Any:
    return browser.submit(f"{PAGE}/default", PAGE, email=email)


def remove(browser: Browser, email: str) -> Any:
    return browser.submit(f"{PAGE}/remove", PAGE, email=email)


def used(world: World, email: str = ME) -> set[str]:
    """The addresses of the account that uses this one."""
    with world.service.sessions() as db:
        account = addresses.account_of(db, email)
        return set(addresses.emails(db, account)) if account else set()


def ask(world: World, email: str, password: str = NEW) -> int:
    """A recovery from another place. 0 when no link was sent."""
    browser = world.browser("198.51.100.7")
    since = len(world.mailbox.messages)
    browser.submit("/recover", email=email)
    if not any("/link?" in text for _, _, text in world.mailbox.messages[since:]):
        return 0
    answer = browser.submit("/link", world.last_link(email), password=password)
    return int(answer.status_code)


def test_somebody_changes_their_default_address(world: World) -> None:
    browser, subject = world.signed_in(), world.account().id
    asked = browser.submit(PAGE, email=" Second@Mail.test ")
    assert f"Open the link that was sent to {SECOND}" in asked.text
    assert "Not confirmed" in browser.get(PAGE).text
    # A program that reads the emails opens the link too: nothing changes.
    path = world.last_link(SECOND)
    assert browser.get(path).status_code == 200
    assert used(world) == {ME}
    since = len(world.mailbox.messages)
    assert "was added" in browser.submit("/link", path).text
    assert told(world, since) == {ME, SECOND}
    assert "Not confirmed" not in browser.get(PAGE).text
    assert world.account().id == subject

    tokens = world.tokens(browser)

    def learned() -> Any:
        header = {"Authorization": f"Bearer {tokens['access_token']}"}
        return world.browser().get("/userinfo", headers=header).json()

    assert (learned()["email"], learned()["sub"]) == (ME, str(subject))
    assert choose(browser, SECOND).status_code == 303
    # The applications learn it at once, and it is still the same person.
    assert (learned()["email"], learned()["sub"]) == (SECOND, str(subject))
    since = len(world.mailbox.messages)
    assert remove(browser, ME).status_code == 303
    assert told(world, since) == {ME, SECOND}
    assert used(world, SECOND) == {SECOND}
    assert try_password(world.browser(), ME, PASSWORD).status_code == 400
    assert try_password(world.browser(), SECOND, PASSWORD).status_code == 303
    with world.service.sessions() as db:
        kinds = db.scalars(select(Event.kind).order_by(Event.id)).all()
    assert [kind for kind in kinds if kind.startswith("email-")] == [
        *("email-added", "email-changed", "email-removed")
    ]


def test_the_default_address_stays(world: World) -> None:
    browser = world.signed_in()
    world.add_address(browser, SECOND)
    assert remove(browser, ME).status_code == 400
    # A page that is too old: the address is not there any more.
    csrf = browser.get(PAGE).text.partition('name="csrf" value="')[2][:64]
    remove(browser, SECOND)
    for path in ("default", "remove"):
        answer = browser.send_form(f"{PAGE}/{path}", csrf=csrf, email=SECOND)
        assert answer.status_code == 409
    assert (used(world), world.account().email) == ({ME}, ME)


def test_an_address_that_is_not_confirmed_is_worth_nothing(world: World) -> None:
    """It opens nothing, and keeps nobody from using it."""
    browser = world.signed_in()
    browser.submit(PAGE, email=OTHER)
    path = world.last_link(OTHER)
    assert try_password(world.browser(), OTHER, PASSWORD).status_code == 400
    assert ask(world, OTHER) == 0
    assert choose(browser, OTHER).status_code == 409
    since = len(world.mailbox.messages)
    world.add_totp(browser)
    assert told(world, since) == {ME}
    # Its owner opens an account meanwhile: the first link does nothing.
    world.browser().submit("/sign-up", email=OTHER)
    world.browser().submit("/link", world.last_link(OTHER), password=NEW)
    assert browser.submit("/link", path).status_code == 400
    assert (used(world), used(world, OTHER)) == ({ME}, {OTHER})


def test_nothing_says_that_an_address_is_taken(world: World) -> None:
    """Neither the answer, nor the list, nor a second try. Only its mailbox."""
    world.open_account(OTHER)
    with world.service.sessions.begin() as db:
        account = addresses.account_of(db, OTHER)
        assert account
        addresses.give(world.service, db, account, "second-of-other@mail.test")
    names = (OTHER, "second-of-other@mail.test", "nobody@mail.test")
    seen = []
    for email in names:
        browser = world.signed_in()
        shown = []
        for _ in range(4):
            answer = browser.submit(PAGE, email=email)
            shown.append((answer.status_code, answer.text, browser.get(PAGE).text))
        remove(browser, email)
        shown.append((0, "", browser.get(PAGE).text))
        seen.append(
            [
                (status, *(clean_page(text, email) for text in texts))
                for status, *texts in shown
            ]
        )
    assert seen[0] == seen[1] == seen[2]
    assert [status for status, *_ in seen[0]] == [200, 200, 200, 429, 0]
    last = {to: text for to, _, text in world.mailbox.messages}
    assert ["/link?" in last[email] for email in names] == [False, False, True]


def clean_page(text: str, email: str) -> str:
    text = re.sub(r'name="csrf" value="\w+"|before \d\d:\d\d', "", text)
    return text.replace(email, "the address")


def test_a_stranger_does_not_stop_who_adds_their_address(world: World) -> None:
    world.open_account(OTHER)
    stranger, owner = world.signed_in(OTHER), world.signed_in()
    owner.submit(PAGE, email=SECOND)
    path = world.last_link(SECOND)
    answers = [stranger.submit(PAGE, email=SECOND).status_code for _ in range(4)]
    assert answers == [200, 200, 200, 429]
    # Neither the link that is on its way, nor the next one.
    assert owner.get(path).status_code == 200
    assert owner.submit(PAGE, email=SECOND).status_code == 200
    assert owner.get(path).status_code == 400
    assert owner.submit("/link", world.last_link(SECOND)).status_code == 200


def test_a_mailbox_is_not_filled_by_many_accounts(world: World) -> None:
    answers = []
    for number in range(4):
        world.open_account(f"a{number}@mail.test")
        browser = world.signed_in(f"a{number}@mail.test")
        answers += [browser.submit(PAGE, email=SECOND).status_code for _ in range(3)]
    assert answers == [200] * 10 + [429] * 2


def test_an_account_has_some_addresses_only(world: World) -> None:
    browser = world.signed_in()
    for number in range(3):
        world.add_address(browser, f"a{number}@mail.test")
    # One that waits counts too, and it can be asked again or cancelled.
    assert browser.submit(PAGE, email=SECOND).status_code == 200
    page = browser.get(PAGE)
    assert "5 addresses at most" in page.text and 'type="email"' not in page.text
    assert browser.submit(PAGE, email=OTHER).status_code == 400
    assert browser.submit(PAGE, email=ME).status_code == 400
    assert browser.submit(PAGE, email=SECOND).status_code == 200
    remove(browser, SECOND)
    assert browser.submit(PAGE, email=OTHER).status_code == 200


def test_only_one_of_two_accounts_gets_an_address(world: World) -> None:
    """Both links are opened at the same time."""
    world.open_account(OTHER)
    owners = {email: world.signed_in(email) for email in (ME, OTHER)}
    links = {}
    for email, browser in owners.items():
        browser.submit(PAGE, email=SECOND)
        links[email] = world.last_link(SECOND)
        browser.get(links[email])
    together = Barrier(2)

    def confirm(email: str) -> int:
        browser = owners[email]
        page = browser.get(links[email]).text
        csrf = page.partition('name="csrf" value="')[2][:64]
        together.wait()
        token = links[email].partition("=")[2]
        return int(browser.send_form("/link", csrf=csrf, token=token).status_code)

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(confirm, owners)) == [200, 400]
    assert len(used(world) | used(world, OTHER)) == 3


def test_changes_at_the_same_time_leave_a_default_address(world: World) -> None:
    """The address that becomes the default one is being removed."""
    browser, together = world.signed_in(), Barrier(2)

    def act(path: str) -> int:
        mine = world.browser()
        mine.cookies = browser.cookies
        csrf = mine.get(PAGE).text.partition('name="csrf" value="')[2][:64]
        together.wait()
        answer = mine.send_form(f"{PAGE}/{path}", csrf=csrf, email=SECOND)
        return int(answer.status_code)

    for _ in range(5):
        give(world, SECOND)
        with ThreadPoolExecutor(2) as pool:
            found = sorted(pool.map(act, ("default", "remove")))
        assert found in ([303, 400], [303, 409])
        with world.service.sessions() as db:
            account = db.scalars(select(Account)).one()
            assert account.email in addresses.emails(db, account)
        if account.email == SECOND:
            choose(browser, ME)
            remove(browser, SECOND)


@pytest.mark.parametrize("email", [ME, SECOND])
def test_every_address_recovers_the_account(world: World, email: str) -> None:
    world.add_address(world.signed_in(), SECOND)
    world.clock.advance(days=3)
    assert ask(world, email) == 200
    # Nothing is taken from the owner, and the default address stays.
    assert (used(world), world.account().email) == ({ME, SECOND}, ME)
    assert try_password(world.browser(), SECOND, NEW).status_code == 303


def test_a_thief_who_changes_the_address_does_not_keep_the_account(
    world: World,
) -> None:
    """With the password only. They add several, and wait as long as they can."""
    thief, subject = world.signed_in(), world.account().id
    world.add_address(thief, THIEF)
    world.add_address(thief, "thief-again@mail.test")
    choose(thief, THIEF)
    world.clock.advance(days=2)
    thief = world.signed_in(THIEF)
    remove(thief, ME)
    since = len(world.mailbox.messages)
    world.clock.advance(days=2.9)
    # The addresses of the thief are older than three days now.
    assert ask(world, ME) == 200
    assert (used(world), world.account().email) == ({ME}, ME)
    assert world.account().id == subject
    assert thief.get("/account").status_code == 303
    assert {ME, THIEF, "thief-again@mail.test"} <= told(world, since)
    assert ask(world, THIEF) == ask(world, "thief-again@mail.test") == 0
    assert try_password(world.browser(), THIEF, NEW).status_code == 400


def test_a_new_address_does_not_go_around_a_new_password(world: World) -> None:
    """Somebody had the password for a moment. Its owner only changes it."""
    world.add_address(world.signed_in(), THIEF)
    owner = world.signed_in()
    form = {"current": PASSWORD, "password": NEW}
    owner.submit("/account/password", "/account", **form)
    assert ask(world, THIEF, "the sentence of a thief") == 0
    # Its mailbox is told why, and when: an owner is not left without an answer.
    to, subject, text = world.mailbox.messages[-1]
    assert to == THIEF and "cannot choose a new password" in subject
    # The warnings that it got did not promise it.
    warned = [text for to, _, text in world.mailbox.messages if to == THIEF]
    assert not any("with this\naddress" in text for text in warned)
    # And the owner sees it. Removed, it has no days left either.
    assert "It can choose a new password from" in owner.get(PAGE).text
    since = len(world.mailbox.messages)
    remove(owner, THIEF)
    assert told(world, since) == {ME, THIEF}
    assert "Former addresses" not in owner.get(PAGE).text
    assert ask(world, THIEF) == 0
    assert used(world) == {ME}


def test_a_link_of_before_does_not_go_around_it(world: World) -> None:
    """Asked by an address that was removed, and opened once its days are over."""
    world.add_address(world.signed_in(), SECOND)
    world.clock.advance(days=4)
    remove(world.signed_in(), SECOND)
    world.clock.advance(days=2.99)
    late = world.browser("198.51.100.9")
    late.submit("/recover", email=SECOND)
    path = world.last_link(SECOND)
    world.clock.advance(minutes=20)
    assert late.submit("/link", path, password=NEW).status_code == 400


def test_a_new_address_waits_for_the_one_that_it_replaces(world: World) -> None:
    """Who removes the older one does not go around it: it can still recover the account."""
    browser = world.signed_in()
    world.add_address(browser, SECOND)
    choose(browser, SECOND)
    remove(browser, ME)
    assert ask(world, SECOND) == 0
    assert "cannot choose a new password" in world.mailbox.messages[-1][1]
    world.clock.advance(days=3)
    assert ask(world, SECOND) == 200


def test_a_recovery_does_not_end_the_links_of_an_older_address(world: World) -> None:
    """A thief whose address is old enough uses up the emails of the owner, then recovers."""
    world.add_address(world.signed_in(), THIEF)
    world.clock.advance(days=2)
    thief = world.signed_in()
    choose(thief, THIEF)
    remove(thief, ME)
    world.clock.advance(days=1)
    stranger = world.browser("198.51.100.9")
    links = []
    for _ in range(3):
        stranger.submit("/recover", email=ME)
        links.append(world.last_link(ME))
    stranger.submit("/recover", email=THIEF)
    other = world.last_link(THIEF)
    assert ask(world, THIEF, "one more long sentence") == 200
    owner = world.browser("198.51.100.8")
    # It still ends its own links, and the ones of the newer addresses.
    assert owner.get(other).status_code == 400
    assert owner.submit("/link", links[0], password=NEW).status_code == 200
    assert used(world) == {ME}
    assert owner.get(links[1]).status_code == 400
    assert try_password(world.browser(), THIEF, NEW).status_code == 400


def test_who_reads_one_mailbox_does_not_push_the_owner_out(world: World) -> None:
    """Without a second factor: each address of the owner still takes the account back."""
    give(world, SECOND)
    world.clock.advance(days=10)
    assert ask(world, SECOND) == 200
    thief = world.signed_in(SECOND, NEW)
    world.add_address(thief, THIEF)
    choose(thief, THIEF)
    remove(thief, ME)
    world.clock.advance(days=2)
    assert ask(world, ME, PASSWORD) == 200
    # The thief's own address is gone. The mailbox that they read is one of the owner's: it
    # is up to them to remove it.
    assert used(world) == {ME, SECOND}
    owner = world.signed_in()
    remove(owner, SECOND)
    assert used(world) == {ME}


def test_who_reads_one_mailbox_does_not_pass_a_second_factor(world: World) -> None:
    owner = world.signed_in()
    world.add_totp(owner)
    give(world, SECOND)
    world.clock.advance(days=4)
    assert ask(world, SECOND) == 200
    thief = world.browser()
    answer = try_password(thief, SECOND, NEW)
    assert answer.headers["location"] == "/second-factor"
    assert thief.get(PAGE).headers["location"] == "/sign-in"
    assert used(world) == {ME, SECOND}


def test_an_address_that_another_account_took_is_theirs(world: World) -> None:
    browser = world.signed_in()
    give(world, SECOND)
    world.clock.advance(days=4)
    browser = world.signed_in()
    remove(browser, SECOND)
    world.open_account(OTHER)
    world.add_address(world.signed_in(OTHER), SECOND)
    assert ask(world, SECOND) == 0
    assert used(world, OTHER) == {OTHER, SECOND}
    assert used(world) == {ME}


def test_an_account_goes_away_with_its_addresses(world: World) -> None:
    browser = world.signed_in()
    world.add_address(browser, SECOND)
    world.add_address(browser, "third@mail.test")
    remove(browser, "third@mail.test")
    found = browser.submit("/account/export", "/account").json()
    assert found["email"] == ME
    assert {item["email"] for item in found["addresses"]} == {ME, SECOND}
    assert all(item["added_at"] for item in found["addresses"])
    wrong = browser.submit("/account/delete", "/account", email=SECOND)
    assert wrong.status_code == 400
    since = len(world.mailbox.messages)
    browser.submit("/account/delete", "/account", email=ME)
    assert told(world, since) == {ME, SECOND}
    with world.service.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Address)) == 0
    # Somebody else can use them.
    world.open_account(SECOND)


def test_the_commands_take_every_address(world: World) -> None:
    give(world, SECOND)
    shown = json.loads(world.admin("show", SECOND))
    assert shown["email"] == ME
    assert {item["email"] for item in shown["addresses"]} == {ME, SECOND}
    with pytest.raises(SystemExit, match="already has an account"):
        world.admin("invite", SECOND)


def test_a_password_is_none_of_the_addresses(world: World) -> None:
    browser = world.signed_in()
    world.add_address(browser, "a.long.name@mail.test")
    form = {"current": PASSWORD, "password": "a.long.name@mail.test"}
    answer = browser.submit("/account/password", "/account", **form)
    assert "Do not use your email address" in answer.text
