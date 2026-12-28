# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Sends the emails that wait in the database, in threads of their own.

An email is taken for a while, then sent, then removed, each time in a transaction of its own:
none is open while the server of emails answers. Several processes can do it together. When one
stops between the sending and the removal, the email leaves twice, with the same Message-ID.
"""

import json
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, func, select, update

from vps_auth import accounts, outbox
from vps_auth.emails import Email
from vps_auth.models import Link, WaitingEmail
from vps_auth.outbox import Message
from vps_auth.service import Service, logger, mail_failed

THREADS = 4
# Seconds between two looks, for what another process wrote, and for what is tried again.
EVERY = 5.0
# How long an email is taken for. More than a server that answers slowly at each step.
TAKEN = timedelta(minutes=5)
# After the first try. Each time four times longer, until the last one.
FIRST_WAIT, LONGEST_WAIT = timedelta(seconds=30), timedelta(hours=1)
# The try, some minutes after the first one, whose failure is counted: before the email is given
# up, which takes days for a warning. Counted once, and not for a server that only restarts.
LATE = 3
# Seconds, for the emails that are being sent when the service stops.
STOPS_IN = 8.0


@dataclass(frozen=True)
class Taken:
    name: UUID
    # Also says whether it is still ours: another process that takes it adds one.
    tries: int


def wait_after(tries: int) -> timedelta:
    return min(FIRST_WAIT * 4 ** min(tries - 1, 10), LONGEST_WAIT)


def take(service: Service) -> Taken | None:
    """The next email, for us only. What tells somebody about their account comes first."""
    now, taken = service.now(), None
    due = select(WaitingEmail).where(WaitingEmail.next_at <= now)
    due = due.with_for_update(skip_locked=True)
    with service.sessions.begin() as db:
        over = due.where(WaitingEmail.expires_at <= now)
        late = [(row, row.why or "Expired") for row in db.scalars(over)]
        for row, _ in late:
            db.delete(row)
        # Without a server of emails, nothing is written: the ones of before wait for it.
        if service.settings.mail:
            order = WaitingEmail.asked, WaitingEmail.next_at
            ready = due.where(WaitingEmail.expires_at > now)
            first = db.scalar(ready.order_by(*order).limit(1))
            if first:
                first.tries += 1
                first.next_at = now + TAKEN
                taken = Taken(first.id, first.tries)
    for _, why in late:
        mail_failed(why)
    return taken


def read(service: Service, taken: Taken) -> tuple[Message, datetime] | None:
    """The email, and when it was written. Nothing when it has no reason to leave any more.

    For what somebody asked, what it says is chosen at the first try, and kept for the others:
    they have the same link.
    """
    with service.sessions.begin() as db:
        row = db.get(WaitingEmail, taken.name, with_for_update=True)
        if row is None or row.tries != taken.tries:
            return None
        content = json.loads(service.unseal(row.sealed, "email", row.id))
        to, link = content["to"], content["link"]
        if link and db.get(Link, accounts.digest_of(link)) is None:
            return None
        if "purpose" not in content:
            email = Email(content["subject"], content["text"], content["html"])
            return Message(to, row.account_id, email, link), row.written_at
        # An email that the version of before wrote names no application.
        more = link or content.get("client", "")
        message = accounts.ANSWERS[content["purpose"]](service, db, to, more)
        if message is None:
            return None
        db.flush()
        if message.link:
            made = db.get_one(Link, accounts.digest_of(message.link))
            row.expires_at = made.expires_at
        row.account_id = message.account
        row.sealed = outbox.seal(service, row.id, outbox.content_of(message))
        return message, row.written_at


def finish(service: Service, taken: Taken, why: str) -> None:
    """Removes what is done. why: it did not leave, and is tried again later."""
    mine = WaitingEmail.id == taken.name, WaitingEmail.tries == taken.tries
    with service.sessions.begin() as db:
        if not why:
            db.execute(delete(WaitingEmail).where(*mine))
            return
        later = service.now() + wait_after(taken.tries)
        next_at = func.least(later, WaitingEmail.expires_at)
        db.execute(update(WaitingEmail).where(*mine).values(next_at=next_at, why=why))
    if taken.tries == LATE:
        mail_failed(why, "mail-late")
        return
    line = {"event": "mail-delayed", "why": why, "tries": taken.tries}
    logger.warning(json.dumps(line))


class Sender:
    """What still waits when it stops is in the database, for the next one."""

    def __init__(self, service: Service) -> None:
        self.service = service
        self.stopping = threading.Event()
        self.threads: list[threading.Thread] = []
        # The threads share one connection: the others are for who waits for an answer.
        self.reading = threading.Lock()

    def start(self) -> None:
        self.threads = [
            threading.Thread(target=self.run, name=f"emails-{number}", daemon=True)
            for number in range(THREADS)
        ]
        for thread in self.threads:
            thread.start()

    def run(self) -> None:
        while not self.stopping.is_set():
            # Before the look: what is written after it is seen by the next one.
            self.service.mail_waits.clear()
            try:
                found = self.turn()
            except Exception as error:
                found, why = False, type(error).__name__
                logger.error(json.dumps({"event": "mail-not-read", "why": why}))
            if not found:
                self.service.mail_waits.wait(EVERY)

    def turn(self) -> bool:
        """Sends one email. Says whether there was one."""
        with self.reading:
            taken = take(self.service)
        if taken is None:
            return False
        # Another thread looks for the next one.
        self.service.mail_waits.set()
        why = self.send(taken)
        with self.reading:
            finish(self.service, taken, why)
        return True

    def send(self, taken: Taken) -> str:
        """Why it did not leave, or nothing."""
        try:
            with self.reading:
                found = read(self.service, taken)
            if found and self.service.settings.mail:
                message, written = found
                self.service.settings.mail.send(
                    message.to, *message.email, taken.name.hex, written
                )
        except Exception as error:
            return type(error).__name__[:60]
        return ""

    def stop(self) -> None:
        self.stopping.set()
        self.service.mail_waits.set()
        until = time.monotonic() + STOPS_IN
        for thread in self.threads:
            thread.join(max(0, until - time.monotonic()))
