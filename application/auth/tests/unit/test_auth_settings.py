# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The settings: a wrong one keeps the service from starting."""

import json
from pathlib import Path

import pytest

from vps_auth.settings import Settings

APP = {"id": "app", "redirect_uris": ["https://app.test/back"]}


def write(directory: Path, **settings: object) -> dict[str, str]:
    (directory / "keys").write_text("A" * 43 + "=")
    (directory / "clients").mkdir()
    (directory / "clients/app").write_text("s" * 32 + "\n")
    content = {"clients": [{**APP, "roles": ["editor"]}], **settings}
    (directory / "settings.json").write_text(json.dumps(content))
    return {
        "AUTH_ISSUER": "https://auth.test",
        "AUTH_ENCRYPTION_KEYS_FILE": str(directory / "keys"),
        "AUTH_SETTINGS": str(directory / "settings.json"),
        "AUTH_CLIENT_SECRETS": str(directory / "clients"),
    }


def test_the_settings_are_read(tmp_path: Path) -> None:
    sizes = {"pages_a_second": 7}
    found = Settings.from_environment(write(tmp_path, sign_up=True, limits=sizes))
    assert (found.limits.pages_a_second, found.limits.requests_a_second) == (7, 50)
    assert found.clients["app"].name == "app"
    assert not found.clients["app"].first_party
    assert found.clients["app"].roles == {"editor"}
    # Open in the settings, but nothing proves an address without an email.
    assert (found.sign_up, found.sign_up_open, found.mail) == (True, False, None)
    assert "s" * 32 not in repr(found)


@pytest.mark.parametrize(
    "changed",
    [
        {"unknown": 1},
        {"sign_up": "yes"},
        {"clients": {}},
        {"clients": [{}]},
        {"clients": [{"id": "../app", "redirect_uris": ["https://app.test"]}]},
        {"clients": [{"id": "app", "redirect_uris": ["http://app.test"]}]},
        {"clients": [{"id": "app", "redirect_uris": "https://app.test"}]},
        {"clients": [{"id": "app", "redirect_uris": ["https://a.test"], "a": 1}]},
        {"clients": [{"id": "none", "redirect_uris": ["https://app.test"]}]},
        {"clients": [{"id": "app", "redirect_uris": ["https://a.test"]}] * 2},
        {"clients": [{**APP, "roles": ["Not a role"]}]},
        {"clients": [{**APP, "name": "a" * 61}]},
        {"clients": [{**APP, "name": "Bank\u202e"}]},
        {"clients": [{**APP, "name": "Bank\nof"}]},
        {"clients": [{**APP, "token_scopes": ["read"]}]},
        {"clients": [{**APP, "second_factor": 1}]},
        {"personal_token_days": 0},
        {"personal_token_days": True},
        {"personal_token_days": 367},
        {"limits": []},
        {"limits": {"unknown": 1}},
        {"limits": {"pages_a_second": 0}},
        {"limits": {"pages_a_second": True}},
    ],
)
def test_wrong_settings_stop_the_service(
    tmp_path: Path, changed: dict[str, object]
) -> None:
    with pytest.raises(ValueError, match="."):
        Settings.from_environment(write(tmp_path, **changed))


def test_nothing_runs_without_a_key_nor_with_a_weak_secret(tmp_path: Path) -> None:
    environment = write(tmp_path)
    with pytest.raises(ValueError, match="AUTH_ENCRYPTION_KEYS_FILE"):
        Settings.from_environment({**environment, "AUTH_ENCRYPTION_KEYS_FILE": ""})
    for issuer in ("http://auth.test", "https://auth.test/", "https://auth.test/a"):
        with pytest.raises(ValueError, match="."):
            Settings.from_environment({**environment, "AUTH_ISSUER": issuer})
    (tmp_path / "clients/app").write_text("short")
    with pytest.raises(ValueError, match="secret"):
        Settings.from_environment(environment)
