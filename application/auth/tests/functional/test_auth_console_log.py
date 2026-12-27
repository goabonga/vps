# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""An administrator reads who did what."""

import csv
import io
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from auth_console import BOSS, Desk, open_console
from auth_world import API, ME, World
from sqlalchemy import func, select

import vps_auth
from vps_auth import journal
from vps_auth.models import Event


@pytest.fixture
def desk(make_world: Callable[..., World]) -> Desk:
    made = open_console(make_world)
    made.world.open_account()
    made.enter()
    return made


def shown(page: str) -> list[str]:
    found = re.search(r'<ul class="rows log">.*?</ul>', page, re.S)
    return re.findall(r"<li><div><strong>([\w-]+)</strong>", found[0]) if found else []


def search(desk: Desk, **values: str) -> list[str]:
    answer = desk.send("/log", "/log", **values)
    assert answer.status_code == 200, answer.text
    return shown(answer.text)


def prepare(desk: Desk) -> None:
    desk.world.admin("group", "create", "readers")
    desk.send("/groups", "/groups", name="editors")
    desk.send("/groups/editors/give", "/groups/editors", role=f"{API}:editor")
    desk.send("/groups/editors/add", "/groups/editors", email=ME)
    desk.send("/groups/editors/rename", "/groups/editors", name="writers")
    desk.world.signed_in()


def test_who_did_what_is_shown(desk: Desk) -> None:
    prepare(desk)
    page = desk.get("/log")
    # The newest first. What people did themselves is only shown when it is asked.
    assert shown(page)[:6] == [
        *("group-renamed", "member-added", "role-given", "group-made"),
        *("group-made", "console-entered"),
    ]
    assert "sign-in" not in shown(page)
    text = " ".join(re.sub(r"<[^>]+>", "", page).split())
    assert f"by {BOSS}, to {ME}, from 192.0.2.7" in text
    assert "name: editors &rarr; writers" in text
    assert "by a command" in text


def test_a_stranger_is_not_the_owner_of_the_account(desk: Desk) -> None:
    desk.world.browser().submit("/sign-in", email=ME, password="not this one")
    assert "sign-in-refused" not in search(desk, actor=ME, what="everything")
    page = desk.send("/log", "/log", kind="sign-in-refused", what="everything").text
    assert f"by somebody, to {ME}" in page


def test_the_log_is_searched(desk: Desk) -> None:
    prepare(desk)
    assert "sign-in" in search(desk, what="everything")
    assert set(search(desk, what="commands")) == {"group-made", "invited"}
    assert search(desk, person=ME) == ["member-added"]
    assert "sign-in" in search(desk, person=ME, what="everything")
    number = str(desk.world.account(BOSS).id)
    assert search(desk, actor=BOSS) == search(desk, actor=number)
    assert "role-given" in search(desk, actor=BOSS)
    assert "member-added" not in search(desk, actor=ME, what="everything")
    assert search(desk, client=API) == ["role-given"]
    assert search(desk, kind="group-made") == ["group-made"] * 2
    today = desk.world.service.now()
    assert search(desk, since=f"{today:%Y-%m-%d}", until=f"{today:%Y-%m-%d}")
    assert search(desk, until="2020-01-01") == []
    assert search(desk, since="2999-01-01") == []


@pytest.mark.parametrize(
    "wrong",
    [
        {"actor": "nobody@mail.test"},
        {"person": "<script>alert(1)</script>"},
        {"since": "yesterday"},
        {"until": "9999-12-31"},
        {"kind": "other"},
        {"before": "-1"},
        {"before": "9" * 30},
    ],
)
def test_what_cannot_be_searched(desk: Desk, wrong: dict[str, str]) -> None:
    answer = desk.send("/log", "/log", **wrong)
    assert answer.status_code == 400
    assert "<script>alert" not in answer.text


