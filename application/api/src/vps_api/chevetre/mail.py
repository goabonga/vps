# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The emails, each in plain text and in HTML. Without any setting, none is sent.

Nothing of a message is ever logged: neither its address, nor its link.
"""

import logging
import os
import smtplib
import ssl
import time
import uuid
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from pathlib import Path
from typing import Protocol

from vps_api.chevetre.settings import Settings, Smtp

logger = logging.getLogger("uvicorn.error")


class Mailer(Protocol):
    def send(self, to: str, subject: str, text: str, html: str) -> None:
        """Never fails: it runs after the answer, and says in the log that it could not."""
        ...


def compose(sender: str, to: str, subject: str, text: str, html: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = to
    message["Subject"] = subject
    message["Date"] = formatdate()
    domain = parseaddr(sender)[1].rpartition("@")[2]
    message["Message-ID"] = make_msgid(domain=domain or "localhost")
    message["Auto-Submitted"] = "auto-generated"
    # A reader shows the last version that it knows: the text comes first.
    message.set_content(text)
    message.add_alternative(html, subtype="html")
    return message


class SmtpMailer:
    def __init__(self, smtp: Smtp, sender: str) -> None:
        self.smtp = smtp
        self.sender = sender

    def connect(self) -> smtplib.SMTP:
        smtp = self.smtp
        if smtp.security == "tls":
            context = ssl.create_default_context()
            return smtplib.SMTP_SSL(smtp.host, smtp.port, timeout=15, context=context)
        client = smtplib.SMTP(smtp.host, smtp.port, timeout=15)
        if smtp.security == "starttls":
            client.starttls(context=ssl.create_default_context())
        return client

    def send(self, to: str, subject: str, text: str, html: str) -> None:
        try:
            with self.connect() as client:
                if self.smtp.user:
                    client.login(self.smtp.user, self.smtp.password)
                client.send_message(compose(self.sender, to, subject, text, html))
        except (OSError, smtplib.SMTPException) as error:
            # An answer of the server may repeat the address.
            logger.error("an email was not sent: %s", type(error).__name__)


class DirectoryMailer:
    """For development: a file for each message, that only its user reads."""

    def __init__(self, directory: Path, sender: str) -> None:
        self.directory = directory
        self.sender = sender

    def send(self, to: str, subject: str, text: str, html: str) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        # In the order of the messages.
        name = f"{time.time_ns()}-{uuid.uuid4().hex[:6]}.eml"
        path = self.directory / name
        content = compose(self.sender, to, subject, text, html).as_bytes()
        with os.fdopen(
            os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
        ) as file:
            file.write(content)


class NoMailer:
    def send(self, to: str, subject: str, text: str, html: str) -> None:
        logger.error("an email was not sent: there is no SMTP_HOST")


def mailer_of(settings: Settings) -> Mailer:
    if settings.smtp:
        return SmtpMailer(settings.smtp, settings.mail_from)
    if settings.mail_directory:
        return DirectoryMailer(settings.mail_directory, settings.mail_from)
    return NoMailer()
