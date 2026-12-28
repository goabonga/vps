# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: the ssr is called over HTTP, as a browser does."""

import json
import re

import httpx
import pytest

# They run the image, when there is one.
pytestmark = pytest.mark.image

CONFIG = re.compile(r'<script id="app-config" type="application/json">(.*?)</script>')
SCRIPT = re.compile(r'<script type="module" src="(/assets/[^"]+)"></script>')
VERSION = re.compile(r"^\d+\.\d+\.\d+$")


def test_health_answers_over_http(ssr: httpx.Client) -> None:
    response = ssr.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_the_page_is_html_with_its_configuration(ssr: httpx.Client) -> None:
    response = ssr.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "<title>vps</title>" in response.text
    found = CONFIG.search(response.text)
    assert found
    config = json.loads(found.group(1))
    assert set(config) == {"apiUrl", "ssrVersion"}
    assert VERSION.match(config["ssrVersion"])


def test_the_script_of_the_page_is_served(ssr: httpx.Client) -> None:
    found = SCRIPT.search(ssr.get("/").text)
    assert found

    response = ssr.get(found.group(1))

    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]
