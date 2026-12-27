# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The example for Grafana, against what the provider answers.

Grafana reads the role in the ID token, then in what /userinfo answers, then in the access
token: the first one where the expression gives something is the one that counts.
"""

import configparser
from collections.abc import Callable
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import jmespath
import jwt
import pytest
from auth_console import open_console
from auth_world import (
    ISSUER,
    ME,
    PASSWORD,
    SECRETS,
    VERIFIER,
    World,
    authorize,
    returned,
)

EXAMPLE = Path(__file__).parents[2] / "examples" / "grafana.ini"
SITE = "https://grafana.example.org"


@pytest.fixture
def example() -> configparser.SectionProxy:
    found = configparser.ConfigParser(interpolation=None)
    text = EXAMPLE.read_text().replace("https://auth.example.org", ISSUER)
    found.read_string(text)
    assert found["server"]["root_url"] == f"{SITE}/"
    return found["auth.generic_oauth"]


def test_the_addresses_are_the_ones_of_the_provider(
    world: World, example: configparser.SectionProxy
) -> None:
    told = world.browser().get("/.well-known/openid-configuration").json()
    assert example["auth_url"] == told["authorization_endpoint"]
    assert example["token_url"] == told["token_endpoint"]
    assert example["api_url"] == told["userinfo_endpoint"]
    assert set(example["scopes"].split()) <= set(told["scopes_supported"])
    out = urlsplit(example["signout_redirect_url"])
    assert f"{out.scheme}://{out.netloc}{out.path}" == told["end_session_endpoint"]
    # InHeader, and S256.
    assert example["auth_style"] == "InHeader"
    assert "client_secret_basic" in told["token_endpoint_auth_methods_supported"]
    assert example.getboolean("use_pkce")


@pytest.mark.parametrize(
    ("roles", "expected"),
    [
        ([], None),
        (["viewer"], "Viewer"),
        (["editor", "viewer"], "Editor"),
        (["admin", "editor"], "Admin"),
    ],
)
def test_grafana_gives_the_role_of_the_groups(
    make_world: Callable[..., World],
    monkeypatch: pytest.MonkeyPatch,
    example: configparser.SectionProxy,
    roles: list[str],
    expected: str | None,
) -> None:
    desk = open_console(make_world)
    desk.enter()
    after = parse_qs(urlsplit(example["signout_redirect_url"]).query)
    assert after["client_id"] == [example["client_id"]]
    # As the example says to add it.
    form = {
        "kind": "web",
        "id": example["client_id"],
        "name": "Grafana",
        "redirect_uris": f"{SITE}/login/generic_oauth",
        "post_logout_redirect_uris": after["post_logout_redirect_uri"][0],
        "roles": "admin\neditor\nviewer",
        "scope.email": "yes",
        "scope.roles": "yes",
    }
    added = desk.send("/applications", "/new-application?kind=web", **form)
    assert added.status_code == 200, added.text
    secret = added.text.split('class="key">')[1].split("<")[0]
    monkeypatch.setitem(SECRETS, "grafana", secret)
    world = desk.world
    world.open_account(ME, PASSWORD)
    for role in roles:
        world.admin("group", "create", role)
        world.admin("group", "give", role, "grafana", role)
        world.admin("group", "add", role, ME)

    browser = world.signed_in()
    back = {"client_id": "grafana", "redirect_uri": form["redirect_uris"]}
    asked = browser.get(authorize("app", scope=example["scopes"], **back))
    where = asked.headers["location"]
    code = returned(browser.submit("/consent", where, answer="accept"))["code"]
    tokens = world.call(
        "/token",
        "grafana",
        grant_type="authorization_code",
        code=code,
        redirect_uri=form["redirect_uris"],
        code_verifier=VERIFIER,
    ).json()
    header = {"Authorization": f"Bearer {tokens['access_token']}"}
    person = browser.get("/userinfo", headers=header).json()
    sources = [
        jwt.decode(tokens["id_token"], options={"verify_signature": False}),
        person,
        jwt.decode(tokens["access_token"], options={"verify_signature": False}),
    ]
    path = example["role_attribute_path"]
    given = [role for role in (jmespath.search(path, one) for one in sources) if role]
    # Nobody without a role enters: the expression gives none, and it is strict.
    assert (given[0] if given else None) == expected
    assert example.getboolean("role_attribute_strict")
    assert jmespath.search(example["email_attribute_path"], person) == ME
