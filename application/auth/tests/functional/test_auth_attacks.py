# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Each sign of an attack: when it begins, what it changes, for whom, and when it ends."""

import uuid
from collections import deque
from typing import Any

import pytest
from auth_world import ME, PASSWORD, TOOL, Browser, World
from prometheus_client import REGISTRY
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError

from vps_auth import accounts
from vps_auth import service as limits
from vps_auth.background import clean, report, warn
from vps_auth.models import Event
from vps_auth.watch import (
    ACCOUNT_GUESSED,
    ADDRESS_GUESSED,
    CLIENTS,
    DEVICES,
    EMAILS,
    LIST_TRIED,
    PASSWORD_KNOWN,
    REUSED,
    SIGN_INS,
    SIGNS,
    SLOW_DATABASE,
    Change,
)

OTHER, NOBODY = "other@mail.test", "nobody@mail.test"


def try_password(browser: Browser, email: str = ME, password: str = "") -> int:
    status: int = browser.submit("/sign-in", email=email, password=password).status_code
    return status


def lasting(world: World) -> set[str]:
    watch = world.service.watch
    return {sign.name for sign in SIGNS if sign.written and watch.attacks(sign)}


def written(world: World) -> list[tuple[str, str | None]]:
    """The attacks of the audit log."""
    report(world.service)
    with world.service.sessions() as db:
        query = select(Event).where(Event.kind.like("attack-%")).order_by(Event.id)
        return [(item.kind, item.detail) for item in db.scalars(query)]


def pass_time(world: World, minutes: int = 125) -> None:
    for _ in range(minutes):
        world.clock.advance(minutes=1)
        report(world.service)


def attack_account(world: World, email: str = ME) -> None:
    """Twenty tries, from five networks."""
    for number in range(20):
        browser = world.browser(f"198.51.100.{number % 5}")
        assert try_password(browser, email) == 400


def test_many_places_that_guess_one_account(world: World) -> None:
    attack_account(world)
    assert lasting(world) == {ACCOUNT_GUESSED.name}
    assert written(world) == [("attack-began", ACCOUNT_GUESSED.name)]
    # Not at each request.
    for number in range(5, 9):
        try_password(world.browser(f"198.51.100.{number}"))
    assert len(written(world)) == 1
    # Three tries for one more address, and not ten.
    late = world.browser("203.0.113.9")
    assert [try_password(late) for _ in range(5)] == [400, 400, 400, 429, 429]
    pass_time(world)
    assert written(world)[1:] == [("attack-ended", ACCOUNT_GUESSED.name)]
    assert not lasting(world)
    assert [try_password(late) for _ in range(5)] == [400] * 5


