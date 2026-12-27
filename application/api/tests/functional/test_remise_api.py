# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: a shed that lends, over the api and a real PostgreSQL."""

import json
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from vps_api.main import create_app
from vps_api.remise import routes
from vps_api.remise.limits import MAX_REQUEST, Rate
from vps_bdd.engine import create_engine, create_sessions

Counts = dict[str, int]


@pytest.fixture
def engine(database_url: str) -> Iterator[Engine]:
    engine = create_engine({"DATABASE_URL": database_url})
    yield engine
    engine.dispose()


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    with TestClient(create_app([], create_sessions(engine))) as client:
        yield client


class Shed:
    """The counter of a keeper."""

    def __init__(self, client: TestClient, **items: int) -> None:
        self.client = client
        answer = client.post("/api/remise/sheds", json={"name": "Shed"})
        assert answer.status_code == 201, answer.text
        self.key = answer.json()["key"]
        self.items: dict[str, str] = {}
        for name, stock in items.items():
            made = self.ok("POST", "/items", {"name": name, "stock": stock})
            self.items[name] = made["id"]
        self.today = date.fromisoformat(self.read()["today"])

    def call(
        self, method: str, path: str, body: Any = None, secret: str = ""
    ) -> httpx.Response:
        headers = {"Authorization": f"Bearer {secret or self.key}"}
        url = f"/api/remise{path}"
        answer: httpx.Response = self.client.request(
            method, url, json=body, headers=headers
        )
        return answer

    def ok(self, method: str, path: str, body: Any = None, secret: str = "") -> Any:
        answer = self.call(method, path, body, secret)
        assert answer.is_success, answer.text
        return answer.json() if answer.content else None

    def refused(
        self, method: str, path: str, body: Any = None, secret: str = ""
    ) -> Any:
        answer = self.call(method, path, body, secret)
        assert answer.status_code in (401, 404, 409, 422), answer.text
        return answer.json()["detail"]

    def read(self) -> Any:
        return self.ok("GET", "/shed")

    def day(self, number: int) -> str:
        return (self.today + timedelta(days=number)).isoformat()

    def wish(self, first: int, last: int, **counts: int) -> dict[str, Any]:
        return {
            "borrower": "Club",
            "contact": "Ada",
            "phone": "06 39 98 00 01",
            "first_day": self.day(first),
            "last_day": self.day(last),
            "lines": [
                {"item_id": self.items[name], "count": count}
                for name, count in counts.items()
            ],
        }

    def lend(self, first: int, last: int, **counts: int) -> str:
        loan = str(uuid4())
        self.ok("PUT", f"/loans/{loan}", self.wish(first, last, **counts))
        return loan

    def free(self, first: int, last: int) -> dict[str, Any]:
        days = f"first_day={self.day(first)}&last_day={self.day(last)}"
        found = self.ok("GET", f"/availability?{days}")["items"]
        names = {item: name for name, item in self.items.items()}
        return {names[one["item_id"]]: one for one in found}

    def count(self, **lines: Any) -> dict[str, Any]:
        """The body of a departure, with numbers, or of a return, with states."""
        return {
            "id": str(uuid4()),
            "lines": [
                {
                    "item_id": self.items[name],
                    **(value if isinstance(value, dict) else {"count": value}),
                }
                for name, value in lines.items()
            ],
        }

    def go(self, loan: str, **counts: int) -> str:
        body = self.count(**counts)
        self.ok("POST", f"/loans/{loan}/departure", body)
        return str(body["id"])

    def loan(self, loan: str) -> Any:
        return next(one for one in self.read()["loans"] if one["id"] == loan)


@pytest.fixture
def open_shed(client: TestClient) -> Callable[..., Shed]:
    return lambda **items: Shed(client, **items)


@pytest.fixture
def shed(open_shed: Callable[..., Shed]) -> Shed:
    return open_shed(chairs=100, tents=4)


