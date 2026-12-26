# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""A mail server for the tests, which delivers nothing: it writes each message in a file, with how it came.

mailserver.py <directory> <address> <port>...
  <directory>  good.pem is shown to who asks for smtp.example.invalid, or for a name that it does
               not have. bad.pem to who asks for untrusted.example.invalid. The messages go to
               messages.jsonl, and the names of the servers that were called to calls.txt
  <port>       465 is in TLS from the start, 587 offers STARTTLS, 25 offers no TLS at all, and
               "587-clear" is the port 587 of a server that does the same
"""

import base64
import json
import socketserver
import ssl
import sys
import threading
from pathlib import Path

DIRECTORY = Path(sys.argv[1])
USER = ["", "sender", "password of the test"]


def context(name):
    made = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    made.load_cert_chain(DIRECTORY / name)
    return made


GOOD, BAD = context("good.pem"), context("bad.pem")


def choose(connection, name, _):
    note(f"TLS {name}")
    if name and name.startswith("untrusted."):
        connection.context = BAD


def note(text):
    with (DIRECTORY / "calls.txt").open("a") as file:
        file.write(text + "\n")


GOOD.sni_callback = choose


class Session(socketserver.BaseRequestHandler):
    def handle(self):
        self.secured, self.user, offered = False, None, self.server.kind
        note(f"connection {offered}")
        try:
            if offered == "465":
                self.secure()
            self.serve(offered == "587")
        except (OSError, ssl.SSLError) as error:
            note(f"broken {type(error).__name__}")

    def secure(self):
        self.request = GOOD.wrap_socket(self.request, server_side=True)
        self.secured = True

    def say(self, *lines):
        self.request.sendall("".join(f"{line}\r\n" for line in lines).encode())

    def serve(self, starttls):
        self.say("220 smtp.example.invalid ESMTP")
        file, message = self.request.makefile("rb"), {}
        while line := file.readline().decode().strip():
            command = line.upper()
            if command.startswith("EHLO"):
                extensions = ["250-smtp.example.invalid"]
                if starttls and not self.secured:
                    extensions.append("250-STARTTLS")
                self.say(*extensions, "250 AUTH PLAIN")
            elif command == "STARTTLS" and starttls:
                self.say("220 go ahead")
                self.secure()
                file = self.request.makefile("rb")
            elif command.startswith("AUTH PLAIN"):
                note(f"password {'in TLS' if self.secured else 'in clear'}")
                self.user = base64.b64decode(line.split()[2]).decode().split("\0")
                self.say("235 welcome" if self.user == USER else "535 wrong password")
            elif command.startswith("MAIL FROM:"):
                message = {"from": line[10:].split(">")[0].strip("< "), "to": []}
                self.say("250 ok" if self.user == USER else "530 who are you?")
            elif command.startswith("RCPT TO:"):
                message["to"].append(line[8:].strip("<> "))
                self.say("250 ok")
            elif command == "DATA":
                self.say("354 go on")
                content = b""
                while (part := file.readline()) not in (b".\r\n", b""):
                    content += part.removeprefix(b".")
                message |= {"tls": self.secured, "port": self.server.kind, "content": content.decode()}
                with (DIRECTORY / "messages.jsonl").open("a") as messages:
                    messages.write(json.dumps(message) + "\n")
                self.say("250 taken")
            elif command == "QUIT":
                self.say("221 bye")
                return
            else:
                self.say("502 unknown")


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


for kind in sys.argv[3:]:
    server = Server((sys.argv[2], int(kind.split("-")[0])), Session)
    server.kind = kind
    threading.Thread(target=server.serve_forever).start()
