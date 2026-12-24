# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The templates of the emails, and how one is made.

An email is `<name>.txt`, with its subject and what both versions say, and `<name>.mjml`, which
`make emails` compiles into `<name>.html`. The service only reads the text and the HTML.
"""

from pathlib import Path
from typing import NamedTuple

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

TEMPLATES = Environment(
    loader=FileSystemLoader(Path(__file__).parent),
    # Only the HTML: nothing is escaped in a plain text.
    autoescape=select_autoescape(["html"]),
    undefined=StrictUndefined,
    trim_blocks=True,
    keep_trailing_newline=True,
)


class Email(NamedTuple):
    subject: str
    text: str
    html: str


def render(name: str, **values: object) -> Email:
    text = TEMPLATES.get_template(f"{name}.txt").make_module(values)
    # What the text sets, such as its subject, is for the HTML too.
    said = {key: value for key, value in vars(text).items() if key[0] != "_"}
    html = TEMPLATES.get_template(f"{name}.html").render(values | said)
    return Email(said["subject"], str(text), html)
