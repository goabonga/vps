# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The sign-in: this server is the application that the accounts know.

The browser only has the identifier of a session. The tokens stay here, encrypted in Redis, and
only go to the accounts and to the api.
"""


class Unavailable(Exception):
    """The accounts, the sessions or a secret are away: nobody is let in meanwhile."""


class Invalid(Exception):
    """Something that is not what this server, or the accounts, made for this browser."""
