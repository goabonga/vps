# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""An administrator adds, changes and removes applications."""

import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from auth_console import BOSS, Desk, open_console
from auth_world import API, ME, PASSWORD, SECRETS, VERIFIER, World, authorize, returned
from sqlalchemy import func, select

from vps_auth import addresses
from vps_auth.models import (
    Application,
    ApplicationSecret,
    Consent,
    Event,
    Grant,
    GroupRole,
    PersonalToken,
)

BACK = "https://links.test/back"
WEB = {
    "kind": "web",
    "id": "links",
    "name": "Links",
    "redirect_uris": BACK,
    "roles": "reader\nwriter",
    "scope.email": "yes",
    "scope.roles": "yes",
    f"audience.{API}": "yes",
}
SERVICE = {
    "kind": "service",
    "id": "store",
    "name": "Store",
    "roles": "keeper\nviewer",
    "token_scopes": "put\nget",
    "personal_tokens": "yes",
}


@pytest.fixture
def desk(make_world: Callable[..., World], monkeypatch: pytest.MonkeyPatch) -> Desk:
    made = open_console(make_world, own_domains=("ours.test",))
    made.enter()
    for name in ("links", "store"):
        monkeypatch.setitem(SECRETS, name, "")
    return made


def add(desk: Desk, form: dict[str, str], /, **changed: str) -> Any:
    page = f"/new-application?kind={form['kind']}"
    answer = desk.send("/applications", page, **{**form, **changed})
    if answer.status_code == 200:
        found = re.search(r'class="key">([\w-]+)<', answer.text)
        SECRETS[form["id"]] = found[1] if found else ""
    return answer


def do(desk: Desk, client: str, act: str, page: str = "", /, **values: str) -> Any:
    """Asks for a change, reads what it breaks, and accepts it."""
    path = f"/applications/{client}/{act}"
    answer = desk.send(path, page or f"/applications/{client}", **values)
    if answer.status_code == 200 and "This is what happens" in answer.text:
        return accept(desk, answer)
    return answer


def hidden(page: str) -> dict[str, str]:
    """The fields of the last form of the page, the one of its content."""
    form = page[page.rindex("<form") :]
    return dict(re.findall(r'type="hidden" name="([\w.:-]+)" value="([^"]*)"', form))


def accept(desk: Desk, answer: Any) -> Any:
    form = re.findall(r'<form method="post" action="([^"]+)"', answer.text)[-1]
    return desk.post(form, **hidden(answer.text))


def change(desk: Desk, client: str, form: dict[str, str], /, **changed: str) -> Any:
    kept = part(form)
    page = f"/applications/{client}/change"
    return do(desk, client, "change", page, **{**kept, **changed})


def ask(desk: Desk, **changed: str) -> Any:
    values = {"client_id": "links", "redirect_uri": BACK, **changed}
    return authorize("app", **values)


def sign_in(desk: Desk) -> Any:
    """A person accepts the application, that gets its tokens."""
    browser = desk.world.signed_in()
    answer = browser.get(ask(desk))
    if answer.headers["location"].startswith("/consent"):
        where = answer.headers["location"]
        answer = browser.submit("/consent", where, answer="accept")
    return trade(desk, returned(answer)["code"])


def trade(desk: Desk, code: str) -> Any:
    values = {"grant_type": "authorization_code", "code": code}
    back = {"redirect_uri": BACK, "code_verifier": VERIFIER}
    return desk.world.call("/token", "links", **values, **back)


def scope_of(desk: Desk, token: str) -> str:
    found = desk.world.call("/introspect", "store", token=token).json()
    return str(found["scope"])


def part(form: dict[str, str]) -> dict[str, str]:
    """What the form of a change has."""
    return {key: value for key, value in form.items() if key not in ("kind", "id")}


def count(desk: Desk, model: Any, *where: Any) -> int:
    with desk.world.service.sessions() as db:
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0


def test_an_application_is_added_and_signs_people_in(desk: Desk) -> None:
    desk.world.open_account()
    answer = add(desk, WEB)
    assert answer.status_code == 200, answer.text
    assert answer.headers["cache-control"] == "no-store"
    tokens = sign_in(desk)
    assert tokens.status_code == 200, tokens.text
    assert desk.world.is_active(tokens.json()["access_token"])
    # The secret was shown once. Only its digest is kept.
    for path in ("/applications", "/applications/links", "/applications/links/change"):
        assert SECRETS["links"] not in desk.get(path)
    with desk.world.service.sessions() as db:
        assert SECRETS["links"] not in str(db.scalars(select(Event.changes)).all())
        kept = db.scalars(select(ApplicationSecret)).one()
        assert kept.digest != SECRETS["links"]


