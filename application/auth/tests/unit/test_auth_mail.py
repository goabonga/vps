# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The emails: off until every setting is there, and never in clear."""

import socketserver
import ssl
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import trustme

from vps_auth.mail import MailServer, compose


def test_the_mail_is_off_until_all_of_it_is_there(tmp_path: Path) -> None:
    assert MailServer.read(tmp_path) is None
    values = {"host": "mail.test", "port": "587", "from": "a@b.test"}
    for name, value in values.items():
        (tmp_path / name).write_text(value)
    with pytest.raises(ValueError, match="username, password missing"):
        MailServer.read(tmp_path)
    for name in ("username", "password"):
        (tmp_path / name).write_text("secret\n")
    found = MailServer.read(tmp_path)
    assert found
    assert (found.port, found.password) == (587, "secret")
    assert "password" not in repr(found)


class SmtpServer(socketserver.ThreadingTCPServer):
    """Just enough of a mail server, that says what it was told."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, context: ssl.SSLContext | None) -> None:
        super().__init__(("127.0.0.1", 0), SmtpSession)
        self.context = context
        self.clear: list[str] = []
        self.encrypted: list[str] = []


class SmtpSession(socketserver.StreamRequestHandler):
    server: SmtpServer

    def handle(self) -> None:
        heard, stream, in_data = self.server.clear, self.rfile, False
        connection: Any = self.connection

        def say(text: str) -> None:
            connection.sendall(text.encode() + b"\r\n")

        say("220 ready")
        while line := stream.readline().decode().strip("\r\n"):
            heard.append(line)
            word = line.upper().split(" ")[0]
            if in_data:
                in_data = line != "."
                if not in_data:
                    say("250 kept")
                while in_data and (more := stream.readline().decode()) == "\r\n":
                    heard.append("")
                    del more
            elif word == "EHLO":
                offers = heard is self.server.clear and self.server.context
                say("250-hello")
                say("250 STARTTLS" if offers else "250 AUTH PLAIN")
            elif word == "STARTTLS" and self.server.context:
                say("220 go")
                try:
                    connection = self.server.context.wrap_socket(
                        connection, server_side=True
                    )
                except (ssl.SSLError, OSError):
                    return
                heard, stream = self.server.encrypted, connection.makefile("rb")
            elif word == "AUTH":
                say("235 welcome")
            elif word == "DATA":
                say("354 go on")
                in_data = True
            elif word == "QUIT":
                say("221 bye")
                return
            else:
                say("250 ok")


@pytest.fixture
def start_smtp() -> Iterator[Callable[[ssl.SSLContext | None], SmtpServer]]:
    servers = []

    def start(context: ssl.SSLContext | None) -> SmtpServer:
        server = SmtpServer(context)
        servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def server_context(authority: trustme.CA, name: str) -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    authority.issue_cert(name).configure_cert(context)
    return context


def test_an_email_only_goes_in_tls(start_smtp: Any, tmp_path: Path) -> None:
    authority = trustme.CA()
    known = tmp_path / "ca.pem"
    authority.cert_pem.write_to_path(known)

    def mail(server: SmtpServer, trusted: str | None = str(known)) -> MailServer:
        port = server.server_address[1]
        return MailServer("127.0.0.1", port, "a@auth.test", "me", "secret", trusted)

    good = start_smtp(server_context(authority, "127.0.0.1"))
    mail(good).send("b@mail.test", "Hello", "The link")
    assert any("Hello" in line for line in good.encrypted)
    assert not any("AUTH" in line for line in good.clear)

    wrong_name = start_smtp(server_context(authority, "other.test"))
    with pytest.raises(ssl.SSLCertVerificationError):
        mail(wrong_name).send("b@mail.test", "Hello", "The link")
    with pytest.raises(ssl.SSLCertVerificationError):
        mail(good, None).send("b@mail.test", "Hello", "The link")
    without = start_smtp(None)
    with pytest.raises(Exception, match="STARTTLS"):
        mail(without).send("b@mail.test", "Hello", "The link")
    for server in (wrong_name, without):
        assert not any(line.startswith(("AUTH", "MAIL")) for line in server.clear)


def test_an_email_has_a_date_and_a_name() -> None:
    first, second = (
        compose("Us <a@auth.test>", "b@mail.test", "Hello", "Text") for _ in "ab"
    )
    assert first["Date"]
    assert first["Message-ID"].endswith("@auth.test>")
    assert first["Message-ID"] != second["Message-ID"]


@pytest.mark.parametrize("place", range(3))
def test_a_header_has_one_line(place: int) -> None:
    values = ["a@auth.test", "b@mail.test", "Hello"]
    values[place] += "\r\nBcc: other@mail.test"
    sender, to, subject = values
    with pytest.raises(ValueError, match="linefeed"):
        compose(sender, to, subject, "Text")
