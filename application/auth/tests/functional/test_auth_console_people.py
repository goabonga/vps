# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""An administrator sees who has an account, and what can be done about it."""

import re
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any
from uuid import uuid4

import pytest
from auth_console import BOSS, Desk, new_desk, open_console
from auth_world import ISSUER, ME, PASSWORD, World
from sqlalchemy import func, select

from vps_auth import accounts, addresses, people
from vps_auth.models import Account, Address, Event, Link

SECOND = "second@mail.test"


@pytest.fixture
def desk(make_world: Callable[..., World]) -> Desk:
    made = open_console(make_world)
    made.world.open_account()
    made.enter()
    return made


def page_of(desk: Desk, email: str = ME) -> str:
    return f"/people/{desk.world.account(email).id}"


def do(desk: Desk, act: str, email: str = ME) -> Any:
    """The buttons of the page, then the answer to what it does."""
    where = page_of(desk, email)
    answer = desk.send(f"{where}/{act}", where)
    return accept(desk, f"{where}/{act}", answer)


def accept(desk: Desk, path: str, answer: Any) -> Any:
    if answer.status_code != 200:
        return answer
    assert "This is what happens" in answer.text
    fields = re.findall(r'type="hidden" name="([\w.:-]+)" value="([^"]*)"', answer.text)
    return desk.post(path, **dict(fields))


def force(desk: Desk, act: str, email: str) -> Any:
    """The same, when the page has no button for it."""
    csrf = re.search(r'name="csrf" value="(\w+)"', desk.get("/"))
    assert csrf
    path = f"{page_of(desk, email)}/{act}"
    return accept(desk, path, desk.post(path, csrf=csrf[1]))


def test_the_people_are_found(desk: Desk) -> None:
    desk.world.signed_in()
    desk.world.admin("group", "create", "readers")
    desk.world.admin("group", "add", "readers", ME)
    page = desk.get("/people")
    for told in (BOSS, ME, "Groups: readers", "No second factor", "Administrator"):
        assert told in page

    def search(typed: str) -> list[str]:
        found = desk.send("/people", "/people", typed=typed).text
        return re.findall(r'<a href="/people/[0-9a-f-]+">([^<]+)</a>', found)

    assert search("ME@") == [ME]
    assert search("mail.test") == [BOSS, ME]
    # Letters like the others, and not "anything".
    assert search("%") == search("_") == search("nobody") == []
    with desk.world.service.sessions() as db:
        assert people.search(db, "me@")[0][0].signed_in_at is not None