def test_a_service_and_a_device_are_added(desk: Desk) -> None:
    assert add(desk, SERVICE).status_code == 200
    called = {"audience.store": "yes"}
    device = {"kind": "device", "id": "links", "name": "A tool", **called}
    answer = add(desk, device)
    assert "It has no secret" in answer.text
    assert "store" in desk.get("/applications/links")
    assert count(desk, ApplicationSecret) == 1


@pytest.mark.parametrize(
    "wrong",
    [
        {"id": "ours"},
        {"id": "console"},
        {"id": "Links"},
        {"id": ""},
        {"id": "a\x00b"},
        {"name": ""},
        {"name": "a" * 61},
        {"name": "Bank\u202e"},
        # Nothing that a person sees, or the name of another one.
        {"name": "\u3164"},
        {"name": "Ours\u2800"},
        {"name": "\u0301"},
        *({"name": f"New{one}"} for one in "\u034f\u17b4\u180b\ufe00\ufe0f\U000e0100"),
        {"name": "O\u0338urs"},
        {"name": "\u00d4urs"},
        {"name": " oURS"},
        {"name": "\uff2f\uff55\uff52\uff53"},
        {"name": "Test Accounts"},
        {"redirect_uris": ""},
        {"redirect_uris": "http://links.test/back"},
        {"redirect_uris": "javascript:alert(1)"},
        {"redirect_uris": f"{BACK}\nhttps://links.test/#a"},
        {"post_logout_redirect_uris": "//evil.test"},
        {"roles": "Not a role"},
        {"audience.nothing": "yes"},
        {"audience.console": "yes"},
        {"audience.tool": "yes"},
        {"scope.admin": "yes"},
        # Only for the hosts of the settings: else a robbed administrator makes this
        # server call what it wants, or signs people in to a page of theirs.
        {"first_party": "yes"},
        {"backchannel_logout_uri": "https://links.test/logout"},
        {"backchannel_logout_uri": "https://10.0.0.1/"},
        {"first_party": "yes", "redirect_uris": "https://ours.test.evil.test/back"},
        {"first_party": "yes", "redirect_uris": "https://evilours.test/back"},
    ],
)
def test_what_is_not_accepted(desk: Desk, wrong: dict[str, str]) -> None:
    answer = add(desk, WEB, **wrong)
    assert answer.status_code == 400, answer.text
    assert count(desk, Application) == 0


def test_the_hosts_of_the_settings_are_ours(desk: Desk) -> None:
    answer = add(
        desk,
        WEB,
        first_party="yes",
        redirect_uris="https://a.ours.test/back\nhttps://ours.test/back",
        backchannel_logout_uri="https://a.ours.test/logout",
    )
    assert answer.status_code == 200, answer.text


def test_an_identifier_is_taken_once(desk: Desk) -> None:
    assert add(desk, WEB).status_code == 200
    answer = add(desk, WEB, name="Other")
    assert answer.status_code == 400
    # What was written is still in the form.
    assert 'value="Other"' in answer.text


def test_two_administrators_add_the_same_one(desk: Desk) -> None:
    form = {**WEB, "csrf": hidden(desk.get("/new-application?kind=web"))["csrf"]}
    with ThreadPoolExecutor(2) as pool:
        codes = list(
            pool.map(lambda _: desk.post("/applications", **form).status_code, range(2))
        )
    assert sorted(codes) == [200, 400]
    assert count(desk, Application) == 1


def test_a_change_says_what_it_breaks_then_does_it(desk: Desk) -> None:
    desk.world.open_account()
    add(desk, WEB)
    for role in ("reader", "writer"):
        desk.world.admin("group", "create", role)
        desk.world.admin("group", "give", role, "links", role)
    path, page = "/applications/links/change", "/applications/links/change"
    form = part(WEB)
    asked = desk.send(path, page, **{**form, "roles": "reader"})
    assert "The role writer is removed" in asked.text
    assert "by the groups writer" in asked.text
    assert count(desk, GroupRole) == 2
    assert accept(desk, asked).status_code == 303
    with desk.world.service.sessions() as db:
        assert db.scalars(select(GroupRole.role)).all() == ["reader"]
        event = db.scalars(
            select(Event).where(Event.kind == "application-changed")
        ).one()
    assert event.changes == {"roles": [["reader", "writer"], ["reader"]]}
    assert event.actor_id == desk.world.account(BOSS).id
    assert (event.source, event.address) == ("console", "192.0.2.7")
    # Declared again, it does not come back to the groups.
    assert change(desk, "links", WEB).status_code == 303
    assert count(desk, GroupRole) == 1