def test_one_large_network_that_guesses_one_account(world: World) -> None:
    """Many /64 of one /48: twice what one of them has, and somebody knows."""
    late = [world.browser(f"2001:db8:1:{number:x}::1") for number in range(12)]
    for _ in range(4):
        answers = [try_password(late[number // 5]) for number in range(60)]
        assert answers.count(400) <= 20
        world.clock.advance(minutes=15, seconds=1)
    assert written(world) == [("attack-began", ACCOUNT_GUESSED.name)]
    # While it lasts: 3 tries for one /64, and twice as many for the /48.
    assert [try_password(late[number // 5]) for number in range(60)].count(400) == 6


def test_one_address_that_guesses_is_only_stopped(world: World) -> None:
    """Behind it, there may be one person who forgot."""
    late = world.browser("203.0.113.9")
    for _ in range(8):
        assert [try_password(late) for _ in range(12)].count(400) == 10
        world.clock.advance(minutes=15, seconds=1)
        report(world.service)
    assert written(world) == []


def test_who_is_attacked_still_signs_in(world: World) -> None:
    """In the browser that they know, and in a new one."""
    mine = world.signed_in()
    mine.submit("/account/sign-out", "/account")
    attack_account(world)
    late = world.browser("203.0.113.9")
    for _ in range(4):
        try_password(late)
    assert try_password(mine, password=PASSWORD) == 303
    assert try_password(world.browser("203.0.113.10"), password=PASSWORD) == 303


def test_an_attack_does_not_say_who_has_an_account(world: World) -> None:
    """Whoever makes one looks at what changes: it is the same without an account."""
    found = []
    for email in (ME, NOBODY):
        attack_account(world, email)
        late, tried = world.browser("203.0.113.9"), []
        for _ in range(5):
            answer = late.submit("/sign-in", email=email, password="wrong")
            tried.append((answer.status_code, answer.text))
        assert "attack" not in str(tried)
        found.append(tried[3:])
    assert found[0] == found[1] and found[0][0][0] == 429


def test_one_network_that_tries_a_list(world: World) -> None:
    thief = world.browser("198.51.100.7")
    known = world.browser("198.51.100.7")
    assert try_password(known, password=PASSWORD) == 303
    known.submit("/account/sign-out", "/account")
    for number in range(10):
        assert try_password(thief, f"a{number}@mail.test") == 400
    assert lasting(world) == {LIST_TRIED.name}
    more = [try_password(thief, f"b{number}@mail.test") for number in range(12)]
    assert more == [400] * 10 + [429] * 2
    # Somebody at the same address, in a browser that they know. And elsewhere, anybody.
    assert try_password(known, password=PASSWORD) == 303
    assert try_password(world.browser(), password=PASSWORD) == 303
    report(world.service)
    with world.service.sessions() as db:
        line = db.scalars(select(Event).where(Event.kind == "attack-began")).one()
        assert (line.address, line.account_id) == ("198.51.100.7", None)
    pass_time(world, 35)
    assert not lasting(world)


def test_a_known_browser_goes_on_when_its_address_is_refused(world: World) -> None:
    """Somebody else behind the same address used all its tries."""
    known = world.browser("198.51.100.7")
    assert try_password(known, password=PASSWORD) == 303
    known.submit("/account/sign-out", "/account")
    thief = world.browser("198.51.100.7")
    world.limit(sign_ins_of_one_address=5)
    assert [try_password(thief) for _ in range(6)][-1] == 429
    assert try_password(known, password=PASSWORD) == 303
    # For this account only, and not without its limit.
    known.submit("/account/sign-out", "/account")
    assert try_password(known, OTHER) == 429
    assert [try_password(known) for _ in range(25)][-1] == 429


def test_a_whole_network_is_one_place(world: World) -> None:
    """Who has a /48 does not look like many, to alarm somebody."""
    for number in range(30):
        try_password(world.browser(f"2001:db8:7:{number:x}::1"))
    assert ACCOUNT_GUESSED.name not in lasting(world)
    for number in range(10):
        email = f"a{number}@mail.test"
        try_password(world.browser(f"2001:db8:8:{number:x}::1"), email)
    assert LIST_TRIED.name in lasting(world)


def test_wrong_passwords_from_everywhere(world: World) -> None:
    world.limit(wrong_sign_ins=12)
    for number in range(12):
        browser = world.browser(f"198.51.100.{number}")
        assert try_password(browser, f"a{number}@mail.test") == 400
    assert lasting(world) == {SIGN_INS.name}
    late = world.browser("203.0.113.9")
    tried = [try_password(late, f"b{n}@mail.test") for n in range(9)]
    assert tried == [400] * 9
    assert try_password(late, password=PASSWORD) == 303
    late.submit("/account/sign-out", "/account")
    assert try_password(late, "c@mail.test") == 429


def begin(world: World, address: str) -> Browser:
    """With the right password."""
    browser = world.browser(address)
    answer = browser.submit("/sign-in", email=ME, password=PASSWORD)
    assert answer.headers["location"] == "/second-factor"
    return browser


def test_wrong_codes_after_the_right_password(world: World) -> None:
    secret = world.add_totp(world.signed_in())
    world.clock.advance(days=1)
    thief = begin(world, "198.51.100.7")
    for _ in range(5):
        assert thief.submit("/second-factor", code="000000").status_code == 400
    assert lasting(world) == {PASSWORD_KNOWN.name}
    tried = [
        thief.submit("/second-factor", code="000000").status_code for _ in range(4)
    ]
    assert tried == [400, 400, 400, 429]
    for _ in range(20):
        assert thief.submit("/second-factor", code="000000").status_code == 429
    # The owner, from another address: what was refused did not use their tries.
    owner = begin(world, "192.0.2.1")
    answer = owner.submit("/second-factor", code=world.code(secret))
    assert answer.headers["location"] == "/account"
    pass_time(world)
    assert not lasting(world)


def test_who_has_no_password_cannot_say_that_it_is_known(world: World) -> None:
    world.add_totp(world.signed_in())
    for number in range(20):
        browser = world.browser(f"198.51.100.{number}")
        try_password(browser)
        browser.post("/second-factor", data={"code": "000000"})
    assert PASSWORD_KNOWN.name not in lasting(world)


def test_many_emails(world: World) -> None:
    known = world.signed_in()
    world.limit(emails=6)
    for number in range(6):
        browser = world.browser(f"198.51.100.{number}")
        browser.submit("/recover", email=f"a{number}@mail.test")
    assert lasting(world) == {EMAILS.name}
    late = world.browser("203.0.113.9")
    asked = [late.submit("/recover", email=f"b{n}@mail.test") for n in range(6)]
    assert [item.status_code for item in asked] == [200] * 5 + [429]
    late = world.browser("203.0.113.10")
    asked = [late.submit("/sign-up", email=f"c{n}@mail.test") for n in range(6)]
    assert [item.status_code for item in asked] == [200] * 5 + [429]
    # A browser that is known has what it had.
    known.headers["X-Forwarded-For"] = "203.0.113.9"
    assert known.submit("/recover", email=ME).status_code == 200


def test_many_devices(world: World) -> None:
    world.limit(device_codes=6)
    started = [
        world.call("/device_authorization", TOOL, scope="openid") for _ in range(12)
    ]
    # Five more once it is an attack.
    assert [item.status_code for item in started] == [200] * 11 + [429]
    assert lasting(world) == {DEVICES.name}


def test_wrong_codes_of_devices(world: World) -> None:
    world.limit(device_codes=6)
    browser = world.signed_in()
    for _ in range(6):
        browser.submit("/device", user_code="AAAA-AAAA")
    assert lasting(world) == {DEVICES.name}


def test_errors_of_applications(world: World) -> None:
    world.limit(client_errors=5)
    form = {"Content-Type": "application/x-www-form-urlencoded"}

    def fail() -> int:
        caller = world.browser("203.0.113.50")
        answer = caller.post("/token", auth=("app", "no"), headers=form)
        status: int = answer.status_code
        return status

    assert [fail() for _ in range(25)] == [401] * 24 + [429]
    assert lasting(world) == {CLIENTS.name}
    # From the same address, with its secret.
    assert world.tokens(world.signed_in())["access_token"]


def test_tokens_that_are_used_twice(world: World) -> None:
    browser = world.signed_in()
    for _ in range(5):
        code = world.give_code(browser)
        assert world.exchange(code).status_code == 200
        assert world.exchange(code).status_code == 400
    assert lasting(world) == {REUSED.name}


def test_a_database_that_does_not_follow(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(limits, "SLOW", 0)
    for _ in range(10):
        world.browser().get("/link?token=wrong")
    assert lasting(world) == {SLOW_DATABASE.name}
    monkeypatch.undo()
    pass_time(world, 3)
    assert not lasting(world)


def test_an_ordinary_day_raises_nothing(world: World) -> None:
    """An office behind one address, with people who type badly."""
    world.open_account(OTHER)
    secret = world.add_totp(world.signed_in())
    for _ in range(16):
        for email in (ME, OTHER):
            browser = world.browser()
            try_password(browser, email)
            browser.submit("/sign-in", email=email, password=PASSWORD)
            if email == ME:
                browser.submit("/second-factor", code="000000")
                browser.submit("/second-factor", code=world.code(secret))
        world.browser("198.51.100.3").submit("/recover", email=OTHER)
        world.call("/device_authorization", TOOL, scope="openid")
        world.clock.advance(minutes=30)
        report(world.service)
    assert not lasting(world) and not written(world)


def test_what_is_measured_names_nobody(world: World) -> None:
    attack_account(world)
    report(world.service)
    labels = {"sign": ACCOUNT_GUESSED.name}
    assert REGISTRY.get_sample_value("vps_auth_attacks", labels) == 1
    # One attack is one sign, for who is alerted.
    double = {"sign": ADDRESS_GUESSED.name}
    assert REGISTRY.get_sample_value("vps_auth_attacks", double) is None
    found = [
        sample.labels
        for metric in REGISTRY.collect()
        for sample in metric.samples
        if metric.name.startswith("vps_auth")
    ]
    assert {key for item in found for key in item} <= {"kind", "sign", "line", "le"}
    said = str(found)
    assert not any(it in said for it in (ME, str(world.account().id), "198.51"))


def test_what_cannot_be_written_waits(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    attack_account(world)
    engine = world.service.sessions.kw["bind"]

    def fail(*_: Any) -> None:
        raise OperationalError("", {}, Exception())

    caplog.clear()
    event.listen(engine, "engine_connect", fail)
    with pytest.raises(OperationalError):
        report(world.service)
    event.remove(engine, "engine_connect", fail)
    assert "attack-began" not in caplog.text
    assert written(world) == [("attack-began", ACCOUNT_GUESSED.name)]


def test_the_lines_of_an_attack_go_after_90_days(world: World) -> None:
    attack_account(world)
    assert written(world)
    world.clock.advance(days=91)
    clean(world.service, world.public.state.keyring)
    with world.service.sessions() as db:
        assert not list(db.scalars(select(Event).where(Event.kind == "attack-began")))


def warned(world: World) -> list[tuple[str, str]]:
    """The emails of the attacks: to whom, and what."""
    warn(world.service, deque(report(world.service)))
    world.deliver()
    return [
        (to, text) for to, subject, text in world.mailbox.messages if "tries" in subject
    ]


def test_the_owner_is_told_once_a_day(world: World) -> None:
    attack_account(world)
    [(to, text)] = warned(world)
    assert to == ME and "many wrong passwords" in text
    assert "http" not in text
    # It ends, and begins again: nobody fills a mailbox with it.
    pass_time(world)
    attack_account(world)
    assert len(warned(world)) == 1
    world.clock.advance(days=1)
    report(world.service)
    attack_account(world)
    assert len(warned(world)) == 2


def test_the_owner_is_told_that_the_password_is_known(world: World) -> None:
    world.add_totp(world.signed_in())
    world.clock.advance(days=1)
    thief = begin(world, "198.51.100.7")
    for _ in range(4):
        thief.submit("/second-factor", code="000000")
    assert not warned(world)
    thief.submit("/second-factor", code="000000")
    [(to, text)] = warned(world)
    assert to == ME and "right password" in text and "http" not in text


def test_nobody_is_told_for_an_address_without_an_account(world: World) -> None:
    attack_account(world, NOBODY)
    sent = len(world.mailbox.messages)
    assert not warned(world) and len(world.mailbox.messages) == sent
    world.open_account(OTHER)
    world.admin("disable", OTHER)
    attack_account(world, OTHER)
    assert not warned(world)


def test_the_emails_leave_a_few_at_a_time(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    told: list[str] = []
    monkeypatch.setattr(
        accounts, "warn_attacked", lambda _, account, known: told.append(str(account))
    )
    many = [str(uuid.uuid4()) for _ in range(5)]
    changes = deque(Change(ACCOUNT_GUESSED, True, name, None) for name in many)
    warn(world.service, changes)
    assert told == many[:3]
    warn(world.service, changes)
    assert told == many
