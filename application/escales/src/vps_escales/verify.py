# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Reads every source again, and says which quotes are no longer there.

    uv run python -m vps_escales.verify list <folder> | curl --config -
    uv run python -m vps_escales.verify check <folder>

For the one who reviews the rules, by hand: curl calls the sites of the projects. A quote that
is gone means that the page changed, so that its rule has to be read again.
"""

import re
import sys
from collections.abc import Iterator
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path

from vps_escales.rules import Application, Evidence, catalogue

QUOTES = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "\u00a0": " "})


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: object) -> None:
        self.hidden += tag in ("script", "style")

    def handle_endtag(self, tag: str) -> None:
        self.hidden -= tag in ("script", "style")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(data)


def plain(text: str) -> str:
    """The words of a page: without marks, with single spaces."""
    parser = _Text()
    parser.feed(text)
    parser.close()
    words = "".join(parser.parts).translate(QUOTES)
    words = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", words)
    return re.sub(r"\s+", " ", re.sub(r"[*`]", "", words)).strip()


def evidence(application: Application) -> Iterator[tuple[str, Evidence]]:
    yield from ((rule.id, rule) for rule in application.rules())
    if application.backup:
        yield "backup", application.backup


def page(folder: Path, url: str) -> Path:
    return folder / f"{sha256(url.encode()).hexdigest()[:16]}.html"


def requests(folder: Path) -> Iterator[str]:
    """What curl has to fetch. A file on GitHub is read raw."""
    yield "location\nfail\nsilent\nshow-error\nmax-time = 60\nrate = 60/m\n"
    applications = catalogue().values()
    sources = {item.source for app in applications for _, item in evidence(app)}
    for url in sorted(sources):
        raw = re.sub(
            r"^https://github\.com/([^/]+/[^/]+)/blob/",
            r"https://raw.githubusercontent.com/\1/",
            url,
        )
        yield f'url = "{raw}"\noutput = "{page(folder, url)}"\n'


def problems(folder: Path) -> Iterator[str]:
    texts: dict[str, str | None] = {}
    for application in catalogue().values():
        for name, item in evidence(application):
            if item.source not in texts:
                file = page(folder, item.source)
                texts[item.source] = plain(file.read_text()) if file.exists() else None
            text = texts[item.source]
            if text is None:
                yield f"{application.id}/{name}: {item.source} was not fetched"
            elif plain(item.quote) not in text:
                yield f"{application.id}/{name}: the quote is not in {item.source}"


def main(arguments: list[str]) -> int:
    match arguments:
        case ["list", folder]:
            print("\n".join(requests(Path(folder))))
            return 0
        case ["check", folder]:
            found = list(problems(Path(folder)))
            print("\n".join([*found, f"{len(found)} problem(s)"]))
            return 1 if found else 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