def make_late(engine: Engine, loan: str, days: int = 10) -> None:
    """Time cannot be moved: the loan is."""
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE remise_loan SET first_day = first_day - :days,"
                " last_day = last_day - :days WHERE id = :loan"
            ),
            {"days": days, "loan": loan},
        )


def test_what_is_promised_is_not_free(shed: Shed) -> None:
    shed.lend(1, 4, chairs=80, tents=2)

    free = shed.free(4, 6)
    assert (free["chairs"]["free"], free["chairs"]["days"]) == (20, [20, 100, 100])
    assert [(one["kind"], one["quantity"]) for one in free["tents"]["why"]] == [
        ("promised", 2)
    ]
    assert shed.free(5, 6)["chairs"] == {
        "item_id": shed.items["chairs"],
        "stock": 100,
        "free": 100,
        "days": [100, 100],
        "why": [],
    }


def test_a_loan_is_promised_whole_or_not_at_all(shed: Shed) -> None:
    shed.lend(1, 4, chairs=80)

    error = shed.refused(
        "PUT", f"/loans/{uuid4()}", shed.wish(2, 3, tents=1, chairs=21)
    )

    assert error["code"] == "not_enough"
    assert error["items"] == [
        {"item_id": shed.items["chairs"], "free": 20, "wanted": 21}
    ]
    assert shed.free(2, 3)["tents"]["free"] == 4
    assert len(shed.read()["loans"]) == 1


def test_people_who_ask_at_the_same_time_never_get_the_same_chairs(shed: Shed) -> None:
    def ask(number: int) -> int:
        # In one order or the other: neither blocks the other.
        names = ["chairs", "tents"][:: 1 if number % 2 else -1]
        wish = shed.wish(1, 3, **{name: 9 if name == "chairs" else 1 for name in names})
        return shed.call("PUT", f"/loans/{uuid4()}", wish).status_code

    with ThreadPoolExecutor(5) as pool:
        answers = sorted(pool.map(ask, range(25)))

    # There are only 4 tents.
    assert answers == [204] * 4 + [409] * 21
    assert shed.free(1, 3)["chairs"]["free"] == 100 - 4 * 9
    assert shed.free(1, 3)["tents"]["free"] == 0


def test_a_request_sent_twice_makes_one_loan(shed: Shed) -> None:
    loan = str(uuid4())
    wish = shed.wish(1, 3, chairs=60)

    with ThreadPoolExecutor(4) as pool:
        send = [pool.submit(shed.call, "PUT", f"/loans/{loan}", wish) for _ in range(4)]
        assert [one.result().status_code for one in send] == [204] * 4

    assert shed.free(1, 3)["chairs"]["free"] == 40
    other = shed.wish(1, 3, chairs=10)
    assert shed.refused("PUT", f"/loans/{loan}", other)["code"] == "already_sent"


def test_what_is_late_is_not_free_until_another_day_is_agreed(
    shed: Shed, engine: Engine
) -> None:
    loan = shed.lend(0, 2, chairs=30)
    shed.go(loan, chairs=30)
    make_late(engine, loan)

    assert shed.loan(loan)["state"] == "late"
    assert shed.free(200, 201)["chairs"]["free"] == 70
    (why,) = shed.free(200, 201)["chairs"]["why"]
    assert (why["kind"], why["last_day"]) == ("late", shed.day(-8))

    shed.ok("POST", f"/loans/{loan}/extend", {"last_day": shed.day(3)})
    assert shed.loan(loan)["state"] == "out"
    assert shed.free(3, 3)["chairs"]["free"] == 70
    assert shed.free(4, 4)["chairs"]["free"] == 100


