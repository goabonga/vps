# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of Quatorze on a real PostgreSQL.

They look for the error that hurts someone: an allergen that is in a dish and that the
public page does not show.
"""

import random
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, text, update

from vps_api.main import create_app
from vps_api.quatorze.allergens import ordered
from vps_bdd.base import Base
from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.quatorze import EXAMPLE_KEPT, KEPT, Kitchen, Sheet

Answer = dict[str, Any]


@pytest.fixture
def engine(database_url: str) -> Iterator[Engine]:
    engine = create_engine({"DATABASE_URL": database_url})
    yield engine
    engine.dispose()


@pytest.fixture
def client(engine: Engine) -> TestClient:
    app = create_app([], create_sessions(engine))
    app.state.quatorze_limits.calls.most = 100_000
    return TestClient(app)


class Phone:
    """Someone of the kitchen, with its secret link."""

    def __init__(self, client: TestClient, secret: str) -> None:
        self.client = client
        self.secret = secret
        self.whole: Answer = self.call("GET", "/kitchen")

    def call(
        self, method: str, path: str, body: object = None, status: int | None = None
    ) -> Any:
        response = self.client.request(
            method,
            f"/api/quatorze{path}",
            json=body,
            headers={"Authorization": f"Bearer {self.secret}"},
        )
        if status is None:
            assert response.is_success, response.text
            answer = response.json() if response.content else None
            if isinstance(answer, dict) and "kitchen" in answer:
                self.whole = answer
            return answer
        assert response.status_code == status, response.text
        return response.json()["detail"]

    def find(self, kind: str, name: str) -> Answer:
        found = [thing for thing in self.whole[kind] if thing["name"] == name]
        assert len(found) == 1, name
        thing: Answer = found[0]
        return thing

    @property
    def menu(self) -> Answer:
        menu: Answer = self.whole["menus"][0]
        return menu

    def body_of(self, name: str, **changes: object) -> Answer:
        ingredient = self.find("ingredients", name)
        kept = ("name", "supplier", "contains", "traces")
        return {**{k: ingredient[k] for k in kept}, "confirmed": True, **changes}

    def confirm(self, name: str, **changes: object) -> None:
        id = self.find("ingredients", name)["id"]
        self.call("PUT", f"/ingredients/{id}", self.body_of(name, **changes))

    def add(self, name: str, *parts: object, dish: bool = True, **more: object) -> None:
        body = {"name": name, "dish": dish, "parts": [self.part(p) for p in parts]}
        if dish:
            body["menu"] = self.menu["id"]
        self.call("POST", "/recipes", {**body, **more})

    def part(self, name: object) -> Answer:
        found = [r["id"] for r in self.whole["recipes"] if r["name"] == name]
        return {"recipe": found[0]} if found else {"name": name}

    def change(self, name: str, *parts: object, **more: object) -> Answer:
        recipe = self.find("recipes", name)
        body = {"name": name, "dish": recipe["dish"], "traces": recipe["own_traces"]}
        body["parts"] = [self.part(p) for p in parts]
        answer: Answer = self.call("PUT", f"/recipes/{recipe['id']}", {**body, **more})
        return answer

    def approve(self, name: str, status: int | None = None) -> Any:
        recipe = self.find("recipes", name)
        seen = {key: list(recipe[key]) for key in ("contains", "traces")}
        return self.call("POST", f"/recipes/{recipe['id']}/approve", seen, status)

    def publish(self, status: int | None = None) -> Any:
        body = {"digest": self.menu["digest"]}
        return self.call("POST", f"/menus/{self.menu['id']}/publish", body, status)

    def public(self) -> dict[str, Answer]:
        """What the clients see, by dish."""
        response = self.client.get(f"/api/quatorze/public/{self.menu['code']}")
        assert response.status_code == 200, response.text
        return {dish["name"]: dish for dish in response.json()["dishes"]}


Open = Callable[[], Phone]


@pytest.fixture
def open_kitchen(client: TestClient) -> Open:
    def create() -> Phone:
        response = client.post("/api/quatorze/kitchens", json={"name": "Léa's Kitchen"})
        assert response.status_code == 201, response.text
        return Phone(client, response.json()["secret"])

    return create


@pytest.fixture
def phone(open_kitchen: Open) -> Phone:
    """A published menu: two dishes share a sauce, a third one does not use it."""
    phone = open_kitchen()
    phone.add("Sauce", "Butter", "Egg yolk", dish=False)
    phone.add("Risotto", "Asparagus", "Sauce")
    phone.add("Salmon", "Fresh salmon", "Sauce")
    phone.add("Salad", "Green salad")
    for ingredient in list(phone.whole["ingredients"]):
        phone.confirm(ingredient["name"])
    phone.publish()
    return phone


def test_a_kitchen_starts_with_an_empty_menu(open_kitchen: Open) -> None:
    whole = open_kitchen().whole

    assert whole["kitchen"]["name"] == "Léa's Kitchen"
    assert not whole["kitchen"]["example"]
    assert whole["kitchen"]["expires_on"] == (date.today() + KEPT).isoformat()
    assert [menu["name"] for menu in whole["menus"]] == ["Menu"]
    assert whole["ingredients"] == whole["recipes"] == []


def test_the_allergens_reach_the_public_page(phone: Phone) -> None:
    shown = phone.public()

    assert shown["Salmon"]["contains"] == ["eggs", "fish", "milk"]
    assert shown["Risotto"]["contains"] == ["eggs", "milk"]
    assert shown["Salad"]["contains"] == []
    assert not any(dish["checking"] for dish in shown.values())
    # The recipes stay in the kitchen.
    assert "Butter" not in str(shown)


def test_an_ingredient_is_to_confirm_until_someone_does(open_kitchen: Open) -> None:
    phone = open_kitchen()
    phone.add("Toast", "Butter", "Zorglub")

    assert phone.find("ingredients", "Butter")["suggestion"]["contains"] == ["milk"]
    assert phone.find("recipes", "Toast")["state"] == "to_check"
    assert phone.publish(409) == {"code": "not_ready", "dishes": ["Toast"]}
    phone.confirm("Butter")
    assert phone.publish(409)["code"] == "not_ready"
    assert phone.client.get(
        f"/api/quatorze/public/{phone.menu['code']}"
    ).status_code == (404)
    phone.confirm("Zorglub")
    phone.publish()
    assert phone.public()["Toast"]["contains"] == ["milk"]


def test_leaving_out_a_suggestion_is_asked_twice(open_kitchen: Open) -> None:
    phone = open_kitchen()
    phone.call("POST", "/ingredients", {"name": "Butter"})
    path = f"/ingredients/{phone.whole['ingredients'][0]['id']}"
    body = phone.body_of("Butter", contains=[])

    refused = phone.call("PUT", path, body, 409)

    assert refused == {"code": "suggestion_dropped", "missing": ["milk"]}
    phone.call("PUT", path, {**body, "acknowledged": True})
    assert phone.find("ingredients", "Butter")["confirmed_at"]


def test_a_dish_without_ingredients_is_never_published(open_kitchen: Open) -> None:
    phone = open_kitchen()
    assert phone.publish(409)["code"] == "empty_menu"
    phone.add("Surprise")

    assert phone.find("recipes", "Surprise")["empty"] == ["Surprise"]
    assert phone.publish(409) == {"code": "not_ready", "dishes": ["Surprise"]}
    assert phone.approve("Surprise", 409)["code"] == "to_check"


def test_a_new_product_reaches_every_dish_at_once(phone: Phone) -> None:
    """The butter is out: the margarine that replaces it holds soy."""
    phone.confirm("Butter", supplier="Other", contains=["milk", "soybeans"])

    for name in ("Risotto", "Salmon"):
        assert phone.find("recipes", name)["state"] == "to_review"
        assert phone.find("recipes", name)["review_causes"] == ["Butter"]
        assert "soybeans" in phone.public()[name]["contains"]
        assert phone.public()[name]["checking"]
    assert phone.find("recipes", "Salad")["state"] == "ready"
    assert not phone.public()["Salad"]["checking"]
    assert phone.publish(409)["dishes"] == ["Risotto", "Salmon"]

    phone.approve("Risotto")
    phone.approve("Salmon")
    changes = phone.menu["changes"]
    assert [(c["name"], c["added"]) for c in changes] == [
        ("Risotto", ["soybeans"]),
        ("Salmon", ["soybeans"]),
    ]
    assert not phone.menu["current"]
    phone.publish()
    assert phone.menu["current"]
    assert not phone.public()["Salmon"]["checking"]


def test_a_new_supplier_is_enough_to_review_the_dishes(phone: Phone) -> None:
    phone.confirm("Butter", supplier="Other")

    assert phone.find("recipes", "Salmon")["state"] == "to_review"
    assert phone.public()["Salmon"]["checking"]


def test_a_product_that_changed_is_confirmed_again(phone: Phone) -> None:
    phone.confirm("Butter", confirmed=False)

    assert phone.find("recipes", "Salmon")["state"] == "to_check"
    assert phone.approve("Salmon", 409)["names"] == ["Butter"]
    phone.confirm("Butter")
    # The dish still waits for someone.
    assert phone.find("recipes", "Salmon")["state"] == "to_review"


def test_a_confirmation_without_change_disturbs_nobody(phone: Phone) -> None:
    phone.confirm("Butter")

    assert phone.find("recipes", "Salmon")["state"] == "ready"


def test_a_change_of_the_sauce_reaches_the_dishes(phone: Phone) -> None:
    phone.change("Sauce", "Butter", "Mustard")

    assert phone.find("recipes", "Salmon")["review_causes"] == ["Sauce"]
    # The egg is out of the recipe, and stays until the next sheet.
    shown = phone.public()["Salmon"]
    assert shown["contains"] == ["eggs", "fish", "milk", "mustard", "sulphites"]
    assert shown["checking"]


def test_a_dish_that_changes_after_its_sheet_is_checked(phone: Phone) -> None:
    phone.change("Salad", "Green salad", "Walnut")

    assert phone.public()["Salad"] == {
        "name": "Salad",
        "section": "",
        "contains": ["nuts:walnut"],
        "traces": [],
        "checking": True,
    }


def test_the_traces_of_a_base_reach_the_dishes_apart(phone: Phone) -> None:
    phone.change("Sauce", "Butter", "Egg yolk", traces=["fish", "peanuts"])

    shown = phone.public()

    assert shown["Risotto"]["traces"] == ["fish", "peanuts"]
    # The fish of the salmon is no trace.
    assert shown["Salmon"]["traces"] == ["peanuts"]


def test_a_dish_that_was_deleted_stays_on_the_sheet_to_check(phone: Phone) -> None:
    id = phone.find("recipes", "Salad")["id"]
    phone.call("DELETE", f"/recipes/{id}")

    assert id not in str(phone.menu["dishes"])
    assert phone.public()["Salad"]["checking"]
    phone.publish()
    assert "Salad" not in phone.public()


def test_a_loop_of_recipes_is_refused_and_changes_nothing(phone: Phone) -> None:
    phone.add("Stock", "Sauce", dish=False)
    before = phone.call("GET", "/kitchen")
    sauce = phone.find("recipes", "Sauce")["id"]
    body: Answer = {"name": "Sauce", "dish": False}

    for part, names in (
        ("Stock", ["Sauce", "Stock", "Sauce"]),
        ("Sauce", ["Sauce", "Sauce"]),
    ):
        body["parts"] = [phone.part(part), {"name": "Intruder"}]
        refused = phone.call("PUT", f"/recipes/{sauce}", body, 409)
        assert refused == {"code": "cycle", "recipes": names}

    assert phone.call("GET", "/kitchen") == before


def test_a_loop_is_told_from_the_recipe_that_closes_it(open_kitchen: Open) -> None:
    phone = open_kitchen()
    phone.add("A", "Salt", dish=False)
    phone.add("B", "Salt", dish=False)

    for closing, other in (("A", "B"), ("B", "A")):
        phone.change(closing, "Salt")
        phone.change(other, closing)
        id = phone.find("recipes", closing)["id"]
        body = {"name": closing, "dish": False, "parts": [phone.part(other)]}
        refused = phone.call("PUT", f"/recipes/{id}", body, 409)
        assert refused["recipes"] == [closing, other, closing]


def test_two_phones_cannot_close_a_loop_together(open_kitchen: Open) -> None:
    phone = open_kitchen()
    phone.add("A", "Salt", dish=False)
    phone.add("B", "Salt", dish=False)
    other = Phone(phone.client, phone.secret)

    def use(phone: Phone, name: str, part: str) -> int:
        body = {"name": name, "dish": False, "parts": [phone.part(part)]}
        response = phone.client.put(
            f"/api/quatorze/recipes/{phone.find('recipes', name)['id']}",
            json=body,
            headers={"Authorization": f"Bearer {phone.secret}"},
        )
        return int(response.status_code)

    with ThreadPoolExecutor(2) as pool:
        for _ in range(10):
            phone.change("A", "Salt")
            phone.change("B", "Salt")
            first = pool.submit(use, phone, "A", "B")
            second = pool.submit(use, other, "B", "A")
            assert sorted([first.result(), second.result()]) == [200, 409]


def test_nobody_approves_what_they_did_not_see(phone: Phone) -> None:
    other = Phone(phone.client, phone.secret)
    phone.confirm("Butter", supplier="Other")
    other.call("GET", "/kitchen")
    phone.confirm("Butter", contains=["milk", "soybeans"])

    assert other.approve("Salmon", 409) == {"code": "changed"}


def test_nobody_publishes_what_they_did_not_see(phone: Phone) -> None:
    other = Phone(phone.client, phone.secret)
    phone.change("Salad", "Green salad", "Walnut")
    phone.confirm("Walnut")

    assert other.publish(409) == {"code": "changed"}
    phone.publish()


def test_the_past_sheets_stay_as_they_were(phone: Phone) -> None:
    phone.publish()
    assert [sheet["number"] for sheet in phone.menu["sheets"]] == [1]
    phone.change("Salad", "Green salad", "Walnut")
    phone.confirm("Walnut")
    phone.publish()
    assert [sheet["number"] for sheet in phone.menu["sheets"]] == [2, 1]

    path = f"/menus/{phone.menu['id']}/sheets"
    first, second = (phone.call("GET", f"{path}/{n}") for n in (1, 2))

    assert first["content"]["dishes"][2]["contains"] == {}
    assert first["replaced_at"] == second["published_at"]
    # Where it came from is kept, for whoever asks later.
    assert second["content"]["dishes"][2]["contains"] == {"nuts:walnut": ["Walnut"]}
    assert second["replaced_at"] is None
    assert phone.call("GET", f"{path}/3", status=404)["code"] == "unknown_sheet"


def test_the_oldest_sheets_go_first(
    phone: Phone, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("vps_api.quatorze.store.MAX_SHEETS", 2)
    for name in ("Bistro", "Inn"):
        phone.call("PUT", "/kitchen", {"name": name})
        phone.publish()

    assert [sheet["number"] for sheet in phone.menu["sheets"]] == [3, 2]


def test_the_menu_of_an_event_lives_apart(phone: Phone) -> None:
    body = {"name": "Wedding", "event_date": "2027-05-15"}
    phone.call("POST", f"/menus/{phone.menu['id']}/copy", body)

    usual, event = phone.whole["menus"]
    assert event["dishes"] == usual["dishes"]
    assert event["code"] != usual["code"]
    assert (event["sheets"], event["current"]) == ([], False)
    dishes = event["dishes"][:1]
    phone.call("PUT", f"/menus/{event['id']}", {**body, "dishes": dishes})
    assert len(phone.menu["dishes"]) == 3
    # Without its menu, the page of an event is gone.
    phone.call("DELETE", f"/menus/{event['id']}")
    assert len(phone.whole["menus"]) == 1


def test_what_is_used_is_not_deleted(phone: Phone) -> None:
    butter = phone.find("ingredients", "Butter")["id"]
    sauce = phone.find("recipes", "Sauce")["id"]

    refused = phone.call("DELETE", f"/ingredients/{butter}", status=409)
    assert refused == {"code": "used", "recipes": ["Sauce"]}
    refused = phone.call("DELETE", f"/recipes/{sauce}", status=409)
    assert refused == {"code": "used", "recipes": ["Risotto", "Salmon"]}


def test_a_dish_of_a_menu_stays_a_dish(phone: Phone) -> None:
    path = f"/recipes/{phone.find('recipes', 'Salad')['id']}"
    body = {"name": "Salad", "dish": False, "parts": [phone.part("Sauce")]}

    assert phone.call("PUT", path, body, 409)["code"] == "on_menu"
    menu = {"name": "Menu", "dishes": [{"recipe": phone.part("Sauce")["recipe"]}]}
    refused = phone.call("PUT", f"/menus/{phone.menu['id']}", menu, 409)
    assert refused["code"] == "not_a_dish"


def test_an_ingredient_has_one_name(phone: Phone) -> None:
    refused = phone.call("POST", "/ingredients", {"name": "BUTTERS"}, 409)
    assert refused == {"code": "name_taken", "name": "Butter"}

    phone.add("Toast", "butter")
    assert "Butter" in phone.find("recipes", "Toast")["contains"]["milk"]


def test_a_kitchen_cannot_use_what_belongs_to_another(
    phone: Phone, open_kitchen: Open
) -> None:
    other = open_kitchen()
    butter = phone.find("ingredients", "Butter")["id"]
    sauce = phone.find("recipes", "Sauce")["id"]
    menu = phone.menu["id"]
    dish = {"name": "Theft", "dish": True}

    for part in ({"ingredient": butter}, {"recipe": sauce}):
        other.call("POST", "/recipes", {**dish, "parts": [part]}, 404)
    body = phone.body_of("Butter", contains=[], acknowledged=True)
    other.call("PUT", f"/ingredients/{butter}", body, 404)
    other.call("DELETE", f"/recipes/{sauce}", status=404)
    other.call("POST", f"/menus/{menu}/publish", {"digest": ""}, 404)
    other.call("GET", f"/menus/{menu}/sheets/1", status=404)


def test_the_secret_opens_the_kitchen_and_nothing_else_does(
    phone: Phone, engine: Engine
) -> None:
    for authorization, status in (
        ("", 401),
        ("Basic abc", 401),
        ("Bearer nothing", 404),
        (f"Bearer {phone.menu['code']}", 404),
    ):
        response = phone.client.get(
            "/api/quatorze/kitchen", headers={"Authorization": authorization}
        )
        assert response.status_code == status
    with engine.connect() as connection:
        stored = connection.execute(text("SELECT * FROM quatorze_kitchen")).all()
    assert phone.secret not in str(stored)

    old = phone.secret
    phone.secret = phone.call("POST", "/kitchen/secret")["secret"]
    phone.call("GET", "/kitchen")
    phone.secret = old
    assert phone.call("GET", "/kitchen", status=404)["code"] == "unknown_kitchen"


def test_everything_goes_with_the_kitchen(phone: Phone, engine: Engine) -> None:
    code = phone.menu["code"]
    phone.call("DELETE", "/kitchen")

    assert phone.client.get(f"/api/quatorze/public/{code}").status_code == 404
    with engine.connect() as connection:
        for table in Base.metadata.sorted_tables:
            if table.name.startswith("quatorze_"):
                rows = connection.scalar(select(func.count()).select_from(table))
                assert rows == 0, table.name


def test_a_kitchen_that_is_opened_is_kept(phone: Phone, engine: Engine) -> None:
    with engine.begin() as connection:
        old = date.today() - timedelta(days=300)
        connection.execute(update(Kitchen).values(opened_on=old))
    phone.public()
    with engine.connect() as connection:
        assert connection.scalar(select(Kitchen.opened_on)) == old

    phone.call("GET", "/kitchen")
    with engine.connect() as connection:
        assert connection.scalar(select(Kitchen.opened_on)) == date.today()


def test_the_example_says_that_it_is_one(client: TestClient) -> None:
    secret = client.post("/api/quatorze/examples").json()["secret"]
    phone = Phone(client, secret)

    kitchen = phone.whole["kitchen"]
    assert kitchen["example"]
    assert kitchen["expires_on"] == (date.today() + EXAMPLE_KEPT).isoformat()
    public = client.get(f"/api/quatorze/public/{phone.menu['code']}").json()
    assert public["example"]
    # A product changed: the one dish that uses it is being checked.
    checking = [dish["name"] for dish in public["dishes"] if dish["checking"]]
    assert checking == ["Squash soup"]
    states = {recipe["state"] for recipe in phone.whole["recipes"]}
    assert states == {"ready", "to_check"}


def test_a_trace_stays_a_trace_from_one_sheet_to_the_next(client: TestClient) -> None:
    """All the way of the example: a product is confirmed, a dish approved, a sheet drawn."""
    phone = Phone(client, client.post("/api/quatorze/examples").json()["secret"])
    expected = {
        "Leeks in vinaigrette": (["eggs", "mustard", "sulphites"], []),
        "Squash soup": (["milk", "celery"], []),
        "Leek quiche": (["gluten:wheat", "eggs", "milk"], ["soybeans"]),
        "Cod gratin": (["gluten:wheat", "fish", "milk"], ["soybeans"]),
        "Fruit salad": ([], []),
        # Its milk is also a trace of the chocolate: the butter makes it an ingredient.
        "Chocolate fondant": (["eggs", "soybeans", "milk", "nuts:almond"], ["nuts"]),
    }

    def read(dishes: Any) -> dict[str, tuple[list[str], list[str]]]:
        return {
            d["name"]: (ordered(d["contains"]), ordered(d["traces"])) for d in dishes
        }

    def printed(number: int) -> dict[str, tuple[list[str], list[str]]]:
        path = f"/menus/{phone.menu['id']}/sheets/{number}"
        return read(phone.call("GET", path)["content"]["dishes"])

    def approve_and_publish() -> list[int]:
        for recipe in list(phone.whole["recipes"]):
            if recipe["state"] == "to_review":
                phone.approve(recipe["name"])
        phone.publish()
        return sorted(sheet["number"] for sheet in phone.menu["sheets"])

    assert printed(1) == read(phone.public().values()) == expected
    # The stock, and a new flour whose label still speaks of soy: the sheet says the same.
    phone.confirm("Vegetable stock")
    phone.confirm("Wheat flour", supplier="Other mill", confirmed=False)
    assert read(phone.public().values()) == expected
    phone.confirm("Wheat flour")
    assert approve_and_publish() == [1]
    assert read(phone.public().values()) == expected

    # A stock with wheat: a new sheet, where only its dish is not the same.
    phone.confirm("Vegetable stock", contains=["gluten:wheat", "celery"])
    assert approve_and_publish() == [1, 2]
    expected["Squash soup"] = (["gluten:wheat", "milk", "celery"], [])
    assert printed(2) == read(phone.public().values()) == expected

    # Soy in the butter is an ingredient of what holds butter, and of nothing else.
    phone.confirm("Butter", contains=["soybeans", "milk"])
    changed = read(phone.public().values())
    for name in ("Leek quiche", "Cod gratin"):
        contains, _ = expected.pop(name)
        assert changed.pop(name) == (ordered([*contains, "soybeans"]), [])
    assert changed == expected
    assert printed(2)["Leek quiche"][1] == ["soybeans"]


def test_a_visitor_does_not_create_kitchens_without_end(client: TestClient) -> None:
    def create() -> Any:
        return client.post("/api/quatorze/kitchens", json={"name": "x"})

    assert [create().status_code for _ in range(10)] == [201] * 10
    refused = create()
    assert refused.status_code == 429
    assert refused.json()["detail"]["code"] == "too_many"


def test_a_kitchen_has_a_size(phone: Phone, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("vps_api.quatorze.store.MAX_INGREDIENTS", 5)
    monkeypatch.setattr("vps_api.quatorze.store.MAX_RECIPES", 4)
    monkeypatch.setattr("vps_api.quatorze.store.MAX_MENUS", 1)
    dish = {"name": "x", "dish": True, "parts": []}

    phone.call("POST", "/ingredients", {"name": "Milk"}, 409)
    phone.call("POST", "/recipes", dish, 409)
    phone.call("POST", "/menus", {"name": "x"}, 409)


def test_what_is_wrong_is_refused(phone: Phone) -> None:
    def status(path: str, body: object) -> int:
        headers = {"Authorization": f"Bearer {phone.secret}"}
        url = f"/api/quatorze{path}"
        return int(phone.client.post(url, json=body, headers=headers).status_code)

    assert status("/ingredients", {"name": "\u0000"}) == 422
    dish = {"name": "x", "dish": True, "parts": []}
    assert status("/recipes", {**dish, "traces": ["egg"]}) == 422
    assert status("/recipes", {**dish, "contains": ["milk"]}) == 422
    assert status("/recipes", {**dish, "parts": [{}]}) == 422
    assert status("/recipes", {**dish, "parts": [{"name": "a"}] * 61}) == 422


def test_without_its_database_it_says_so() -> None:
    engine = create_engine({"DATABASE_URL": "postgresql://vps@127.0.0.1:1/vps"})
    client = TestClient(create_app([], create_sessions(engine)))

    response = client.get("/api/quatorze/public/x")

    assert response.status_code == 503
    assert response.json() == {"detail": {"code": "unavailable"}}


@pytest.mark.parametrize("seed", range(6))
def test_no_change_ever_hides_an_allergen(
    open_kitchen: Open, engine: Engine, seed: int
) -> None:
    """Random changes, and after each one the public page is compared with the kitchen.

    The test follows the recipes by itself: it does not use the code that it checks.
    """
    chance = random.Random(seed)  # noqa: S311 (the same changes at each run)
    phone = open_kitchen()
    codes = ["gluten:wheat", "eggs", "fish", "milk", "nuts:almond", "nuts", "celery"]
    names = [f"i{n}" for n in range(6)]
    for name in names:
        phone.call("POST", "/ingredients", {"name": name})
        phone.confirm(name, contains=chance.sample(codes, chance.randint(0, 2)))
    for n in range(3):
        phone.add(f"b{n}", *chance.sample(names, 2), dish=False)
    for n in range(4):
        phone.add(f"d{n}", *chance.sample([*names, "b0", "b1", "b2"], 3))
    phone.publish()

    def now(name: str) -> tuple[set[str], set[str]]:
        """What a recipe holds, and its traces, from what the api was told."""
        recipe = phone.find("recipes", name)
        contains, traces = set[str](), set(recipe["own_traces"])
        for part in recipe["parts"]:
            if part["ingredient"]:
                used = next(
                    i
                    for i in phone.whole["ingredients"]
                    if i["id"] == part["ingredient"]
                )
                more = set(used["contains"]), set(used["traces"])
            else:
                used = next(
                    r for r in phone.whole["recipes"] if r["id"] == part["recipe"]
                )
                more = now(used["name"])
            contains |= more[0]
            traces |= more[1]
        return contains, traces

    def published() -> dict[str, tuple[set[str], set[str]]]:
        with create_sessions(engine)() as session:
            last = session.scalars(select(Sheet).order_by(Sheet.number.desc())).first()
        assert last
        return {
            dish["name"]: (set(dish["contains"]), set(dish["traces"]))
            for dish in last.content["dishes"]
        }

    seen = {"checking": 0, "published": 0}
    for _ in range(60):
        action = chance.choice(["ingredient"] * 3 + ["recipe", "approve", "publish"])
        if action == "ingredient":
            phone.confirm(
                chance.choice(names),
                contains=chance.sample(codes, chance.randint(0, 2)),
                traces=chance.sample(codes, chance.randint(0, 1)),
                confirmed=chance.random() < 0.7,
            )
        elif action == "recipe":
            name = chance.choice(["b0", "b1", "b2", "d0", "d1", "d2", "d3"])
            # A base only uses the ones before it: no loop.
            bases = [b for b in ("b0", "b1", "b2") if name[0] == "d" or b < name]
            phone.change(name, *chance.sample([*names, *bases], 3))
        else:
            for ingredient in list(phone.whole["ingredients"]):
                if not ingredient["confirmed_at"]:
                    phone.confirm(ingredient["name"])
            for n in range(4):
                if phone.find("recipes", f"d{n}")["state"] == "to_review":
                    phone.approve(f"d{n}")
            if action == "publish":
                phone.publish()
                seen["published"] += 1

        sheet = published()
        for name, dish in phone.public().items():
            contains, traces = now(name)
            shown = set(dish["contains"])
            assert shown >= contains | sheet[name][0]
            assert shown | set(dish["traces"]) >= traces | sheet[name][1]
            if dish["checking"]:
                seen["checking"] += 1
            else:
                # Said without any warning: it must be exactly the dish of today.
                assert (shown, set(dish["traces"])) == (contains, traces - contains)
    assert seen["checking"] and seen["published"]
