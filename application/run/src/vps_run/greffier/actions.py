# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The list of the actions whose tags are read, reviewed in this repository."""

import re
from importlib.resources import files

NAME = re.compile(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}")


def followed_actions() -> list[str]:
    lines = files(__package__).joinpath("actions.txt").read_text().splitlines()
    names = [line for line in lines if line and not line.startswith("#")]
    for name in names:
        if not NAME.fullmatch(name):
            raise ValueError(f"not the name of a repository: {name}")
    return names