def test_a_loan_is_not_extended_over_the_promise_of_another(shed: Shed) -> None:
    loan = shed.lend(0, 2, chairs=60)
    shed.lend(4, 5, chairs=50)

    error = shed.refused("POST", f"/loans/{loan}/extend", {"last_day": shed.day(4)})
    assert error["code"] == "not_enough"
    assert error["items"][0]["free"] == 50
    shed.ok("POST", f"/loans/{loan}/extend", {"last_day": shed.day(3)})
    shed.ok("POST", f"/loans/{loan}/extend", {"last_day": shed.day(0)})
    assert shed.free(1, 3)["chairs"]["free"] == 100


def test_a_cancelled_loan_gives_everything_back(shed: Shed) -> None:
    loan = shed.lend(1, 3, chairs=60)

    shed.ok("POST", f"/loans/{loan}/cancel")
    shed.ok("POST", f"/loans/{loan}/cancel")

    assert shed.free(1, 3)["chairs"]["free"] == 100
    assert shed.loan(loan)["state"] == "cancelled"
    body = shed.count(chairs=60)
    error = shed.refused("POST", f"/loans/{loan}/departure", body)
    assert error["code"] == "already_gone"


def test_only_what_was_counted_leaves(shed: Shed) -> None:
    loan = shed.lend(0, 2, chairs=60, tents=1)
    path = f"/loans/{loan}/departure"

    for body, code in (
        (shed.count(chairs=61, tents=1), "more_than_promised"),
        (shed.count(chairs=60), "nothing_counted"),
        (shed.count(chairs=0, tents=0), "nothing_counted"),
    ):
        assert shed.refused("POST", path, body)["code"] == code
    shed.go(loan, chairs=55, tents=0)

    assert shed.free(0, 2)["chairs"]["free"] == 45
    assert shed.free(0, 2)["tents"]["free"] == 4
    assert shed.refused("POST", f"/loans/{loan}/cancel")["code"] == "already_gone"


def test_leaving_before_the_first_day_needs_free_days(shed: Shed) -> None:
    shed.lend(0, 1, chairs=50)
    loan = shed.lend(2, 4, chairs=60)
    path = f"/loans/{loan}/departure"

    error = shed.refused("POST", path, shed.count(chairs=60))
    assert (error["code"], error["items"][0]["free"]) == ("not_enough", 50)
    # Fewer can go.
    shed.go(loan, chairs=50)
    assert shed.loan(loan)["first_day"] == shed.day(0)
    assert shed.free(0, 0)["chairs"]["free"] == 0


def test_what_comes_back_is_counted_by_state(shed: Shed) -> None:
    loan = shed.lend(0, 2, chairs=60)
    shed.go(loan, chairs=60)
    path = f"/loans/{loan}/return"
    first = shed.count(chairs={"good": 40, "dirty": 5, "broken": 2})

    # Twice at once, and once more: the network is bad behind the hall.
    with ThreadPoolExecutor(2) as pool:
        sent = [pool.submit(shed.call, "POST", path, first) for _ in range(2)]
        assert [one.result().status_code for one in sent] == [204, 204]
    shed.ok("POST", path, first)

    # 13 are still out, and 7 cannot be lent.
    chairs = shed.free(0, 0)["chairs"]
    assert chairs["free"] == 80
    assert {one["kind"]: one["quantity"] for one in chairs["why"]} == {
        "out": 13,
        "dirty": 5,
        "broken": 2,
    }
    assert shed.free(3, 3)["chairs"]["free"] == 93
    too_many = shed.count(chairs={"good": 14})
    assert shed.refused("POST", path, too_many)["code"] == "more_than_out"

    shed.ok("POST", path, shed.count(chairs={"good": 12, "missing": 1}))
    assert shed.loan(loan)["state"] == "closed"
    assert shed.free(0, 0)["chairs"]["free"] == 92
    counts = [one["lines"][0]["still_out"] for one in shed.loan(loan)["handovers"][1:]]
    assert counts == [13, 0]


