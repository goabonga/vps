# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Fixtures of the tests of the ssr."""

import json
from pathlib import Path

import pytest


def write_web_dist(folder: Path) -> Path:
    """A stand-in for the build of the web app: what vite build produces, a
    manifest and its assets."""
    (folder / ".vite").mkdir(parents=True)
    (folder / "assets").mkdir()
    entry = {
        "file": "assets/index-test.js",
        "css": ["assets/index-test.css"],
        "isEntry": True,
        "src": "index.html",
    }
    (folder / ".vite" / "manifest.json").write_text(json.dumps({"index.html": entry}))
    (folder / "assets" / "index-test.js").write_text("console.log('test');\n")
    (folder / "assets" / "index-test.css").write_text("body { margin: 0; }\n")
    return folder


@pytest.fixture
def web_dist(tmp_path: Path) -> Path:
    return write_web_dist(tmp_path / "dist")