def test_what_was_not_shown_is_not_accepted(desk: Desk) -> None:
    """A group that got the role meanwhile is shown before it loses it."""
    add(desk, WEB)
    form = part(WEB)
    path = "/applications/links/change"
    asked = desk.send(path, path, **{**form, "roles": "reader"})
    desk.world.admin("group", "create", "late")
    desk.world.admin("group", "give", "late", "links", "writer")
    again = accept(desk, asked)
    assert again.status_code == 200
    assert "by the groups late" in again.text
    assert count(desk, GroupRole) == 1
    assert accept(desk, again).status_code == 303
    assert count(desk, GroupRole) == 0


def test_an_older_page_changes_nothing(desk: Desk) -> None:
    add(desk, WEB)
    old = hidden(desk.get("/applications/links/change"))
    assert change(desk, "links", WEB, name="First").status_code == 303
    form = part(WEB)
    late = desk.post("/applications/links/change", **{**form, **old, "name": "Second"})
    assert late.status_code == 409
    assert "First" in desk.get("/applications/links")
    for act in ("disable", "enable", "remove", "secret", "previous-secret"):
        values = {**old, "overlap": "1"}
        answer = desk.post(f"/applications/links/{act}", **values)
        assert answer.status_code == 409, act


def test_a_new_address_asks_people_again(desk: Desk) -> None:
    desk.world.open_account()
    add(desk, WEB)
    sign_in(desk)
    assert count(desk, Consent) == 1
    # The same host: they are not sent to somebody else.
    more = f"{BACK}\n{BACK}/2"
    assert change(desk, "links", WEB, redirect_uris=more).status_code == 303
    assert count(desk, Consent) == 1
    more = f"{BACK}\nhttps://other.test/back"
    assert change(desk, "links", WEB, redirect_uris=more).status_code == 303
    assert count(desk, Consent) == 0


def test_a_service_that_is_not_called_any_more(desk: Desk) -> None:
    desk.world.open_account()
    add(desk, WEB)
    token = sign_in(desk).json()["refresh_token"]
    kept = {key: value for key, value in WEB.items() if key != f"audience.{API}"}
    assert change(desk, "links", kept).status_code == 303
    # Called again, the sign-in of before does not give it back.
    assert change(desk, "links", WEB).status_code == 303
    answer = desk.world.refresh(token, "links")
    assert answer.status_code == 200, answer.text
    assert not desk.world.is_active(answer.json()["access_token"])


def test_the_secret_is_replaced(desk: Desk) -> None:
    add(desk, WEB)
    first = SECRETS["links"]

    def works(secret: str) -> bool:
        SECRETS["links"] = secret
        answer = desk.world.call(
            "/token", "links", grant_type="authorization_code", code="none"
        )
        return bool(answer.status_code == 400)

    def replace(overlap: str) -> str:
        page = do(desk, "links", "secret", overlap=overlap).text
        found = re.search(r'class="key">([\w-]+)<', page)
        assert found, page
        return found[1]

    second = replace("1")
    assert works(first)
    assert works(second)
    assert "previous secret still works" in desk.get("/applications/links")
    assert do(desk, "links", "previous-secret").status_code == 303
    assert not works(first)
    assert works(second)
    third = replace("24")
    # Never more than two.
    fourth = replace("1")
    assert [works(one) for one in (second, third, fourth)] == [False, True, True]
    fifth = replace("0")
    assert [works(one) for one in (third, fourth, fifth)] == [False, False, True]
    assert do(desk, "links", "secret", overlap="1000").status_code == 409


def test_a_disabled_application_has_nothing(desk: Desk) -> None:
    desk.world.open_account()
    add(desk, WEB)
    tokens = sign_in(desk).json()
    asked = desk.send("/applications/links/disable", "/applications/links")
    assert "1 person uses it now" in asked.text
    assert accept(desk, asked).status_code == 303
    assert not desk.world.is_active(tokens["access_token"])
    assert desk.world.refresh(tokens["refresh_token"], "links").status_code == 401
    assert desk.world.signed_in().get(ask(desk)).status_code == 400
    assert count(desk, Grant, Grant.client_id == "links") == 0

    assert do(desk, "links", "enable").status_code == 303
    assert not desk.world.is_active(tokens["access_token"])
    assert sign_in(desk).status_code == 200


