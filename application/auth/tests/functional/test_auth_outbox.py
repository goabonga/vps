# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The emails that wait in the database: none is lost, none says who has an account."""

import json
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest
from auth_world import ME, PASSWORD, Browser, World
from sqlalchemy import Engine, event, select

from vps_auth import accounts, outbox, sending
from vps_auth.emails import Email
from vps_auth.models import WaitingEmail
from vps_auth.outbox import Message
from vps_auth.sending import Sender
from vps_auth.service import EVENTS, Service
from vps_auth.web import pages

# As long as ME: what is encrypted has the length of what it was.
NEW, NOBODY = "new@mail.test", "xy@mail.test"
NEXT = "another long sentence"


class Down(ConnectionError):
    """What the server of emails says while it is down."""


@pytest.fixture
def held(world: World) -> World:
    """The emails wait until the test sends them."""
    world.mailbox.messages.clear()
    world.mailbox.names.clear()
    world.delivers = False
    return world


@pytest.fixture
def down(held: World, monkeypatch: pytest.MonkeyPatch) -> Callable[[], None]:
    """The server of emails answers nothing, until this is called."""

    def refuse(*_: Any) -> None:
        raise Down

    monkeypatch.setattr(type(held.mailbox), "send", refuse)
    return monkeypatch.undo


def waiting(world: World) -> list[WaitingEmail]:
    with world.service.sessions() as db:
        return list(db.scalars(select(WaitingEmail).order_by(WaitingEmail.written_at)))


def ask(world: World, email: str = ME, path: str = "/recover") -> Any:
    answer = world.browser("198.51.100.9").submit(path, email=email)
    assert answer.status_code == 200
    return answer


def change_password(browser: Browser) -> Any:
    form = {"current": PASSWORD, "password": NEXT}
    return browser.submit("/account/password", "/account", **form)


def failed(kind: str = "mail-failed") -> float:
    value: float = EVENTS.labels(kind)._value.get()
    return value


def tell(world: World, name: str) -> None:
    message = Message(ME, world.account().id, Email(name, "text", "html"))
    with world.service.sessions.begin() as db:
        outbox.put(world.service, db, message)


def receivers(world: World) -> list[str]:
    return [to for to, _, _ in world.mailbox.messages]


def subjects(world: World) -> list[str]:
    return [subject for _, subject, _ in world.mailbox.messages]


def test_a_restart_loses_no_email(held: World) -> None:
    browser = held.signed_in()
    held.clock.advance(seconds=1)
    change_password(browser)
    ask(held, NEW, "/sign-up")
    assert not held.mailbox.messages and len(waiting(held)) == 3
    # Another process, that only has the database and the settings.
    old = held.service
    held.service = Service(old.settings, old.sessions, old.clock)
    held.deliver()
    assert receivers(held) == [ME, ME, NEW]
    assert "password was changed" in held.mailbox.messages[1][2]
    assert not waiting(held)


def test_one_that_was_being_sent_leaves_again(held: World) -> None:
    ask(held)
    taken = sending.take(held.service)
    assert taken
    sending.read(held.service, taken)
    # The process ends here. For a while, the email may still be on its way.
    held.deliver()
    assert not held.mailbox.messages
    held.clock.advance(minutes=5)
    held.deliver()
    assert receivers(held) == [ME]
    assert held.mailbox.names[0][0] == taken.name.hex


