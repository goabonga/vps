# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Who enters the console, and what every route of it asks."""

import ast
import re
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from auth_console import ADDRESS, BOSS, Desk, new_desk, open_console
from auth_world import ISSUER, World, returned
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from vps_auth.console import access
from vps_auth.keyring import Keyring
from vps_auth.main import create
from vps_auth.models import Account, ConsoleSession, Event, Grant
from vps_auth.sign_ins import RECENT
from vps_auth.web import connections

SESSION = "__Host-console-session"
# Open to who has no session. Changed with care: everything else is refused.
WAY_IN = {("GET", "/enter"), ("GET", "/back")}
FORM = "application/x-www-form-urlencoded"


@pytest.fixture
def desk(make_world: Callable[..., World]) -> Desk:
    made = open_console(make_world)
    made.enter()
    return made


def fill(path: str) -> str:
    """Something in the place of each parameter."""
    return re.sub(r"{\w+}", "00000000", path)


def routes(app: Any) -> Iterator[tuple[str, str]]:
    """Every one, also in the routers that others include."""
    for found in iter_route_contexts(app.routes):
        if isinstance(found.original_route, APIRoute):
            for method in found.methods or ():
                yield method, fill(found.path or "")


def call(desk: Desk, method: str, path: str, form: dict[str, str] | None = None) -> Any:
    kind = {"Content-Type": FORM} if form is not None else {}
    return desk.console.request(
        method, path, data=form, headers={"Origin": ADDRESS, **kind}
    )


def csrf_of(desk: Desk) -> str:
    found = re.search(r'name="csrf" value="(\w+)"', desk.get("/"))
    assert found
    return found[1]


def test_nothing_else_than_routes_and_the_style_is_served(desk: Desk) -> None:
    """Something mounted, or a route of Starlette, would go around the guard."""
    others = {
        getattr(found.original_route, "path", "")
        for found in iter_route_contexts(desk.app.routes)
        if not isinstance(found.original_route, APIRoute)
    }
    assert others == {"/assets"}


def test_every_route_asks_for_an_administrator(desk: Desk) -> None:
    """A new one fails here unless it is protected."""
    found = set(routes(desk.app))
    # Else nothing below is tested.
    assert found > WAY_IN
    stranger = Desk(desk.world, desk.app)
    user = new_desk(desk.world, desk.app, "user@mail.test")
    assert user.come_back().status_code == 403
    assert SESSION not in user.console.cookies
    for method, path in found - WAY_IN:
        for who in (stranger, user):
            answer = call(who, method, path)
            assert answer.status_code == 303, (method, path)
            assert answer.headers["location"].startswith("/enter?"), (method, path)


def test_every_route_refuses_who_administers_no_more(desk: Desk) -> None:
    with desk.world.service.sessions.begin() as db:
        db.execute(update(Account).values(administrator=False))
    for method, path in set(routes(desk.app)) - WAY_IN:
        assert call(desk, method, path).status_code == 403, (method, path)


def test_every_route_only_answers_to_its_name(desk: Desk) -> None:
    for method, path in routes(desk.app):
        for host in ("auth.test", "admin.test.evil.test", "admin.test:8002", ""):
            answer = desk.console.request(method, path, headers={"Host": host})
            assert answer.status_code == 421, (method, path, host)


def test_every_change_asks_for_a_form_of_ours(desk: Desk) -> None:
    csrf = csrf_of(desk)
    ours, kind = {"Origin": ADDRESS}, {"Content-Type": FORM}
    tried: list[tuple[dict[str, str], dict[str, str]]] = [
        ({"a": "b"}, ours),
        ({"csrf": "0" * 64}, ours),
        ({"csrf": csrf}, {"Origin": ISSUER}),
        ({"csrf": csrf}, {"Origin": "null"}),
        ({"csrf": csrf}, {}),
    ]
    for method, path in set(routes(desk.app)) - WAY_IN:
        if method == "GET":
            continue
        for data, headers in tried:
            answer = desk.console.request(
                method, path, data=data, headers={**kind, **headers}
            )
            assert answer.status_code == 403, (method, path, data, headers)
        answer = desk.console.request(method, path, headers=ours)
        assert answer.status_code == 415, (method, path)


def test_every_change_asks_for_a_recent_sign_in(desk: Desk) -> None:
    form = {"csrf": csrf_of(desk)}
    desk.world.clock.advance(seconds=RECENT.total_seconds())
    asked = {route for route in routes(desk.app) if route[0] != "GET"}
    asked |= {("GET", fill(path)) for path in access.FORMS}
    # Neither of them changes anything.
    assert {"/leave", "/people", "/log"} == {*access.SEARCHED, access.LEAVE}
    for method, path in asked - {
        ("POST", path) for path in {*access.SEARCHED, access.LEAVE}
    }:
        answer = call(desk, method, path, form if method != "GET" else None)
        assert answer.status_code == 303, (method, path)
        assert answer.headers["location"].startswith("/enter?"), (method, path)
    # It can still be read, and left.
    assert "sign in again" in desk.get("/")
    assert desk.send("/leave").status_code == 303


