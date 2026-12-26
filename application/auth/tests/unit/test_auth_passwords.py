# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""How the passwords are chosen and kept."""

import threading
import time

import pytest

from vps_auth import passwords
from vps_auth.passwords import Busy, Passwords, refusal


def test_a_password_is_kept_with_argon2id() -> None:
    known = Passwords()
    kept = known.hash("correct horse battery")
    assert kept.startswith("$argon2id$v=19$m=32768,t=3,p=1$")
    assert known.matches("correct horse battery", kept)
    assert not known.matches("correct horse batterY", kept)
    assert not known.matches("nobody has this password", None)
    assert not known.matches("a" * 10_000_000, kept)
    # The same characters, written in two ways.
    assert known.matches("Ame\u0301lie is here", known.hash("Am\u00e9lie is here"))


def test_only_some_passwords_are_checked_at_the_same_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each one takes 32 MiB: more of them would end the process."""
    known = Passwords()
    now, most = 0, 0
    guard = threading.Lock()

    class Slow:
        def hash(self, _: str) -> str:
            nonlocal now, most
            with guard:
                now += 1
                most = max(most, now)
            time.sleep(0.02)
            with guard:
                now -= 1
            return ""

    monkeypatch.setattr(known, "hasher", Slow())
    threads = [threading.Thread(target=known.hash, args=("a",)) for _ in range(10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert most == passwords.AT_ONCE

    monkeypatch.setattr(passwords, "WAIT", 0.01)
    with known.place(), known.place(), pytest.raises(Busy):
        known.hash("a")


@pytest.mark.parametrize(
    "password",
    [
        "short",
        "a" * 129,
        "aaaaaaaaaaaaaaaa",
        "123456789012",
        "abcdefghijklm",
        "password1234",
        "somebody@mail.test",
        "somebody-2026",
    ],
)
def test_a_weak_password_is_refused(password: str) -> None:
    assert refusal(password, "somebody@mail.test")


def test_a_long_password_needs_no_symbol() -> None:
    assert refusal("four plain words here", "somebody@mail.test") is None


def test_a_long_line_is_refused_at_once() -> None:
    """Each request that waits holds a thread, that the others need."""
    known = Passwords()
    refused: list[float] = []

    def ask() -> None:
        began = time.monotonic()
        try:
            known.matches("a", None)
        except Busy:
            refused.append(time.monotonic() - began)

    with known.place(), known.place():
        threads = [threading.Thread(target=ask) for _ in range(passwords.LINE + 5)]
        for thread in threads:
            thread.start()
        end = time.monotonic() + 5
        while len(refused) < 5 and time.monotonic() < end:
            time.sleep(0.01)
        assert max(refused) < 1
    for thread in threads:
        thread.join()
    # The others had their turn, and every place is free again.
    assert len(refused) == 5
    assert not known.matches("a", None)
