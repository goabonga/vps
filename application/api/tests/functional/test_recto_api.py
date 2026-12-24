# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of Recto Verso, over HTTP."""

import httpx


def test_a_factur_x_file_is_read_over_http(api: httpx.Client) -> None:
    """Without a database, and in the image: with its own fonts and libraries."""
    file = api.get("/api/recto/examples/workshop-to-correct.pdf").content

    report = api.post("/api/recto/check", content=file, timeout=30).json()

    assert (report["errors"], report["warnings"]) == (2, 2)
    assert report["pages"][0]["image"]
