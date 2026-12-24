#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Compiles the emails of the cluster, from MJML to the HTML that their component reads.

kubernetes/components/<component>/emails/<name>.mjml becomes config/<name>.html.tmpl of the same
component. The result is committed, so that nothing on the server needs a compiler. It is still a
template of Go, named vps.<name>.html: Alertmanager puts the values in when an email leaves, and
escapes them.

Usage: uv run scripts/emails.py [--check]
  --check  writes nothing, and fails when a file is not the one of its source
"""

import re
import sys
from pathlib import Path

import mrml

ROOT = Path(__file__).resolve().parent.parent


def compiled(source):
    """The template of an email."""
    # No font of another site.
    output = mrml.to_html(source.read_text(), render_options=mrml.RenderOptions(fonts={}))
    if output.warnings:
        raise ValueError(f"{source}: {output.warnings}")
    if broken := re.findall(r"{{[^}]*&[^}]*}}", output.content):
        raise ValueError(f"{source}: the compiler escaped {broken}")
    return f'{{{{ define "vps.{source.stem}.html" }}}}{output.content}{{{{ end }}}}\n'


def main(arguments):
    late = []
    for source in sorted(ROOT.glob("kubernetes/components/*/emails/*.mjml")):
        target = source.parent.parent / "config" / f"{source.stem}.html.tmpl"
        content = compiled(source)
        if target.exists() and target.read_text() == content:
            continue
        late.append(target.relative_to(ROOT))
        if "--check" not in arguments:
            target.write_text(content)
    for path in late:
        print(path)
    if late and "--check" in arguments:
        sys.exit("not compiled from their sources: run scripts/emails.py")


if __name__ == "__main__":
    main(sys.argv[1:])
