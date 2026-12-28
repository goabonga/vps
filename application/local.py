# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""The console and its accounts on this machine, to try them: make run-local.

Everything listens on 127.0.0.1, with secrets that are made now and forgotten at the end. The
accounts are in a database of its own, that is emptied at each start. The emails go nowhere:
they are printed here.
"""

import base64
import json
import os
import secrets
import signal
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from email import message_from_bytes, policy
from pathlib import Path
from typing import Any

import psycopg
import trustme

HERE = Path(__file__).resolve().parent
PAGE, ACCOUNTS = "http://localhost:8001", "http://localhost:8002"
INTERNAL, API = "http://127.0.0.1:8003", "http://127.0.0.1:8004"
DATABASE = "auth_local"


class Mailbox(socketserver.ThreadingTCPServer):
    """What the accounts need of a mail server: TLS, a password that it accepts, and a reader."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, context: ssl.SSLContext) -> None:
        super().__init__(("127.0.0.1", 0), Delivery)
        self.context = context


class Delivery(socketserver.StreamRequestHandler):
    server: Mailbox

    def handle(self) -> None:
        connection: Any = self.connection
        stream: Any = self.rfile

        def say(text: str) -> None:
            connection.sendall(text.encode() + b"\r\n")

        say("220 localhost")
        while line := stream.readline():
            match line.decode().upper().split()[:1]:
                case ["EHLO"]:
                    clear = connection is self.connection
                    say("250-localhost")
                    say("250 STARTTLS" if clear else "250 AUTH PLAIN")
                case ["STARTTLS"]:
                    say("220 go")
                    connection = self.server.context.wrap_socket(
                        connection, server_side=True
                    )
                    stream = connection.makefile("rb")
                case ["AUTH"]:
                    say("235 welcome")
                case ["DATA"]:
                    say("354 go on")
                    content = b""
                    while (part := stream.readline()) not in (b".\r\n", b""):
                        content += part.removeprefix(b".")
                    show(content)
                    say("250 kept")
                case ["QUIT"]:
                    say("221 bye")
                    return
                case _:
                    say("250 ok")


def show(content: bytes) -> None:
    message = message_from_bytes(content, policy=policy.default)
    body = message.get_body(("plain",))
    text = body.get_content() if body else ""
    head = f"To: {message['to']}\nSubject: {message['subject']}"
    print(f"\n--- an email ---\n{head}\n\n{text}\n---\n", flush=True)


def write(folder: Path, files: dict[str, str]) -> Path:
    folder.mkdir()
    for name, content in files.items():
        (folder / name).write_text(content)
    return folder


