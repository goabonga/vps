# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the ssr, called in process."""

import json
import re
from importlib.metadata import version
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vps_ssr import __version__
from vps_ssr.main import Settings, create_app
from vps_ssr.sign_in.settings import SignInSettings

CONFIG = re.compile(r'<script id="app-config" type="application/json">(.*?)</script>')
# The assets of the stand-in build written by the web_dist fixture.
SCRIPT = "assets/index-test.js"
STYLE = "assets/index-test.css"


def config_of(html: str) -> dict[str, str]:
    found = CONFIG.search(html)
    assert found, html
    config: dict[str, str] = json.loads(found.group(1))
    return config


def test_health_reports_ok(web_dist: Path) -> None:
    client = TestClient(create_app(Settings(web_dist)))

    assert client.get("/health").json() == {"status": "ok"}


def test_the_page_loads_the_built_assets(web_dist: Path) -> None:
    client = TestClient(create_app(Settings(web_dist)))

    response = client.get("/")

    assert response.status_code == 200
    assert "<title>vps</title>" in response.text
    assert f'<script type="module" src="/{SCRIPT}"></script>' in response.text
    assert f'<link rel="stylesheet" href="/{STYLE}" />' in response.text


def test_the_page_carries_the_configuration(web_dist: Path) -> None:
    client = TestClient(create_app(Settings(web_dist, api_url="http://api.test")))

    config = config_of(client.get("/").text)

    assert config == {"apiUrl": "http://api.test", "ssrVersion": __version__}


def test_the_page_may_only_call_its_origin_and_the_api(web_dist: Path) -> None:
    client = TestClient(create_app(Settings(web_dist, api_url="http://api.test")))

    policy = client.get("/").headers["content-security-policy"]

    parts = policy.split("; ")
    assert parts[:3] == ["default-src 'none'", "script-src 'self'", "style-src 'self'"]
    assert "require-trusted-types-for 'script'" in parts
    assert "unsafe" not in policy
    assert policy.endswith("connect-src 'self' http://api.test")


def test_the_configuration_cannot_close_its_script(web_dist: Path) -> None:
    client = TestClient(create_app(Settings(web_dist, api_url="</script><b>")))

    html = client.get("/").text

    assert "</script><b>" not in html
    assert config_of(html)["apiUrl"] == "</script><b>"


def test_the_assets_are_served(web_dist: Path) -> None:
    client = TestClient(create_app(Settings(web_dist)))

    response = client.get(f"/{SCRIPT}")

    assert response.status_code == 200
    assert response.text == "console.log('test');\n"


@pytest.mark.parametrize("path", ["/", "/health", f"/{SCRIPT}", "/missing"])
def test_the_browser_must_not_guess_a_type(web_dist: Path, path: str) -> None:
    client = TestClient(create_app(Settings(web_dist)))

    assert client.get(path).headers["x-content-type-options"] == "nosniff"


def test_the_page_is_unavailable_until_the_web_app_is_built(tmp_path: Path) -> None:
    client = TestClient(create_app(Settings(tmp_path / "missing")))

    response = client.get("/")

    assert response.status_code == 503
    assert "the web app is not built" in response.json()["detail"]
    assert client.get("/health").status_code == 200


def test_settings_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WEB_DIST", raising=False)
    monkeypatch.delenv("API_URL", raising=False)
    assert Settings.from_environment() == Settings(Path("web/dist"), "")

    monkeypatch.setenv("WEB_DIST", "/srv/web")
    monkeypatch.setenv("API_URL", "http://api.test/")
    assert Settings.from_environment() == Settings(Path("/srv/web"), "http://api.test")


def test_version_is_the_one_of_the_package_metadata() -> None:
    assert __version__ == version("vps-ssr")


def sign_in_variables(**more: str) -> dict[str, str]:
    return {
        "SIGN_IN_ISSUER": "https://auth.test",
        "SIGN_IN_ADDRESS": "https://site.test",
        "INTERNAL_API_URL": "http://api.test",
        "REDIS_URL": "redis://redis.test",
        "SIGN_IN_SECRET_FILE": "/secret",
        "SIGN_IN_KEYS_FILE": "/keys",
        **more,
    }


def test_the_password_is_typed_on_the_page_only_when_it_is_chosen() -> None:
    off = SignInSettings.from_environment(sign_in_variables())
    assert off
    assert (off.on_page, off.address_header) == (False, "")
    chosen = {"SIGN_IN_ON_PAGE": "true", "ADDRESS_HEADER": "X-Forwarded-For"}
    on = SignInSettings.from_environment(sign_in_variables(**chosen))
    assert on
    assert (on.on_page, on.address_header) == (True, "X-Forwarded-For")
    with pytest.raises(ValueError, match="SIGN_IN_ON_PAGE is true or false"):
        SignInSettings.from_environment(sign_in_variables(SIGN_IN_ON_PAGE="yes"))
