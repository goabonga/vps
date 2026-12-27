# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""The English names of what is measured, which the public service only names in French.

They are ours, not official. names.tsv holds the most frequent ones, by the codes of the national
database: the others keep their official name.
"""

from functools import cache
from pathlib import Path


@cache
def names() -> dict[str, str]:
    lines = Path(__file__).with_name("names.tsv").read_text("utf-8").splitlines()
    return dict(line.split("\t", 1) for line in lines)


def english(code: str) -> str:
    """The name of a code, or nothing."""
    return names().get(code, "")
