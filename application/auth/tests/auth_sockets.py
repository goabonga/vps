# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Requests written by hand, on real sockets."""

import socket
from collections.abc import Callable
from contextlib import closing

Serve = Callable[..., int]
FORM = "Content-Type: application/x-www-form-urlencoded\r\n"


def connect(port: int, content: str = "") -> socket.socket:
    opened = socket.create_connection(("127.0.0.1", port), timeout=10)
    opened.sendall(content.encode())
    return opened


def rest(opened: socket.socket) -> bytes:
    """What comes until the other side closes. A TimeoutError when it does not."""
    content = b""
    with closing(opened):
        try:
            while part := opened.recv(65536):
                content += part
        except ConnectionError:
            pass
    return content


def ask(port: int, path: str, more: str = "") -> int:
    more = more or "X-Forwarded-For: 192.0.2.1\r\n"
    head = f"GET {path} HTTP/1.1\r\nHost: a.test\r\nConnection: close\r\n{more}\r\n"
    content = rest(connect(port, head))
    return int(content.split(b" ")[1]) if content else 0


def is_open(opened: socket.socket) -> bool:
    opened.setblocking(False)
    try:
        while opened.recv(65536):
            pass
        return False
    except BlockingIOError:
        return True
    except ConnectionError:
        return False