def test_the_list_has_pages(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(people, "PAGE", 1)
    first = desk.get("/people")
    assert BOSS in first
    assert ME not in first
    second = desk.send("/people", "/people", typed="", page="2").text
    assert ME in second
    assert "Next page" not in second
    for page in ("0", "-1", "a", "1" * 5000):
        assert desk.send("/people", "/people", page=page).status_code == 400


def test_the_page_of_a_person_has_no_secret(desk: Desk) -> None:
    browser = desk.world.signed_in()
    secret = desk.world.add_totp(browser)
    desk.world.tokens(browser)
    page = desk.get(page_of(desk))
    assert "Authenticator application. 10 recovery codes left" in page
    with desk.world.service.sessions() as db:
        account = db.get_one(Account, desk.world.account().id)
        assert account.password not in page
    for hidden in (secret.hex(), PASSWORD, browser.cookies["__Host-session"]):
        assert hidden not in page
    for name in ("nothing", str(uuid4()), "%00"):
        assert desk.console.get(f"/people/{name}").status_code == 404


def test_an_account_is_disabled_then_enabled(desk: Desk) -> None:
    desk.world.open_account(SECOND, PASSWORD, "--administrator")
    browser = desk.world.signed_in()
    tokens = desk.world.tokens(browser)
    desk.world.mailbox.messages.clear()
    assert do(desk, "disable").status_code == 303
    assert "Disabled since" in desk.get(page_of(desk))
    assert not desk.world.is_active(tokens["access_token"])
    assert browser.get("/account").status_code == 303
    refused = desk.world.browser().submit("/sign-in", email=ME, password=PASSWORD)
    assert refused.status_code == 400
    told = {to: text for to, _, text in desk.world.mailbox.messages}
    assert set(told) == {BOSS, SECOND}
    assert f"An account was disabled: {ME}." in told[SECOND]
    assert do(desk, "enable").status_code == 303
    assert desk.world.signed_in()


def test_the_sessions_and_the_factors(desk: Desk) -> None:
    browser = desk.world.signed_in()
    desk.world.add_totp(browser)
    desk.world.mailbox.messages.clear()
    assert do(desk, "sign-out").status_code == 303
    [(to, _, text)] = desk.world.mailbox.messages
    assert to == BOSS
    assert f"The sessions of an account were ended: {ME}." in text
    assert browser.get("/account").status_code == 303
    desk.world.mailbox.messages.clear()
    assert do(desk, "reset-factors").status_code == 303
    told = {to: text for to, _, text in desk.world.mailbox.messages}
    assert "Its second factors were removed" in told[ME]
    assert f"The second factors of an account were removed: {ME}." in told[BOSS]
    assert desk.world.signed_in()


def test_somebody_with_several_addresses(desk: Desk) -> None:
    """Found by each one, told at each one."""
    world, other = desk.world, "me@other.test"
    browser = world.signed_in()
    world.add_address(browser, other)
    found = desk.send("/people", "/people", typed="other.test").text
    assert re.findall(r'<a href="/people/[0-9a-f-]+">([^<]+)</a>', found) == [ME]
    assert other in desk.get(page_of(desk))
    world.add_totp(browser)
    world.mailbox.messages.clear()
    assert do(desk, "reset-factors").status_code == 303
    told = [to for to, _, text in world.mailbox.messages if "Its second" in text]
    assert sorted(told) == [ME, other]


def test_a_slow_server_of_emails_keeps_no_page_waiting(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every email of the console waits in the outbox, with threads of its own."""
    world, waiting = desk.world, list[Callable[[], None]]()
    world.add_totp(world.signed_in())
    world.mailbox.messages.clear()
    monkeypatch.setattr(world.service.outbox, "put", waiting.append)
    desk.send("/people/invite", "/people", email="new@mail.test")
    assert do(desk, "reset-factors").status_code == 303
    assert not world.mailbox.messages
    for job in waiting:
        job()
    assert [to for to, _, _ in world.mailbox.messages] == [
        *(BOSS, "new@mail.test"),
        *(BOSS, ME),
    ]


def test_the_former_addresses_are_forgotten(desk: Desk) -> None:
    world, left = desk.world, "me@other.test"
    page = page_of(desk)
    assert "Forget the former" not in desk.get(page)
    with world.service.sessions.begin() as db:
        account = accounts.find(db, ME)
        long_ago = world.service.now() - timedelta(days=9)
        db.add(Address(account_id=account.id, email=left, added_at=long_ago))
        db.flush()
        address = addresses.find(db, account, left)
        assert address
        addresses.leave(world.service, db, account, address, False, None)
    assert left in desk.get(page)
    asked = desk.send(f"{page}/forget-addresses", page)
    assert left in asked.text
    world.mailbox.messages.clear()
    assert accept(desk, f"{page}/forget-addresses", asked).status_code == 303
    assert left not in desk.get(page)
    told = {to: text for to, _, text in world.mailbox.messages}
    assert sorted(told) == [BOSS, left]
    assert "former addresses of an account were forgotten" in told[BOSS]


def test_what_only_a_command_does(desk: Desk) -> None:
    """A robbed administrator closes no way back, and opens none."""
    new_desk(desk.world, desk.app, SECOND, ("--administrator",))
    assert force(desk, "reset-factors", SECOND).status_code == 409
    assert force(desk, "forget-addresses", SECOND).status_code == 409
    for act in ("disable", "enable", "reset-factors"):
        assert force(desk, act, BOSS).status_code == 409
    assert do(desk, "disable", SECOND).status_code == 303
    # The one who is disabled is told too.
    assert SECOND in [to for to, _, _ in desk.world.mailbox.messages[-2:]]
    assert force(desk, "enable", SECOND).status_code == 409
    assert desk.world.account(SECOND).disabled_at is not None
    desk.world.admin("enable", SECOND)


def test_an_administrator_is_always_left(desk: Desk) -> None:
    """Two of them disable each other at the same moment: only one is."""
    other = new_desk(desk.world, desk.app, SECOND, ("--administrator",))
    other.enter()
    paths = {}
    for who, target in ((desk, SECOND), (other, BOSS)):
        where = f"{page_of(desk, target)}/disable"
        paths[who.email] = (where, who.send(where, page_of(desk, target)))
    together = threading.Barrier(2)

    def go(who: Desk) -> int:
        together.wait(10)
        return int(accept(who, *paths[who.email]).status_code)

    with ThreadPoolExecutor(2) as pool:
        codes = list(pool.map(go, (desk, other)))
    left = select(func.count()).where(
        Account.administrator, Account.disabled_at.is_(None)
    )
    with desk.world.service.sessions() as db:
        assert db.scalar(left) == 1
        query = select(Event).where(Event.kind == "account-disabled")
        assert len(db.scalars(query).all()) == 1
    assert codes.count(303) >= 1


def test_somebody_is_invited(desk: Desk) -> None:
    email = "new@mail.test"
    answer = desk.send("/people/invite", "/people", email=email.upper())
    assert answer.status_code == 200
    to, _, text = desk.world.mailbox.messages[-1]
    assert to == email
    link = re.search(rf"{re.escape(ISSUER)}(/link\?token=[\w-]+)", text)
    assert link
    # Only its owner receives it: else an administrator could open the account themselves.
    assert "token=" not in answer.text
    with desk.world.service.sessions() as db:
        event = db.scalars(select(Event).where(Event.kind == "invited")).all()[-1]
        assert db.scalars(select(Link.purpose)).all() == ["invitation"]
    assert (event.detail, event.actor_id) == (
        "n***@mail.test",
        desk.world.account(BOSS).id,
    )
    browser = desk.world.browser()
    opened = browser.submit("/link", link[1], password=PASSWORD)
    assert opened.status_code == 200
    assert not desk.world.account(email).administrator


@pytest.mark.parametrize("email", [ME, "nobody", "", "a@b.test\nBcc: c@d.test"])
def test_who_cannot_be_invited(desk: Desk, email: str) -> None:
    before = len(desk.world.mailbox.messages)
    answer = desk.send("/people/invite", "/people", email=email)
    assert answer.status_code == 409
    assert len(desk.world.mailbox.messages) == before


def test_a_mailbox_is_not_filled(desk: Desk) -> None:
    codes = [
        desk.send("/people/invite", "/people", email="new@mail.test").status_code
        for _ in range(4)
    ]
    assert codes == [200, 200, 200, 429]