def test_the_log_has_pages(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    prepare(desk)
    everything = search(desk)
    monkeypatch.setattr(journal.read, "__defaults__", (None, 2))
    page, found = desk.get("/log"), []
    while True:
        found += shown(page)
        older = re.search(r'name="before" value="(\d+)"', page)
        if older is None:
            break
        page = desk.send("/log", "/log", before=older[1]).text
    assert found == everything


def test_the_log_is_exported(desk: Desk) -> None:
    prepare(desk)
    hostile = '=HYPERLINK("https://evil.test")'
    with desk.world.service.sessions.begin() as db:
        desk.world.service.record(db, "group-made", detail=hostile)
    answer = desk.send("/log/export", "/log", what="everything")
    assert answer.status_code == 200
    assert answer.headers["content-type"] == "text/csv; charset=utf-8"
    assert answer.headers["content-disposition"].startswith("attachment;")
    assert answer.headers["cache-control"] == "no-store"
    rows = list(csv.DictReader(io.StringIO(answer.text)))
    assert rows[0]["detail"] == f"'{hostile}"
    renamed = next(row for row in rows if row["kind"] == "group-renamed")
    assert (renamed["by"], renamed["changes"]) == (
        BOSS,
        '{"name": ["editors", "writers"]}',
    )
    # Who took a copy is known.
    assert search(desk)[0] == "log-exported"
    query = select(Event).where(Event.kind == "log-exported")
    with desk.world.service.sessions() as db:
        event = db.scalars(query).one()
    assert event.detail == f"{len(rows)} lines"
    assert event.actor_id == desk.world.account(BOSS).id
    to, _, text = desk.world.mailbox.messages[-1]
    assert to == BOSS and f"The audit log was exported: {len(rows)} lines." in text


@pytest.mark.parametrize(
    "typed",
    ['=HYPERLINK("a")', 'x;=HYPERLINK("a")', 'x;"=1', "x; @a", "x\n+1", "\tx", " -1"],
)
def test_no_cell_is_a_formula(typed: str) -> None:
    """Also for a program that begins a cell after a semicolon, as in French."""
    at = datetime(2026, 12, 25, tzinfo=UTC)
    changes = [("name", "", typed)]
    line = journal.Line(1, at, "invited", typed, typed, typed, typed, typed, changes)
    row = list(csv.reader(io.StringIO(journal.as_csv([line]))))[1]
    for text in row:
        for part in re.split(r"[;\t\r\n]", text):
            assert part.lstrip(' "')[:1] not in tuple("=+-@"), text
    assert journal.cell("a - b, c=d") == "a - b, c=d"


def test_an_export_is_bounded(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(journal, "MOST", 2)
    answer = desk.send("/log/export", "/log", what="everything")
    assert len(answer.text.splitlines()) == 3
    query = select(Event.detail).where(Event.kind == "log-exported")
    with desk.world.service.sessions() as db:
        assert db.scalars(query).one() == "2 lines, and there are older ones"


def test_an_export_asks_for_a_recent_sign_in(desk: Desk) -> None:
    desk.world.clock.advance(minutes=11)
    assert search(desk)
    answer = desk.send("/log/export", "/log")
    assert answer.headers["location"].startswith("/enter?")


def test_nothing_in_the_console_changes_a_line(desk: Desk) -> None:
    """Neither a page nor the code behind it: only the cleaning removes lines."""
    prepare(desk)
    query = select(Event.id, Event.kind, Event.detail).order_by(Event.id)
    with desk.world.service.sessions() as db:
        before = db.execute(query).all()
    for values in ({}, {"what": "everything"}):
        search(desk, **values)
    desk.send("/log/export", "/log")
    with desk.world.service.sessions() as db:
        assert db.execute(query).all()[: len(before)] == before
        assert db.scalar(select(func.count()).select_from(Event)) == len(before) + 1
    folder = Path(vps_auth.__file__).parent
    for path in [*folder.glob("console/*.py"), folder / "journal.py"]:
        assert not re.search(r"(delete|update|insert)\(Event", path.read_text()), path


def test_every_kind_can_be_chosen() -> None:
    folder = Path(vps_auth.__file__).parent
    written = {
        kind
        for path in folder.rglob("*.py")
        for call in re.findall(r'record\(\s*db,\s*("[^,)]+)', path.read_text())
        for kind in re.findall(r'"([a-z-]+)"', call)
    }
    assert written == set(journal.KINDS)
    assert list(journal.KINDS) == sorted(journal.KINDS)
