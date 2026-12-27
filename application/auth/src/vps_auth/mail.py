# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Sends the emails, in TLS only."""

import smtplib
import ssl
from dataclasses import dataclass, field
from datetime import datetime
from email.message import EmailMessage
from email.utils import formatdate, parseaddr
from pathlib import Path
from typing import Self

# The files of the secret, with the same names as for the emails of the alerts.
NAMES = ("host", "port", "from", "username", "password")
TIMEOUT = 15


def compose(
    sender: str,
    to: str,
    subject: str,
    text: str,
    html: str,
    name: str,
    written: datetime,
) -> EmailMessage:
    """A header with a line break is refused by EmailMessage.

    name and written are the ones of the email, not of the try: a mailbox that receives it
    twice can tell.
    """
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = sender, to, subject
    # RFC 5322, 3.6: without them, a server adds its own, or takes the message for spam.
    message["Date"] = formatdate(written.timestamp())
    domain = parseaddr(sender)[1].rpartition("@")[2]
    message["Message-ID"] = f"<{name}@{domain or 'localhost'}>"
    message["Auto-Submitted"] = "auto-generated"
    # A reader shows the last version that it knows: the text comes first.
    message.set_content(text)
    message.add_alternative(html, subtype="html")
    return message


@dataclass(frozen=True)
class MailServer:
    host: str
    port: int
    sender: str
    username: str
    password: str = field(repr=False)
    # The authorities of the system, unless a test gives another.
    authority: str | None = None

    @classmethod
    def read(cls, directory: Path) -> Self | None:
        """Nothing without any of the files: the service then runs without emails."""
        files = {name: directory / name for name in NAMES}
        values = {n: p.read_text().strip() for n, p in files.items() if p.is_file()}
        if not any(values.values()):
            return None
        if missing := [name for name in NAMES if not values.get(name)]:
            raise ValueError(f"SMTP_DIRECTORY: {', '.join(missing)} missing")
        if not values["port"].isdecimal():
            raise ValueError("SMTP_DIRECTORY: port is a number")
        return cls(
            host=values["host"],
            port=int(values["port"]),
            sender=values["from"],
            username=values["username"],
            password=values["password"],
        )

    def send(
        self,
        to: str,
        subject: str,
        text: str,
        html: str,
        name: str,
        written: datetime,
    ) -> None:
        """The certificate and its name are checked before anything is said."""
        message = compose(self.sender, to, subject, text, html, name, written)
        context = ssl.create_default_context(cafile=self.authority)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        with self.connect(context) as server:
            server.login(self.username, self.password)
            server.send_message(message)

    def connect(self, context: ssl.SSLContext) -> smtplib.SMTP:
        if self.port == 465:
            return smtplib.SMTP_SSL(self.host, 465, timeout=TIMEOUT, context=context)
        server = smtplib.SMTP(self.host, self.port, timeout=TIMEOUT)
        try:
            # It fails when the server does not offer it: nothing goes in clear.
            server.starttls(context=context)
        except BaseException:
            server.close()
            raise
        return server
