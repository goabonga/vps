# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The errors that the specifications name."""


class ProtocolError(Exception):
    """An error for the client: its code is one of the specification (RFC 6749, 5.2)."""

    def __init__(self, code: str, description: str, status: int = 400) -> None:
        super().__init__(f"{code}: {description}")
        self.code = code
        self.description = description
        self.status = status


class Untrusted(Exception):
    """A request that must not lead back to the client: its address is not known.

    Sending the browser there would make this server an open redirector (RFC 6749, 4.1.2.1).
    """
