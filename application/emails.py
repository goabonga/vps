# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Compiles the emails of the services: the HTML of each `emails/*.mjml`, beside it.

The HTML is committed, so that neither the images nor `make install` need a compiler. It is still
a template: Jinja puts the values in when an email leaves, and escapes them.

    python emails.py            # writes the HTML
    python emails.py --check    # fails when it is not the one of the sources
"""

import sys
from pathlib import Path

import mrml

ROOT = Path(__file__).resolve().parent


def compiled(source: Path) -> str:
    """The HTML of an email. `<mj-include path="layout/..." />` reads the files beside it."""
    folder = source.parent
    parts = {
        str(path.relative_to(folder)): path.read_text()
        for path in folder.glob("layout/*.mjml")
    }
    output = mrml.to_html(
        source.read_text(),
        parser_options=mrml.ParserOptions(include_loader=mrml.memory_loader(parts)),
        # No font of another site.
        render_options=mrml.RenderOptions(fonts={}),
    )
    if output.warnings:
        raise ValueError(f"{source}: {output.warnings}")
    return output.content + "\n"


def main(arguments: list[str]) -> int:
    late = []
    for source in sorted(ROOT.glob("*/src/**/emails/*.mjml")):
        target = source.with_suffix(".html")
        html = compiled(source)
        if target.exists() and target.read_text() == html:
            continue
        late.append(str(target.relative_to(ROOT)))
        if "--check" not in arguments:
            target.write_text(html)
    for path in late:
        print(path)
    if late and "--check" in arguments:
        print("not compiled from their sources: run make emails", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