def test_what_is_aside_comes_back_or_is_gone_for_good(shed: Shed) -> None:
    hold = str(uuid4())
    body = {
        "id": hold,
        "item_id": shed.items["chairs"],
        "quantity": 10,
        "reason": "broken",
    }
    shed.ok("POST", "/holds", body)
    shed.ok("POST", "/holds", body)
    assert shed.free(0, 0)["chairs"]["free"] == 90

    path = f"/holds/{hold}/lift"
    repaired = {"held": 10, "quantity": 6}
    shed.ok("POST", path, repaired)
    assert shed.refused("POST", path, repaired)["code"] == "changed"
    assert shed.free(0, 0)["chairs"]["free"] == 96
    shed.ok("POST", path, {"held": 4, "quantity": 4, "gone": True})

    chairs = shed.free(0, 0)["chairs"]
    assert (chairs["stock"], chairs["free"]) == (96, 96)
    assert shed.refused("POST", path, repaired)["code"] == "unknown_hold"


def test_a_broken_promise_is_announced(shed: Shed) -> None:
    assert shed.read()["shortages"] == []
    loan = shed.lend(3, 5, tents=3)
    shed.lend(20, 21, tents=1)
    body = {
        "id": str(uuid4()),
        "item_id": shed.items["tents"],
        "quantity": 3,
        "reason": "dirty",
        "until": shed.day(6),
    }
    shed.ok("POST", "/holds", body)

    assert shed.read()["shortages"] == [
        {
            "item_id": shed.items["tents"],
            "first_day": shed.day(3),
            "count": 2,
            "loans": [loan],
        }
    ]


def test_the_code_of_a_crate_only_opens_the_signature(shed: Shed) -> None:
    shed.ok("POST", f"/items/{shed.items['chairs']}/crates", {"label": "Cart"})
    shed.ok("POST", f"/items/{shed.items['tents']}/crates", {"label": "Bag"})
    tags = {one["label"]: one["tag"] for one in shed.ok("GET", "/labels")}
    loan = shed.lend(0, 2, chairs=60)
    crate = {"shed": "Shed", "item": "chairs", "label": "Cart", "waiting": []}
    assert shed.ok("GET", "/crate", secret=tags["Cart"]) == crate
    handover = shed.go(loan, chairs=58)

    seen = shed.call("GET", "/crate", secret=tags["Cart"])
    (waiting,) = seen.json()["waiting"]
    assert waiting["lines"] == [{"item": "chairs", "asked": 60, "went": 58}]
    assert "Ada" not in seen.text and "06 39" not in seen.text
    # The code of a bag of tents says nothing of a loan of chairs.
    assert shed.ok("GET", "/crate", secret=tags["Bag"])["waiting"] == []
    path = f"/crate/{handover}/sign"
    name = {"signer": "Ada", "remark": "Two seats are torn"}
    assert shed.refused("POST", path, name, tags["Bag"])["code"] == "unknown_handover"

    shed.ok("POST", path, name, tags["Cart"])
    shed.ok("POST", path, name, tags["Cart"])
    other = {"signer": "Eve"}
    assert shed.refused("POST", path, other, tags["Cart"])["code"] == "already_signed"
    assert shed.ok("GET", "/crate", secret=tags["Cart"]) == crate
    (signed,) = shed.loan(loan)["handovers"]
    assert (signed["signer"], signed["signed_on"]) == ("Ada", "crate")
    assert signed["remark"] == "Two seats are torn"
    # And nothing else.
    for method, url in (("GET", "/shed"), ("GET", "/labels"), ("DELETE", "/shed")):
        assert shed.refused(method, url, secret=tags["Cart"])["code"] == "unknown_link"


