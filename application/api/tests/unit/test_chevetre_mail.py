# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the emails, with a small SMTP server in a thread."""

import email.policy
import socket
import ssl
import threading
from collections.abc import Callable, Iterator
from email import message_from_bytes
from pathlib import Path

import pytest
import trustme

from vps_api.chevetre.mail import DirectoryMailer, SmtpMailer, compose, mailer_of
from vps_api.chevetre.settings import Settings, Smtp

SENDER = "Chevetre <no-reply@shop.example>"
TEXT = "https://shop.example/é\n"
HTML = '<!doctype html><a href="https://shop.example/é">Your link</a>\n'


class Server:
    """Accepts one message, and keeps what it was sent before and after STARTTLS."""

    def __init__(self, authority: trustme.CA) -> None:
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        authority.issue_cert("localhost").configure_cert(self.context)
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port: int = self.listener.getsockname()[1]
        self.clear: list[bytes] = []
        self.hidden: list[bytes] = []
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self) -> None:
        connection: socket.socket = self.listener.accept()[0]
        connection.sendall(b"220 ready\r\n")
        kept = self.clear
        file = connection.makefile("rb")
        body = False
        try:
            while line := file.readline():
                kept.append(line)
                if body:
                    if line == b".\r\n":
                        body = False
                        connection.sendall(b"250 kept\r\n")
                    continue
                command = line[:4].upper()
                if command == b"EHLO":
                    offer = b"AUTH PLAIN" if kept is self.hidden else b"STARTTLS"
                    connection.sendall(b"250-shop\r\n250 " + offer + b"\r\n")
                elif command == b"STAR":
                    connection.sendall(b"220 go\r\n")
                    connection = self.context.wrap_socket(connection, server_side=True)
                    file = connection.makefile("rb")
                    kept = self.hidden
                elif command == b"AUTH":
                    connection.sendall(b"235 welcome\r\n")
                elif command == b"DATA":
                    body = True
                    connection.sendall(b"354 go\r\n")
                elif command == b"QUIT":
                    connection.sendall(b"221 bye\r\n")
                    return
                else:
                    connection.sendall(b"250 ok\r\n")
        except OSError:
            # The client did not like the certificate.
            return
        finally:
            connection.close()


@pytest.fixture
def authority() -> trustme.CA:
    return trustme.CA()


@pytest.fixture
def server(authority: trustme.CA) -> Iterator[Server]:
    server = Server(authority)
    yield server
    server.listener.close()


@pytest.fixture
def trust(
    authority: trustme.CA, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Callable[[], None]:
    def trust() -> None:
        authority.cert_pem.write_to_path(tmp_path / "ca.pem")
        monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "ca.pem"))

    return trust


def send(server: Server) -> None:
    smtp = Smtp("localhost", server.port, "starttls", "chevetre", "hunter2")
    SmtpMailer(smtp, SENDER).send("you@customer.example", "Your access", TEXT, HTML)
    server.thread.join(5)


def test_a_message_only_leaves_in_tls(
    server: Server, trust: Callable[[], None]
) -> None:
    trust()
    send(server)

    assert [line[:4] for line in server.clear] == [b"ehlo", b"STAR"]
    text = b"".join(server.hidden)
    assert b"rcpt to:<you@customer.example>" in text
    assert b"Message-ID: <" in text and b"@shop.example>" in text


def test_a_server_that_cannot_prove_its_name_gets_nothing(
    server: Server, caplog: pytest.LogCaptureFixture
) -> None:
    send(server)

    assert server.hidden == []
    assert "an email was not sent" in caplog.text
    # The log is not a place for the addresses.
    assert "customer.example" not in caplog.text


def test_a_message_of_development_is_a_file_of_its_user(tmp_path: Path) -> None:
    mailer = DirectoryMailer(tmp_path / "mail", SENDER)

    mailer.send("you@customer.example", "Your link", TEXT, HTML)

    (path,) = (tmp_path / "mail").iterdir()
    assert path.stat().st_mode & 0o777 == 0o600
    message = message_from_bytes(path.read_bytes(), policy=email.policy.default)
    assert message["To"] == "you@customer.example"
    assert message.get_content_type() == "multipart/alternative"
    text, html = message.iter_parts()
    assert (text.get_content_type(), text.get_content()) == ("text/plain", TEXT)
    assert (html.get_content_type(), html.get_content()) == ("text/html", HTML)


def test_a_header_refuses_a_second_line() -> None:
    another = "Your link\r\nBcc: other@customer.example"

    with pytest.raises(ValueError, match="linefeed"):
        compose(SENDER, "you@customer.example", another, TEXT, HTML)
    with pytest.raises(ValueError, match="linefeed"):
        compose(SENDER, another, "Your link", TEXT, HTML)


def test_without_a_setting_nothing_is_sent(caplog: pytest.LogCaptureFixture) -> None:
    mailer_of(Settings()).send("you@customer.example", "Your link", "secret", "secret")

    assert "there is no SMTP_HOST" in caplog.text
    assert "customer.example" not in caplog.text
    assert "secret" not in caplog.text