def test_an_application_is_removed_with_all_that_it_had(desk: Desk) -> None:
    desk.world.open_account()
    add(desk, SERVICE)
    add(desk, WEB, **{"audience.store": "yes"})
    sign_in(desk)
    desk.world.admin("group", "create", "keepers")
    desk.world.admin("group", "give", "keepers", "store", "keeper")
    desk.world.admin("group", "add", "keepers", ME)
    browser = desk.world.signed_in()
    made = browser.submit(
        "/account/tokens",
        **{"audience": "store", "name": "Backup", "days": "9", "scope.put": "yes"},
    )
    assert made.status_code == 200, made.text
    assert count(desk, PersonalToken) == 1

    # Not at once: a process may not know yet that it is disabled.
    assert do(desk, "store", "disable").status_code == 303
    assert do(desk, "store", "remove").status_code == 409
    desk.world.clock.advance(seconds=60)
    asked = desk.send("/applications/store/remove", "/applications/store")
    assert "1 roles of groups, 1 personal tokens" in asked.text
    assert "Links" not in asked.text or "does not answer any more to" in asked.text
    assert accept(desk, asked).status_code == 303
    assert desk.console.get("/applications/store").status_code == 404
    assert count(desk, GroupRole) == count(desk, PersonalToken) == 0
    with desk.world.service.sessions() as db:
        assert db.scalars(select(Consent.audiences)).all() == [[API]]
        links = db.scalars(select(Application)).one()
        assert links.declaration["audiences"] == [API]
        assert db.scalars(
            select(Grant.audiences).where(Grant.client_id == "links")
        ).all() == [[API]]
    # Another one that takes the name starts with nothing.
    assert add(desk, SERVICE, name="Other store").status_code == 200
    assert count(desk, GroupRole) == count(desk, PersonalToken) == 0


def test_the_applications_of_the_settings_are_only_read(desk: Desk) -> None:
    page = desk.get("/applications/ours")
    assert "in Git" in page
    assert "/applications/ours/" not in page
    csrf = hidden(desk.get("/"))["csrf"]
    for act in ("change", "secret", "previous-secret", "disable", "enable", "remove"):
        answer = desk.post(
            f"/applications/ours/{act}", csrf=csrf, version="1", overlap="0"
        )
        assert answer.status_code in (404, 409), act
    for name in ("nothing", "console", "A", "%00"):
        assert desk.console.get(f"/applications/{name}").status_code == 404
        assert desk.console.get(f"/applications/{name}/change").status_code == 404


def test_what_is_written_is_escaped(desk: Desk) -> None:
    name = "<script>alert(1)</script>"
    uri = 'https://links.test/"><script>alert(1)</script>'
    add(desk, WEB, name=name)
    add(desk, WEB, name=name, redirect_uris=uri)
    assert change(desk, "links", WEB, name=name + "2").status_code == 303
    for path in ("/applications", "/applications/links", "/applications/links/change"):
        assert "<script>alert" not in desk.get(path)
    assert "<script>alert" not in add(desk, WEB, name=name, redirect_uris=uri).text


def test_a_service_is_not_removed_while_another_one_starts_to_call_it(
    desk: Desk,
) -> None:
    add(desk, SERVICE)
    do(desk, "store", "disable")
    desk.world.clock.advance(seconds=60)
    asked = desk.send("/applications/store/remove", "/applications/store")
    csrf = hidden(asked.text)["csrf"]
    calling = {**WEB, "audience.store": "yes", "csrf": csrf}
    with ThreadPoolExecutor(2) as pool:
        removed = pool.submit(accept, desk, asked)
        added = pool.submit(desk.post, "/applications", "https://admin.test", **calling)
        removed.result()
        added.result()
    with desk.world.service.sessions() as db:
        rows = {row.id: row.declaration for row in db.scalars(select(Application))}
    if "store" not in rows and "links" in rows:
        assert "store" not in rows["links"]["audiences"]