def test_the_time_to_sign_ends_and_starts_again(shed: Shed, engine: Engine) -> None:
    made = shed.ok("POST", f"/items/{shed.items['chairs']}/crates", {"label": "Cart"})
    (label,) = shed.ok("GET", "/labels")
    handover = shed.go(shed.lend(0, 2, chairs=60), chairs=60)
    with engine.begin() as connection:
        connection.execute(text("UPDATE remise_handover SET open_until = now()"))

    name = {"signer": "Ada"}
    path = f"/crate/{handover}/sign"
    assert shed.ok("GET", "/crate", secret=label["tag"])["waiting"] == []
    error = shed.refused("POST", path, name, label["tag"])
    assert error["code"] == "signature_closed"
    shed.ok("POST", f"/handovers/{handover}/open")
    assert len(shed.ok("GET", "/crate", secret=label["tag"])["waiting"]) == 1
    # A label that was lost opens nothing any more.
    shed.ok("DELETE", f"/crates/{made['id']}")
    assert shed.refused("GET", "/crate", secret=label["tag"])["code"] == "unknown_link"
    shed.ok("POST", f"/handovers/{handover}/sign", name)


def test_a_key_opens_one_shed(shed: Shed, open_shed: Callable[..., Shed]) -> None:
    other = open_shed(chairs=5)
    loan = shed.lend(0, 2, chairs=60)
    crate = shed.ok("POST", f"/items/{shed.items['chairs']}/crates", {"label": "Cart"})
    handover = shed.go(loan, chairs=60)
    hold = {
        "id": str(uuid4()),
        "item_id": shed.items["chairs"],
        "quantity": 1,
        "reason": "dirty",
    }
    shed.ok("POST", "/holds", hold)
    item = f"/items/{shed.items['chairs']}"
    before = shed.read()

    for method, path, body in (
        ("PUT", item, {"name": "x", "stock": 1}),
        ("DELETE", item, None),
        ("POST", f"{item}/crates", {"label": "x"}),
        ("DELETE", f"/crates/{crate['id']}", None),
        ("POST", "/holds", {**hold, "id": str(uuid4())}),
        ("POST", f"/holds/{hold['id']}/lift", {"held": 1, "quantity": 1}),
        ("PUT", f"/loans/{uuid4()}", shed.wish(0, 1, chairs=1)),
        ("POST", f"/loans/{loan}/extend", {"last_day": shed.day(5)}),
        ("POST", f"/loans/{loan}/cancel", None),
        ("POST", f"/loans/{loan}/departure", shed.count(chairs=1)),
        ("POST", f"/loans/{loan}/return", shed.count(chairs={"good": 1})),
        ("POST", f"/handovers/{handover}/open", None),
        ("POST", f"/handovers/{handover}/sign", {"signer": "Eve"}),
    ):
        assert other.refused(method, path, body)["code"].startswith("unknown_"), path
    assert other.refused("PUT", f"/loans/{loan}", other.wish(0, 1, chairs=1))
    assert shed.read() == before


def test_an_unknown_link_opens_nothing_and_cannot_be_guessed(shed: Shed) -> None:
    for secret in ("remise_key_" + "a" * 43, "sesame", shed.key[:-1]):
        assert shed.refused("GET", "/shed", secret=secret)["code"] == "unknown_link"
    codes = [
        shed.call("GET", "/shed", secret=shed.key[:-1]).status_code for _ in range(70)
    ]
    assert codes[-1] == 429


def test_the_database_does_not_have_the_secrets(shed: Shed, engine: Engine) -> None:
    shed.ok("POST", f"/items/{shed.items['chairs']}/crates", {"label": "Cart"})
    tag = shed.ok("GET", "/labels")[0]["tag"]

    with engine.connect() as connection:
        rows = [
            str(connection.execute(text(f"SELECT * FROM {table}")).all())  # noqa: S608
            for table in ("remise_shed", "remise_crate")
        ]
    assert shed.key[11:] not in "".join(rows) and tag[13:] not in "".join(rows)


