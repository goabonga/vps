# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The settings: a wrong one keeps the service from starting."""

import json
from pathlib import Path

import pytest

from vps_auth.settings import Settings, read_declaration

APP = {"id": "app", "redirect_uris": ["https://app.test/back"]}
ASKS = {**APP, "first_party": True, "authorization_challenge": True}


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
        {"clients": [{**APP, "service_scopes": ["read"]}]},
        {"clients": [{**APP, "service_scopes": {"read": 1}}]},
        {"clients": [{**APP, "scopes": ["api:read"]}]},
        {"clients": [{**APP, "name": "Bank\u202e"}]},
        {"clients": [{**APP, "name": "Bank\nof"}]},
        {"clients": [{**APP, "token_scopes": ["read"]}]},
        {"clients": [{**APP, "second_factor": 1}]},
        {"clients": [{**APP, "authorization_challenge": True}]},
        {"clients": [{**APP, "first_party": True, "authorization_challenge": "yes"}]},
        # Without authorization_challenge, elsewhere, and in clear.
        {"clients": [{**APP, "sign_up_uri": "https://app.test/"}]},
        {"clients": [{**ASKS, "sign_up_uri": "https://other.test/"}]},
        {"clients": [{**ASKS, "sign_up_uri": "http://app.test/"}]},
        {"clients": [{**ASKS, "sign_up_uri": "https://app.test/#a"}]},
        {"clients": [{**ASKS, "sign_up_uri": 1}]},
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


def test_only_the_settings_let_an_application_ask_a_password(tmp_path: Path) -> None:
    ours = {**ASKS, "sign_up_uri": "https://app.test/"}
    found = Settings.from_environment(write(tmp_path, clients=[ours]))
    assert found.clients["app"].authorization_challenge
    assert found.clients["app"].sign_up_uri == "https://app.test/"
    assert not read_declaration({**APP, "first_party": True}).authorization_challenge
    # What the console writes, and what the database gives.
    for name in ("authorization_challenge", "sign_up_uri"):
        with pytest.raises(ValueError, match=name):
            read_declaration({**APP, "first_party": True, name: ours[name]})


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


def test_there_is_no_console_unless_it_has_an_address(tmp_path: Path) -> None:
    environment = write(tmp_path)
    assert "console" not in Settings.from_environment(environment).clients
    found = Settings.from_environment(
        {**environment, "AUTH_CONSOLE_ADDRESS": "https://admin.test"}
    )
    console = found.clients["console"]
    assert console.redirect_uris == {"https://admin.test/back"}
    assert console.second_factor
    # Nothing proves it from outside.
    assert not console.secret_digest


@pytest.mark.parametrize(
    "address",
    ["http://admin.test", "https://admin.test/", "https://auth.test", "admin.test"],
)
def test_the_address_of_the_console_is_its_own(tmp_path: Path, address: str) -> None:
    environment = {**write(tmp_path), "AUTH_CONSOLE_ADDRESS": address}
    with pytest.raises(ValueError, match="."):
        Settings.from_environment(environment)


def test_no_application_takes_the_name_of_the_console(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    environment = write(tmp_path / "a", clients=[{**APP, "id": "console"}])
    (tmp_path / "a/clients/console").write_text("s" * 32)
    with pytest.raises(ValueError, match="console"):
        Settings.from_environment(environment)


def test_our_hosts_are_whole_names(tmp_path: Path) -> None:
    environment = write(tmp_path, own_domains=["test.example"])
    assert Settings.from_environment(environment).own_domains == ("test.example",)
    path = Path(environment["AUTH_SETTINGS"])
    for wrong in ("test.example", ["org"], [""], [".example"], ["*.example"], [1]):
        path.write_text(json.dumps({"own_domains": wrong}))
        with pytest.raises(ValueError, match="own_domains"):
            Settings.from_environment(environment)
