# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: the API is called over HTTP, as a client does."""

import re

import httpx
import pytest

# They run the image, when there is one.
pytestmark = pytest.mark.image

VERSION = re.compile(r"^\d+\.\d+\.\d+$")


def test_health_answers_over_http(api: httpx.Client) -> None:
    response = api.get("/api/health")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"status": "ok"}


def test_version_is_a_released_version(api: httpx.Client) -> None:
    body = api.get("/api/version").json()

    assert body["name"] == "vps-api"
    assert VERSION.match(body["version"])


def test_the_documentation_is_served(api: httpx.Client) -> None:
    response = api.get("/api/docs")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert api.get("/api/openapi.json").json()["info"]["title"] == "vps-api"


def test_unknown_path_is_not_found(api: httpx.Client) -> None:
    assert api.get("/api/unknown").status_code == 404