def test_people_are_forgotten_after_the_return(shed: Shed, engine: Engine) -> None:
    done, going_on = shed.lend(0, 2, chairs=6), shed.lend(0, 2, chairs=6)
    handover = shed.go(done, chairs=6)
    shed.ok("POST", f"/handovers/{handover}/sign", {"signer": "Ada"})
    shed.ok("POST", f"/loans/{done}/return", shed.count(chairs={"good": 6}))

    def a_day_later(days: int) -> None:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE remise_loan SET closed_at = closed_at - make_interval(days => :days)"
                ),
                {"days": days},
            )
            connection.execute(text("UPDATE remise_shed SET used_on = used_on - 1"))

    a_day_later(29)
    assert shed.loan(done)["phone"]
    a_day_later(2)
    assert (shed.loan(done)["phone"], shed.loan(done)["contact"]) == ("", "")
    assert shed.loan(done)["handovers"][0]["signer"] == ""
    assert shed.loan(going_on)["phone"]
    a_day_later(400)
    assert [loan["id"] for loan in shed.read()["loans"]] == [going_on]


def test_a_shed_is_deleted_with_everything(shed: Shed, engine: Engine) -> None:
    shed.ok("POST", f"/items/{shed.items['chairs']}/crates", {"label": "Cart"})
    loan = shed.lend(0, 2, chairs=60)
    shed.go(loan, chairs=60)
    shed.ok("POST", f"/loans/{loan}/return", shed.count(chairs={"dirty": 6}))

    shed.ok("DELETE", "/shed")

    assert shed.refused("GET", "/shed")["code"] == "unknown_link"
    with engine.connect() as connection:
        for table in ("shed", "item", "crate", "loan", "line", "hold", "handover"):
            count = connection.scalar(text(f"SELECT count(*) FROM remise_{table}"))  # noqa: S608
            assert count == 0, table


def test_a_shed_that_nobody_opens_goes_away(
    shed: Shed, open_shed: Callable[..., Shed], engine: Engine
) -> None:
    with engine.begin() as connection:
        connection.execute(text("UPDATE remise_shed SET used_on = used_on - 366"))
    open_shed()
    assert shed.refused("GET", "/shed")["code"] == "unknown_link"


def test_an_example_goes_away_sooner(shed: Shed, engine: Engine) -> None:
    example = shed.client.post("/api/remise/sheds/example").json()["key"]
    with engine.begin() as connection:
        connection.execute(text("UPDATE remise_shed SET used_on = used_on - 8"))
    Shed(shed.client)

    assert shed.refused("GET", "/shed", secret=example)["code"] == "unknown_link"
    assert shed.read()["name"] == "Shed"


def test_an_item_that_was_lent_keeps_its_name(shed: Shed) -> None:
    shed.lend(0, 1, chairs=1)
    chairs, tents = (f"/items/{shed.items[name]}" for name in ("chairs", "tents"))

    assert shed.refused("DELETE", chairs)["code"] == "was_lent"
    body = {"name": "tents", "stock": 1}
    assert shed.refused("PUT", chairs, body)["code"] == "name_taken"
    assert shed.refused("POST", "/items", body)["code"] == "name_taken"
    shed.ok("DELETE", tents)


def test_days_have_limits(shed: Shed) -> None:
    for first, last in ((-1, 2), (0, 62), (725, 731)):
        path = f"/loans/{uuid4()}"
        error = shed.refused("PUT", path, shed.wish(first, last, chairs=1))
        assert error["code"] in ("past", "too_long", "too_far")
    assert shed.refused("PUT", f"/loans/{uuid4()}", shed.wish(3, 2, chairs=1))
    shed.lend(0, 61, chairs=1)


def test_the_example_shows_a_late_loan_and_a_shortage(client: TestClient) -> None:
    shed = Shed(client)
    shed.key = client.post("/api/remise/sheds/example").json()["key"]

    example = shed.read()

    assert example["example"] is True
    states = {loan["borrower"]: loan["state"] for loan in example["loans"]}
    assert sorted(states.values()) == ["late", "out", "promised", "promised"]
    (short,) = example["shortages"]
    assert short["count"] == 1
    (tag, *_) = (one["tag"] for one in shed.ok("GET", "/labels"))
    assert shed.ok("GET", "/crate", secret=tag)["shed"] == example["name"]