def wait(url: str, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 120
    while process.poll() is None and time.monotonic() < deadline:
        try:
            urllib.request.urlopen(url, timeout=5).close()  # noqa: S310
            return
        except (urllib.error.URLError, OSError):
            time.sleep(0.2)
    raise SystemExit(f"{url} does not answer")


def empty_database(url: str) -> str:
    """The address of a new database, on the server of this one."""
    deadline = time.monotonic() + 60
    while True:
        try:
            with psycopg.connect(url, autocommit=True) as connection:
                connection.execute(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)")
                connection.execute(f"CREATE DATABASE {DATABASE}")
            return f"{url.rpartition('/')[0]}/{DATABASE}"
        except psycopg.OperationalError:
            if time.monotonic() > deadline:
                raise SystemExit(f"{url} does not answer") from None
            time.sleep(0.5)


def main() -> None:
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    processes: list[subprocess.Popen[bytes]] = []

    def start(*command: str, **more: str) -> subprocess.Popen[bytes]:
        environment = {**os.environ, **more}
        process = subprocess.Popen(  # noqa: S603
            [sys.executable, "-m", *command], cwd=HERE, env=environment
        )
        processes.append(process)
        return process

    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        authority = trustme.CA()
        authority.cert_pem.write_to_path(folder / "ca.crt")
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        authority.issue_cert("localhost").configure_cert(context)
        mailbox = Mailbox(context)
        threading.Thread(target=mailbox.serve_forever, daemon=True).start()

        mail = {
            "host": "localhost",
            "port": str(mailbox.server_address[1]),
            "from": "accounts@localhost.test",
            "username": "local",
            "password": secrets.token_urlsafe(),
        }
        known = {name: secrets.token_urlsafe(32) for name in ("vps-ssr", "vps-api")}
        clients = [
            {
                "id": "vps-ssr",
                "name": "The console",
                "redirect_uris": [f"{PAGE}/sign-in/back"],
                "post_logout_redirect_uris": [f"{PAGE}/"],
                "backchannel_logout_uri": f"{PAGE}/sign-in/ended",
                "audiences": ["vps-api"],
                "scopes": ["openid", "roles"],
                "first_party": True,
                "authorization_challenge": True,
                "sign_up_uri": f"{PAGE}/",
            },
            {"id": "vps-api", "name": "The api", "roles": ["admin"]},
        ]
        settings = {"product_name": "Local accounts", "sign_up": True}
        keys = {
            name: base64.b64encode(secrets.token_bytes(32)).decode()
            for name in ("accounts", "sessions")
        }
        write(folder / "mail", mail)
        write(folder / "clients", known)
        write(folder / "keys", keys)
        (folder / "settings.json").write_text(
            json.dumps({**settings, "clients": clients})
        )

        server = os.environ.get("DATABASE_URL", "postgresql://vps@127.0.0.1:5432/vps")
        accounts = {
            "DATABASE_URL": empty_database(server),
            "AUTH_ISSUER": ACCOUNTS,
            "AUTH_PORT": ACCOUNTS.rpartition(":")[2],
            "AUTH_INTERNAL_PORT": INTERNAL.rpartition(":")[2],
            "AUTH_ENCRYPTION_KEYS_FILE": str(folder / "keys" / "accounts"),
            "AUTH_SETTINGS": str(folder / "settings.json"),
            "AUTH_CLIENT_SECRETS": str(folder / "clients"),
            "SMTP_DIRECTORY": str(folder / "mail"),
            # Only the accounts trust the mail server of this program.
            "SSL_CERT_FILE": str(folder / "ca.crt"),
        }
        site = {
            "WEB_DIST": "web/dist",
            "SIGN_IN_ISSUER": ACCOUNTS,
            "SIGN_IN_ADDRESS": PAGE,
            "SIGN_IN_SECRET_FILE": str(folder / "clients" / "vps-ssr"),
            "SIGN_IN_KEYS_FILE": str(folder / "keys" / "sessions"),
            "SIGN_IN_ON_PAGE": "true",
            "SIGN_UP": "true",
            "INTERNAL_API_URL": API,
            "REDIS_URL": os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/0"),
        }
        api = {
            "ACCOUNTS_URL": INTERNAL,
            "ACCOUNTS_SECRET_FILE": str(folder / "clients" / "vps-api"),
        }
        migrations = ("alembic", "--config", "auth/alembic.ini", "upgrade", "head")
        serve = ("--log-level", "warning", "--port")
        try:
            if start(*migrations, **accounts).wait():
                raise SystemExit("the migrations failed")
            wait(f"{INTERNAL}/ready", start("vps_auth.main", **accounts))
            for program, variables, url, path in (
                ("vps_api.main:app", api, API, "/api/health"),
                ("vps_ssr.main:app", site, PAGE, "/health"),
            ):
                port = url.rpartition(":")[2]
                wait(url + path, start("uvicorn", program, *serve, port, **variables))
            print(f"\nThe console: {PAGE}\nThe emails are printed here.\n", flush=True)
            while all(process.poll() is None for process in processes[1:]):
                time.sleep(0.5)
            raise SystemExit("one of the services stopped")
        except KeyboardInterrupt:
            pass
        finally:
            for process in processes:
                process.terminate()
            for process in processes:
                process.wait(timeout=30)
            mailbox.shutdown()


if __name__ == "__main__":
    main()
