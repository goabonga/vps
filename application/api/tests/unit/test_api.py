# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the API, called in process."""

from importlib.metadata import version

import pytest
from fastapi.testclient import TestClient

from vps_api import __version__
from vps_api.main import create_app, origins_from_environment
from vps_bdd.engine import create_engine, create_sessions

# Nothing listens there.
SESSIONS = create_sessions(
    create_engine({"DATABASE_URL": "postgresql://vps@127.0.0.1:1/vps"})
)
client = TestClient(create_app([], SESSIONS))


def test_health_reports_ok() -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_needs_the_database() -> None:
    response = client.get("/api/ready")

    assert response.status_code == 503
    assert response.json() == {"detail": "the database does not answer"}


def test_version_reports_the_name_and_the_version() -> None:
    response = client.get("/api/version")

    assert response.status_code == 200
    assert response.json() == {"name": "vps-api", "version": __version__}


def test_version_is_the_one_of_the_package_metadata() -> None:
    assert __version__ == version("vps-api")


def test_openapi_describes_the_api() -> None:
    schema = client.get("/api/openapi.json").json()

    assert schema["info"]["title"] == "vps-api"
    assert schema["info"]["version"] == __version__
    assert {"/api/health", "/api/ready", "/api/version"} <= set(schema["paths"])


def test_unknown_path_is_not_found() -> None:
    assert client.get("/api/unknown").status_code == 404


@pytest.mark.parametrize("path", ["/api/version", "/api/openapi.json", "/missing"])
def test_the_browser_must_not_guess_a_type(path: str) -> None:
    assert client.get(path).headers["x-content-type-options"] == "nosniff"


def test_no_cache_keeps_an_answer() -> None:
    assert client.get("/api/version").headers["cache-control"] == "no-store"


def test_no_origin_is_allowed_by_default() -> None:
    response = client.get("/api/version", headers={"Origin": "http://page.test"})

    assert "access-control-allow-origin" not in response.headers


def test_a_configured_origin_is_allowed() -> None:
    allowed = TestClient(create_app(["http://page.test"], SESSIONS))

    response = allowed.get("/api/version", headers={"Origin": "http://page.test"})

    assert response.headers["access-control-allow-origin"] == "http://page.test"


def test_origins_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    assert origins_from_environment() == []

    monkeypatch.setenv("CORS_ORIGINS", "http://a.test, http://b.test,")
    assert origins_from_environment() == ["http://a.test", "http://b.test"]