@pytest.mark.parametrize(
    ("then", "where"),
    [
        ("/log?name=a%2Fb", "/log?name=a%2Fb"),
        ("//evil.test", "/"),
        ("https://evil.test/", "/"),
        ("/\\evil.test", "/"),
        ("/a\r\nSet-Cookie: a=b", "/"),
    ],
)
def test_the_console_comes_back_to_its_own_pages(
    desk: Desk, then: str, where: str
) -> None:
    sent = desk.console.get("/enter", params={"then": then}).headers["location"]
    given = desk.accounts.get(sent.removeprefix(ISSUER)).headers["location"]
    came = desk.console.get(given.removeprefix(ADDRESS))
    assert came.headers["location"] == where


def test_a_new_sign_in_is_asked_with_the_factor(desk: Desk) -> None:
    sent = desk.console.get("/enter").headers["location"]
    asked = parse_qs(urlsplit(sent).query)
    assert asked["acr_values"] == ["mfa"]
    desk.world.clock.advance(minutes=11)
    path = sent.removeprefix(ISSUER)
    assert desk.accounts.get(path).headers["location"].startswith("/sign-in?")
    # A person can take max_age away from the address of their browser: it is checked here.
    given = desk.accounts.get(re.sub(r"&max_age=\d+", "", path))
    assert "code" in returned(given)
    came = desk.console.get(given.headers["location"].removeprefix(ADDRESS))
    assert came.status_code == 403


def test_a_code_is_only_for_the_browser_that_started(desk: Desk) -> None:
    """Else somebody could put their own session in the browser of another."""
    sent = desk.console.get("/enter").headers["location"]
    given = desk.accounts.get(sent.removeprefix(ISSUER)).headers["location"]
    path = given.removeprefix(ADDRESS)
    victim = Desk(desk.world, desk.app)
    assert victim.console.get(path).status_code == 400
    victim.console.get("/enter")
    assert victim.console.get(path).status_code == 400
    assert SESSION not in victim.console.cookies
    for name, wrong in {
        "iss": "https%3A%2F%2Fevil.test",
        "state": "0",
        "code": "0",
    }.items():
        changed = re.sub(rf"\b{name}=[^&]*", f"{name}={wrong}", path)
        assert changed != path
        assert desk.console.get(changed).status_code == 400
    assert desk.console.get(path).status_code == 303
    # And once.
    assert desk.console.get(path).status_code == 400


def test_the_codes_of_the_console_are_for_nobody_else(desk: Desk) -> None:
    """It has no secret: nothing proves it at the public port."""
    sent = desk.console.get("/enter").headers["location"]
    code = returned(desk.accounts.get(sent.removeprefix(ISSUER)))["code"]
    values = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": f"{ADDRESS}/back",
    }
    browser = desk.world.browser()
    for secret in ({}, {"client_secret": "x"}):
        given = {"client_id": "console", **values, **secret}
        assert browser.post("/token", data=given).status_code in (400, 401)
    answer = browser.post("/token", data=values, auth=("console", ""))
    assert answer.status_code in (400, 401)


@pytest.mark.parametrize("how", ["sign-out", "disable", "reset-factors", "delete"])
def test_a_session_ends_with_what_opened_it(desk: Desk, how: str) -> None:
    desk.world.admin(how, BOSS)
    assert desk.console.get("/").status_code == 303


def test_a_sign_out_of_the_accounts_ends_the_console(desk: Desk) -> None:
    desk.accounts.submit("/account/sign-out", "/account")
    assert desk.console.get("/").status_code == 303


def test_a_session_ends_by_itself(desk: Desk) -> None:
    clock = desk.world.clock
    for _ in range(2):
        clock.advance(minutes=29)
        assert desk.get("/")
    clock.advance(minutes=30)
    assert desk.console.get("/").status_code == 303
    desk.sign_in()
    desk.enter()
    for _ in range(19):
        clock.advance(minutes=25)
        assert desk.console.get("/").status_code == 200
    # Eight hours, even for who never stops.
    clock.advance(minutes=5)
    assert desk.console.get("/").status_code == 303


def test_a_session_without_the_factor_opens_nothing(desk: Desk) -> None:
    with desk.world.service.sessions.begin() as db:
        db.execute(update(Grant).values(methods=["pwd"]))
    assert desk.console.get("/").status_code == 403