def test_every_administrator_is_told(desk: Desk) -> None:
    desk.world.open_account("second@mail.test", PASSWORD, "--administrator")
    with desk.world.service.sessions.begin() as db:
        second = addresses.account_of(db, "second@mail.test")
        assert second
        addresses.give(desk.world.service, db, second, "second@other.test")
    desk.world.open_account("gone@mail.test", PASSWORD, "--administrator")
    desk.world.admin("disable", "gone@mail.test")
    desk.world.open_account()
    box = desk.world.mailbox.messages

    def told() -> list[str]:
        found = [(to, text) for to, _, text in box]
        box.clear()
        everywhere = [BOSS, "second@mail.test", "second@other.test"]
        assert sorted(to for to, _ in found) == everywhere
        assert "boss@mail.test did it in the console" in found[0][1]
        assert "192.0.2.7" in found[0][1]
        return [text.splitlines()[0] for _, text in found]

    box.clear()
    add(desk, WEB)
    assert "The application Links (links) was added." in told()
    asked = desk.send("/applications/links/secret", "/applications/links", overlap="1")
    # Nothing is told before it is done, nor for what is refused.
    assert add(desk, WEB).status_code == 400
    assert not box
    secret = accept(desk, asked)
    said = " ".join(text for _, _, text in box)
    found = re.search(r'class="key">([\w-]+)<', secret.text)
    assert found
    assert found[1] not in said
    assert "The secret of the application Links (links) was replaced." in told()
    change(desk, "links", WEB, roles="reader")
    assert "The application Links (links) was changed: roles." in told()
    for act, word in (("disable", "disabled"), ("enable", "enabled again")):
        do(desk, "links", act)
        assert f"The application Links (links) was {word}." in told()
    do(desk, "links", "disable")
    box.clear()
    desk.world.clock.advance(seconds=60)
    do(desk, "links", "remove")
    assert "The application Links (links) was removed." in told()


def test_the_scopes_of_a_service(desk: Desk) -> None:
    desk.world.open_account()
    offered = "put: Add things\nget: Read things"
    assert add(desk, SERVICE, service_scopes=offered).status_code == 200
    assert "get: Read things" in desk.get("/applications/store")
    asks = {**WEB, "audience.store": "yes", "scope.store:put": "yes"}
    assert "It may ask for put: Add things" in desk.get("/new-application?kind=web")
    # Not one that the service does not declare, and none without the service.
    assert add(desk, asks, **{"scope.store:drop": "yes"}).status_code == 400
    assert add(desk, asks).status_code == 200

    browser = desk.world.signed_in()
    wanted = ask(desk, scope="openid store:put store:get")
    where = browser.get(wanted).headers["location"]
    page = browser.get(where).text
    assert "Add things" in page
    assert "Read things" not in page
    answer = browser.submit("/consent", where, answer="accept")
    token = trade(desk, returned(answer)["code"]).json()["access_token"]
    assert scope_of(desk, token) == "openid store:put"

    # Other words: who accepted the first ones is asked again.
    said = desk.send(
        "/applications/store/change",
        "/applications/store/change",
        **part(SERVICE),
        service_scopes="put: Add and remove things\nget: Read things",
    )
    assert "the 1 people who accepted it" in said.text
    assert accept(desk, said).status_code == 303
    assert browser.get(wanted).headers["location"].startswith("/consent")
    assert scope_of(desk, token) == "openid store:put"

    # Removed: at once, for everybody, and for the applications that asked for it.
    said = desk.send(
        "/applications/store/change",
        "/applications/store/change",
        **part(SERVICE),
        service_scopes="get: Read things",
    )
    assert "The scope put is removed" in said.text
    assert accept(desk, said).status_code == 303
    assert scope_of(desk, token) == "openid"
    with desk.world.service.sessions() as db:
        links = db.get_one(Application, "links")
        assert links.declaration["scopes"] == ["openid", "email", "roles"]
    # Declared again, it gives nothing back.
    assert change(desk, "store", SERVICE, service_scopes=offered).status_code == 303
    assert scope_of(desk, token) == "openid"


def test_a_removed_service_takes_its_scopes_with_it(desk: Desk) -> None:
    desk.world.open_account()
    add(desk, SERVICE, service_scopes="put: Add things")
    add(desk, WEB, **{"audience.store": "yes", "scope.store:put": "yes"})
    browser = desk.world.signed_in()
    where = browser.get(ask(desk, scope="openid store:put")).headers["location"]
    answer = browser.submit("/consent", where, answer="accept")
    assert trade(desk, returned(answer)["code"]).status_code == 200
    do(desk, "store", "disable")
    desk.world.clock.advance(seconds=60)
    assert do(desk, "store", "remove").status_code == 303
    with desk.world.service.sessions() as db:
        assert db.scalars(select(Consent.scopes)).all() == [["openid"]]
        kept = select(Grant.scopes).where(Grant.client_id == "links")
        assert db.scalars(kept).all() == [["openid"]]
        scopes = db.get_one(Application, "links").declaration["scopes"]
        assert "store:put" not in scopes


@pytest.mark.parametrize("wrong", ["put", "put:", "Put: a", "put: a\nput: b"])
def test_a_scope_has_a_name_and_words(desk: Desk, wrong: str) -> None:
    assert add(desk, SERVICE, service_scopes=wrong).status_code == 400