NASTY: list[Any] = [
    None,
    True,
    -1,
    2**31,
    2**70,
    1.5,
    "",
    "\x00",
    "\ud800",
    "' OR 1=1 --",
    "x" * 5000,
    "2026-02-31",
    "9999-12-31",
    "\u202e",
    [],
    [[]],
    {},
    {"id": "x"},
]


@pytest.mark.parametrize("who", ["key", "tag"])
def test_no_request_makes_an_error_500(
    shed: Shed, monkeypatch: pytest.MonkeyPatch, who: str
) -> None:
    """Every route, with each field of a good body replaced by something else."""
    monkeypatch.setattr(routes, "WRITES", Rate(1_000_000, 3600))
    monkeypatch.setattr(routes, "NEW_SHEDS", Rate(5, 3600))
    monkeypatch.setattr(routes, "BAD_SECRETS", Rate(1_000_000, 3600))
    shed.ok("POST", f"/items/{shed.items['chairs']}/crates", {"label": "Cart"})
    secret = shed.key if who == "key" else shed.ok("GET", "/labels")[0]["tag"]
    loan = shed.lend(0, 2, chairs=60)
    handover = shed.go(loan, chairs=60)
    hold = {"item_id": shed.items["tents"], "quantity": 1, "reason": "dirty"}
    good: list[tuple[str, str, dict[str, Any]]] = [
        ("POST", "/sheds", {"name": "x"}),
        ("POST", "/items", {"name": "x", "stock": 1}),
        ("PUT", f"/items/{shed.items['tents']}", {"name": "tents", "stock": 4}),
        ("POST", f"/items/{shed.items['tents']}/crates", {"label": "x"}),
        ("POST", "/holds", {**hold, "id": str(uuid4()), "until": None, "note": ""}),
        ("POST", f"/holds/{uuid4()}/lift", {"held": 1, "quantity": 1, "gone": True}),
        ("PUT", f"/loans/{uuid4()}", shed.wish(0, 1, tents=1)),
        ("POST", f"/loans/{loan}/extend", {"last_day": shed.day(3)}),
        ("POST", f"/loans/{loan}/departure", {**shed.count(chairs=1), "note": ""}),
        ("POST", f"/loans/{loan}/return", shed.count(chairs={"good": 1, "dirty": 1})),
        ("POST", f"/handovers/{handover}/sign", {"signer": "x", "remark": "y"}),
        ("POST", f"/crate/{handover}/sign", {"signer": "x", "remark": "y"}),
    ]
    seen = set()

    def send(method: str, path: str, body: Any) -> None:
        headers = {
            "Authorization": f"Bearer {secret}",
            "Content-Type": "application/json",
        }
        content = json.dumps(body).encode()
        url = f"/api/remise{path}"
        answer = shed.client.request(method, url, content=content, headers=headers)
        assert answer.status_code < 500, (method, path, body, answer.text)
        seen.add(answer.status_code)

    for method, path, body in good:
        for bad in NASTY:
            send(method, path, bad)
            for field, value in body.items():
                send(method, path, {**body, field: bad})
                if isinstance(value, list):
                    for inner in value[0]:
                        lines = [{**value[0], inner: bad}]
                        send(method, path, {**body, field: lines})
        send(method, path.replace("-", "%00"), body)
    for query in (
        "",
        "?first_day=x&last_day=y",
        "?first_day=0001-01-01&last_day=9999-12-31",
    ):
        send("GET", f"/availability{query}", None)
    assert 422 in seen


def test_a_large_request_is_refused(client: TestClient) -> None:
    answer = client.post("/api/remise/sheds", content=b" " * (MAX_REQUEST + 1))
    assert answer.status_code == 413