def test_no_other_session_opens_the_console(desk: Desk) -> None:
    other = Desk(desk.world, desk.app)
    token = desk.accounts.cookies["__Host-session"]
    for name in (SESSION, "__Host-session"):
        other.console.cookies.set(name, token)
    assert other.console.get("/").status_code == 303
    # Nor does what belongs to another application.
    desk.world.tokens(desk.accounts)
    with desk.world.service.sessions.begin() as db:
        grant = db.scalars(select(Grant.id).where(Grant.client_id == "ours")).one()
        db.execute(update(ConsoleSession).values(grant_id=grant))
    assert desk.console.get("/").status_code == 303


def test_a_new_sign_in_replaces_the_session(desk: Desk) -> None:
    before = desk.console.cookies[SESSION]
    desk.enter()
    assert desk.console.cookies[SESSION] != before
    with desk.world.service.sessions() as db:
        assert len(db.scalars(select(ConsoleSession)).all()) == 1
        assert len(db.scalars(select(Grant)).all()) == 1


def test_who_leaves_is_out(desk: Desk) -> None:
    token = desk.console.cookies[SESSION]
    answer = desk.send("/leave")
    assert answer.headers["location"] == f"{ISSUER}/logout?client_id=console"
    desk.console.cookies.clear()
    desk.console.cookies.set(SESSION, token)
    assert desk.console.get("/").status_code == 303


def test_what_is_changed_is_counted(desk: Desk) -> None:
    for _ in range(access.CHANGES.most):
        desk.world.service.throttle(access.CHANGES, str(desk.world.account(BOSS).id))
    assert desk.send("/groups", "/groups", name="editors").status_code == 429
    # What changes nothing is not stopped.
    assert desk.send("/people", "/people", typed="boss").status_code == 200
    assert desk.send("/leave").status_code == 303


def test_a_session_that_was_found_does_not_stop_the_administrator(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Too old to change something, it can only search: its own searches are counted."""
    monkeypatch.setattr(access, "SEARCHES", replace(access.SEARCHES, most=2))
    found = Desk(desk.world, desk.app, address="203.0.113.9")
    found.console.cookies.update(desk.console.cookies)
    desk.world.clock.advance(minutes=11)
    for path in ("/people", "/log"):
        assert found.send(path, path).status_code == 200
    assert found.send("/people", "/people").status_code == 429
    desk.sign_in()
    desk.enter()
    assert desk.send("/people", "/people").status_code == 200
    assert desk.send("/groups", "/groups", name="editors").status_code == 303


def test_no_change_of_the_console_is_silent() -> None:
    """Every administrator gets an email of each one, also of the ones that come later."""
    changing = 0
    for path in Path(access.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, ast.FunctionDef):
                continue
            called = {
                one.func.attr
                for one in ast.walk(node)
                if isinstance(one, ast.Call) and isinstance(one.func, ast.Attribute)
            }
            if "changing" in called:
                changing += 1
                assert "tell" in called, f"{path.name}: {node.name}"
    assert changing > 10


def test_the_cookies_and_the_pages_are_protected(desk: Desk) -> None:
    cookies = desk.come_back().headers.get_list("set-cookie")
    cookie = next(one for one in cookies if one.startswith(SESSION))
    for part in ("Secure", "HttpOnly", "Path=/", "SameSite=lax"):
        assert part in cookie
    assert "Domain" not in cookie
    page = desk.console.get("/")
    assert page.headers["cache-control"] == "no-store"
    assert page.headers["x-frame-options"] == "DENY"
    rules = page.headers["content-security-policy"]
    assert f"form-action 'self' {ISSUER}" in rules


def test_the_console_has_limits_of_its_own(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Many requests on the public port take no place here, and the metrics are of that port."""
    without = TestClient(desk.app, base_url=ADDRESS, follow_redirects=False)
    assert without.get("/enter").status_code == 400
    measured: list[str] = []
    monkeypatch.setattr(connections, "measure", lambda name, _: measured.append(name))
    keyring = Keyring(desk.world.service)
    for console in (True, False):
        app = create(desk.world.service, keyring, console=console)
        TestClient(app, base_url=ADDRESS).get("/assets/style.css")
        assert bool(measured) is not console


def test_the_other_ports_have_no_route_of_the_console(desk: Desk) -> None:
    own = {path for _, path in routes(desk.app)} - {"/"}
    for app in (desk.world.public, desk.world.internal):
        assert not own & {path for _, path in routes(app)}


def test_who_enters_and_who_is_refused_is_in_the_log(desk: Desk) -> None:
    new_desk(desk.world, desk.app, "user@mail.test").come_back()
    query = select(Event.kind, Event.account_id, Event.address).order_by(Event.at)
    with desk.world.service.sessions() as db:
        found = db.execute(query.where(Event.kind.like("console-%"))).all()
    assert [tuple(row) for row in found] == [
        ("console-entered", desk.world.account(BOSS).id, "192.0.2.7"),
        ("console-refused", desk.world.account("user@mail.test").id, "192.0.2.7"),
    ]