def test_one_that_left_twice_has_one_name(
    held: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The process ended before it wrote that the email had left."""
    ask(held)
    with monkeypatch.context() as patch:
        patch.setattr(sending, "finish", lambda *_: None)
        held.deliver()
    held.clock.advance(minutes=6)
    held.deliver()
    first, second = held.mailbox.names
    assert first == second
    assert held.mailbox.messages[0] == held.mailbox.messages[1]


def test_a_server_that_comes_back_gets_everything(
    held: World, down: Callable[[], None]
) -> None:
    before = failed()
    change_password(held.signed_in())
    ask(held)
    held.deliver()
    assert {row.why for row in waiting(held)} == {"Down"}
    # Not again at once.
    held.deliver()
    assert {row.tries for row in waiting(held)} == {1}
    held.clock.advance(seconds=31)
    held.deliver()
    assert {row.tries for row in waiting(held)} == {2}
    down()
    held.deliver()
    assert not held.mailbox.messages
    held.clock.advance(minutes=3)
    held.deliver()
    assert receivers(held) == [ME] * 3 and not waiting(held)
    assert failed() == before
    path = held.last_link(ME)
    answer = held.browser().submit("/link", path, password=PASSWORD)
    assert answer.status_code == 200, answer.text


def test_a_try_ends_no_link_that_arrived(
    held: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The server took the email, and its answer was lost."""
    send = type(held.mailbox).send

    def lose(*arguments: Any) -> None:
        send(*arguments)
        raise Down

    monkeypatch.setattr(type(held.mailbox), "send", lose)
    ask(held, NEW, "/sign-up")
    held.deliver()
    first = held.last_link(NEW)
    held.clock.advance(minutes=1)
    held.deliver()
    assert len(held.mailbox.messages) == 2 and held.last_link(NEW) == first
    answer = held.browser().submit("/link", first, password=PASSWORD)
    assert answer.status_code == 200, answer.text
    # It has served: nobody needs it a third time.
    held.clock.advance(minutes=10)
    held.deliver()
    assert len(held.mailbox.messages) == 2 and not waiting(held)


def test_a_link_leaves_until_it_ends(
    held: World, down: Callable[[], None], caplog: pytest.LogCaptureFixture
) -> None:
    before = failed()
    ask(held)
    for _ in range(59):
        held.deliver()
        held.clock.advance(minutes=1)
    (row,) = waiting(held)
    assert 4 <= row.tries <= 6
    held.clock.advance(minutes=1)
    held.deliver()
    assert not waiting(held) and failed() == before + 1
    lines = [
        json.loads(item.message) for item in caplog.records if "mail-" in item.message
    ]
    assert lines[-1] == {"event": "mail-failed", "why": "Down"}
    assert ME not in caplog.text and "token=" not in caplog.text


def test_a_warning_is_tried_for_days(held: World, down: Callable[[], None]) -> None:
    before = failed()
    held.signed_in()
    for _ in range(71):
        held.deliver()
        held.clock.advance(hours=1)
    (row,) = waiting(held)
    assert row.tries > 60 and failed() == before
    held.clock.advance(hours=1)
    held.deliver()
    assert not waiting(held) and failed() == before + 1


def test_one_that_is_late_is_counted_once(
    held: World, down: Callable[[], None], caplog: pytest.LogCaptureFixture
) -> None:
    """Long before it is given up, and not for a server that only restarts."""
    before, given_up = failed("mail-late"), failed()
    held.signed_in()
    held.deliver()
    held.clock.advance(seconds=31)
    held.deliver()
    assert failed("mail-late") == before
    for _ in range(5):
        held.clock.advance(minutes=3)
        held.deliver()
    assert failed("mail-late") == before + 1 and failed() == given_up
    assert '{"event": "mail-late", "why": "Down"}' in caplog.messages


def test_two_processes_send_each_one_once(held: World) -> None:
    for number in range(30):
        tell(held, str(number))
    others = [replace(held.service, mail_waits=threading.Event()) for _ in "ab"]
    senders = [Sender(service) for service in others]
    start = threading.Barrier(2)

    def work(sender: Sender) -> None:
        start.wait(10)
        while sender.turn():
            pass

    threads = [threading.Thread(target=work, args=(item,)) for item in senders]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(subjects(held), key=int) == [str(number) for number in range(30)]


def test_one_that_is_late_does_not_finish_for_another(held: World) -> None:
    tell(held, "slow")
    slow = sending.take(held.service)
    held.clock.advance(minutes=6)
    other = sending.take(held.service)
    assert slow and other and slow.name == other.name
    assert sending.read(held.service, slow) is None
    sending.finish(held.service, slow, "Down")
    assert waiting(held)[0].why is None
    sending.finish(held.service, other, "")
    assert not waiting(held)


def test_the_warnings_leave_first(held: World) -> None:
    ask(held, NEW, "/sign-up")
    held.clock.advance(seconds=1)
    tell(held, "a warning")
    held.deliver()
    assert subjects(held)[0] == "a warning" and len(subjects(held)) == 2


def test_strangers_do_not_fill_the_table(
    held: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(outbox, "MOST_ASKED", 2)
    before = failed()
    answers = {
        ask(held, f"a{number}@mail.test", "/sign-up").text.count("sent")
        for number in range(4)
    }
    # Whoever asks sees no difference.
    assert len(answers) == 1
    assert len(waiting(held)) == 2 and failed() == before + 2
    tell(held, "a warning")
    held.deliver()
    assert subjects(held)[0] == "a warning"


def test_one_account_does_not_fill_the_table(
    held: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(outbox, "MOST_TOLD", 2)
    before = failed()
    for _ in range(3):
        tell(held, "mine")
    assert len(waiting(held)) == 2 and failed() == before + 1
    # Its owner can still act, and the others are still told.
    assert "Your password was changed" in change_password(held.signed_in()).text
    held.admin("invite", NEW)
    with held.service.sessions.begin() as db:
        message = Message(NEW, None, Email("other", "", ""))
        outbox.put(held.service, db, message)
    assert len(waiting(held)) == 3


def test_a_change_that_fails_tells_nothing(
    held: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    browser = held.signed_in()
    held.deliver()
    held.mailbox.messages.clear()
    count = pages.count_codes

    def fail(*arguments: Any) -> Any:
        assert waiting_in(arguments[0]) == 1
        raise RuntimeError

    def waiting_in(db: Any) -> int:
        return len(db.scalars(select(WaitingEmail)).all())

    monkeypatch.setattr(pages, "count_codes", fail)
    with pytest.raises(RuntimeError):
        held.add_totp(browser)
    monkeypatch.setattr(pages, "count_codes", count)
    held.deliver()
    assert held.account().totp is None
    assert not waiting(held) and not held.mailbox.messages


def test_a_change_that_cannot_be_told_is_not_made(
    held: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    browser, known = held.signed_in(), held.account().password

    def fail(*_: Any, **__: Any) -> None:
        raise RuntimeError

    monkeypatch.setattr(outbox, "write", fail)
    with pytest.raises(RuntimeError):
        change_password(browser)
    assert held.account().password == known


def test_the_emails_of_an_account_go_with_it(held: World) -> None:
    browser = held.signed_in()
    browser.submit("/account/addresses", email=NEW)
    ask(held)
    assert len(waiting(held)) == 3
    browser.submit("/account/delete", "/account", email=ME)
    held.deliver()
    # It is told, and nothing else leaves: neither the warning nor a link.
    assert receivers(held) == [ME]
    assert "deleted" in held.mailbox.messages[0][2]
    assert not waiting(held)


@contextmanager
def statements(world: World) -> Iterator[list[str]]:
    engine: Engine = world.service.sessions.kw["bind"]
    heard: list[str] = []

    def hear(_: Any, __: Any, statement: str, *___: Any) -> None:
        heard.append(statement)

    event.listen(engine, "before_cursor_execute", hear)
    try:
        yield heard
    finally:
        event.remove(engine, "before_cursor_execute", hear)


def shape(row: WaitingEmail) -> tuple[Any, ...]:
    lasts = row.expires_at - row.written_at
    return row.account_id, row.asked, len(row.sealed), row.tries, lasts, row.why


@pytest.mark.parametrize("path", ["/recover", "/sign-up"])
def test_an_unknown_address_makes_the_same_work(held: World, path: str) -> None:
    """The same statements before the answer, and the same line in the table."""
    seen = []
    for email in (ME, NOBODY):
        browser = held.browser("198.51.100.9")
        browser.get(path)
        with statements(held) as heard:
            browser.submit(path, email=email)
        rows = waiting(held)
        seen.append((heard, [shape(row) for row in rows]))
        held.deliver()
    assert seen[0] == seen[1]
    assert len(seen[0][1]) == 1


def test_the_address_of_somebody_else_makes_the_same_work(held: World) -> None:
    held.admin("invite", NOBODY)
    held.open_account(NEW)
    browser, seen = held.signed_in(), []
    held.deliver()
    for email in (NEW, NOBODY):
        with statements(held) as heard:
            browser.submit("/account/addresses", email=email)
        (row,) = waiting(held)
        about, *rest = shape(row)
        assert about == held.account().id
        rest[1] -= len(email)
        exported = browser.submit("/account/export", "/account").json()
        seen.append((heard, rest, len(exported["waiting_emails"])))
        held.deliver()
        browser.submit("/account/addresses/remove", "/account/addresses", email=email)
    assert seen[0] == seen[1]
    first, second = (text for *_, text in held.mailbox.messages[-2:])
    assert "/link?token=" not in first and "/link?token=" in second


def test_no_connection_is_held_while_an_email_leaves(
    held: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    pool: Any = held.service.sessions.kw["bind"].pool
    send, held_then = type(held.mailbox).send, []

    def look(*arguments: Any) -> None:
        held_then.append(pool.checkedout())
        send(*arguments)

    monkeypatch.setattr(type(held.mailbox), "send", look)
    change_password(held.signed_in())
    ask(held)
    held.deliver()
    assert held_then == [0, 0, 0]


def test_without_a_server_nothing_piles_up(held: World) -> None:
    before = failed()
    ask(held)
    held.signed_in()
    known = held.service.settings
    settings = replace(known, mail=None)
    held.service = replace(held.service, settings=settings)
    held.public.state.service = held.public.state.kept = held.service
    held.signed_in()
    held.admin("reset-factors", ME)
    assert len(waiting(held)) == 2
    # What waited before is still there if the settings come back, but not for ever.
    held.deliver()
    assert [row.tries for row in waiting(held)] == [0, 0]
    held.clock.advance(hours=1)
    held.deliver()
    assert len(waiting(held)) == 1 and failed() == before + 1
    held.clock.advance(days=3)
    held.deliver()
    assert not waiting(held) and failed() == before + 2


def test_a_command_leaves_its_emails_to_the_service(held: World) -> None:
    assert held.admin("reset-factors", ME) == "done"
    assert not held.mailbox.messages
    held.deliver()
    assert "removed by who administers" in held.mailbox.messages[0][2]


def test_the_export_says_that_emails_wait(held: World) -> None:
    held.signed_in()
    (line,) = json.loads(held.admin("export", ME))["waiting_emails"]
    assert set(line) == {"written_at", "expires_at"}


def test_the_threads_send_what_is_written(held: World) -> None:
    """At once, also when the server refused the one before."""
    left = threading.Event()
    send = type(held.mailbox).send

    def leave(*arguments: Any) -> None:
        send(*arguments)
        left.set()

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(type(held.mailbox), "send", leave)
        patch.setattr(sending, "EVERY", 60)
        sender = Sender(held.service)
        sender.start()
        try:
            for name in ("first", "second"):
                left.clear()
                tell(held, name)
                assert left.wait(10)
        finally:
            sender.stop()
    assert subjects(held) == ["first", "second"]


def test_a_stop_keeps_what_did_not_leave(
    held: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    free, begun = threading.Event(), threading.Event()

    def hang(*_: Any) -> None:
        begun.set()
        free.wait(20)
        raise Down

    monkeypatch.setattr(type(held.mailbox), "send", hang)
    monkeypatch.setattr(sending, "STOPS_IN", 0.2)
    sender = Sender(held.service)
    tell(held, "a warning")
    sender.start()
    try:
        assert begun.wait(10)
        sender.stop()
        assert len(waiting(held)) == 1
    finally:
        free.set()
        for thread in sender.threads:
            thread.join(10)


def test_a_database_that_does_not_answer_stops_no_thread(
    held: World, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    take, calls, left = sending.take, [], threading.Event()

    def fail_once(service: Service) -> Any:
        calls.append(1)
        if len(calls) <= sending.THREADS:
            raise RuntimeError
        left.set()
        return take(service)

    monkeypatch.setattr(sending, "take", fail_once)
    monkeypatch.setattr(sending, "EVERY", 0.05)
    sender = Sender(held.service)
    sender.start()
    try:
        assert left.wait(10)
    finally:
        sender.stop()
    assert '"mail-not-read"' in caplog.text


def test_the_wait_is_longer_each_time() -> None:
    waits = [sending.wait_after(tries) for tries in range(1, 80)]
    assert waits[:5] == [timedelta(seconds=30 * 4**n) for n in range(4)] + [
        timedelta(hours=1)
    ]
    assert waits == sorted(waits) and waits[-1] == timedelta(hours=1)
    assert outbox.LASTS > accounts.LINK_LASTS
