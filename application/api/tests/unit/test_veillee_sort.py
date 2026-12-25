# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the sorting: each rule alone."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from vps_api.veillee.places import spots
from vps_api.veillee.profile import Profile
from vps_api.veillee.sort import Open, Sorted, sort_all, sort_one
from vps_bdd.models.veillee import Content, Lot

NOW = datetime(2027, 1, 4, 9, tzinfo=UTC)
PROFILE = Profile(trades=["plumbing"], postcode="35000", radius=40, turnover=400_000)
RENNES = {"text": "35000 Rennes", "postcode": "35000"}


def lot(title: str, number: str = "1", **values: Any) -> Lot:
    made: Any = {
        "number": number,
        "title": title,
        "text": "",
        "cpv": [],
        "place": {"text": "", "postcode": None},
        "amount": None,
        "months": None,
        **values,
    }
    return made  # type: ignore[no-any-return]


def notice(*lots: Lot, title: str = "Rénovation de l'école", **values: Any) -> Open:
    content: Any = {
        "text": "",
        "cpv": [],
        "place": RENNES,
        "buyer": RENNES,
        "amount": None,
        "months": None,
        "split": bool(lots),
        "lots": list(lots),
        "restricted": False,
        "reserved": False,
        "framework": False,
        "capacity": [],
        "criteria": "",
        "visit": "",
        "documents": "",
        **values,
    }
    typed: Content = content
    return Open(
        id="27-1",
        title=title,
        buyer="Commune",
        published=NOW.date(),
        deadline=NOW + timedelta(days=20, hours=1),
        departments=["35"],
        content=typed,
        corrections=[],
    )


def judge(item: Open, profile: Profile = PROFILE) -> Sorted:
    return sort_one(item, profile, spots()[profile.postcode], NOW)


def levels(item: Sorted) -> dict[str, str]:
    return {finding.code: finding.level for finding in item.findings}


def test_a_lot_of_the_trade_is_worth_an_evening() -> None:
    """Though the title of the notice says nothing of it."""
    found = judge(notice(lot("Peinture"), lot("Plomberie", "2")))

    assert found.group == "evening"
    assert [shown.mine for shown in found.lots] == [False, True]
    assert found.days == 20
    assert levels(found) == {
        "trade-named": "ok",
        "place-site": "ok",
        "deadline": "ok",
        "size-unknown": "note",
    }


def test_a_notice_without_a_lot_of_the_trade_is_left_out() -> None:
    found = judge(notice(lot("Peinture"), lot("Voirie", "2")))

    assert (found.group, found.reason, found.near) == ("out", "trade-none", False)
    assert found.tasks == []


@pytest.mark.parametrize(
    ("item", "code", "group"),
    [
        (notice(lot("Lot 7", cpv=["45330000"])), "trade-unsure", "ask"),
        (notice(lot("Plomberie - Électricité")), "trade-shared", "ask"),
        (notice(text="gros œuvre, plomberie, peinture"), "trade-whole", "out"),
        (notice(title="Remplacement de la chaufferie"), "trade-named", "evening"),
        (notice(lot("Plomberie (marché réservé)")), "reserved", "out"),
        (notice(lot("Plomberie"), reserved=True), "reserved", "out"),
        (notice(lot("Plomberie"), restricted=True), "restricted", "ask"),
        (notice(lot("Plomberie"), framework=True), "framework", "evening"),
        (notice(lot("Plomberie", amount=150_000)), "size", "evening"),
        (notice(lot("Plomberie", amount=250_000)), "size-heavy", "ask"),
        (notice(lot("Plomberie", amount=450_000)), "size-out", "out"),
        # 100,000 a year.
        (notice(lot("Plomberie", amount=400_000, months=48)), "size", "evening"),
        (notice(lot("Plomberie"), text="Relance du lot 1."), "again", "evening"),
    ],
)
def test_each_rule_decides(item: Open, code: str, group: str) -> None:
    found = judge(item)

    assert code in levels(found)
    assert found.group == group


def test_a_lot_of_the_trade_alone_hides_the_shared_one() -> None:
    found = judge(notice(lot("Plomberie - Peinture"), lot("Chauffage", "2")))

    assert levels(found)["trade-named"] == "ok"
    assert found.group == "evening"


def test_the_place_is_the_one_of_the_work_and_else_of_the_buyer() -> None:
    far = {"text": "44000 Nantes", "postcode": "44000"}
    nowhere = {"text": "", "postcode": None}
    near = {"text": "35500 Vitré", "postcode": "35500"}
    plumbing = lot("Plomberie")

    assert judge(notice(plumbing, place=far)).reason == "place-site"
    # The buyer is far: the work may not be.
    unsure = judge(
        notice(plumbing, place=nowhere, buyer=near),
        PROFILE.model_copy(update={"radius": 30}),
    )
    assert levels(unsure)["place-buyer"] == "ask"
    assert judge(notice(plumbing, place=nowhere, buyer=far)).reason == "place-buyer"
    lost = judge(notice(plumbing, place=nowhere, buyer=nowhere))
    assert levels(lost)["place-unknown"] == "ask"
    assert lost.kilometres is None


@pytest.mark.parametrize(
    ("hours", "group"),
    [(24 * 8 + 1, "evening"), (24 * 5, "ask"), (24 * 2, "out"), (-1, "out")],
)
def test_the_deadline_leaves_time_or_not(hours: int, group: str) -> None:
    item = replace(notice(lot("Plomberie")), deadline=NOW + timedelta(hours=hours))

    assert judge(item).group == group


def test_a_correction_may_move_a_deadline_that_is_over() -> None:
    correction = {"notice": "27-2", "text": "lire 30/01/2027", "latest": "2027-01-30"}
    late = replace(
        notice(lot("Plomberie")),
        deadline=NOW + timedelta(hours=3),
        corrections=[correction],
    )

    found = judge(late)
    assert levels(found)["deadline-moved"] == levels(found)["corrected"] == "ask"
    assert found.group == "ask"
    # With time left, more time is not a problem.
    assert judge(replace(late, deadline=NOW + timedelta(days=20))).group == "evening"


def test_what_is_refused_counts_in_a_title_and_is_a_question_in_the_text() -> None:
    profile = PROFILE.model_copy(update={"refused": ["piscines", "neuf"]})

    out = judge(notice(lot("Plomberie"), title="Travaux de la piscine"), profile)
    assert (out.reason, out.near) == ("refused", True)
    ask = judge(notice(lot("Plomberie"), text="Près d'une école neuve."), profile)
    assert levels(ask)["refused-maybe"] == "ask"
    # Not in the lot of another trade.
    others = notice(lot("Plomberie"), lot("Traitement de la piscine", "2"))
    assert judge(others, profile).group == "evening"


@pytest.mark.parametrize(
    ("word", "title"),
    [
        ("asbestos", "Travaux de désamiantage et plomberie"),
        ("swimming pools", "Plomberie de la piscine"),
        ("churches", "Plomberie de l'église"),
        ("New build", "Plomberie des logements neufs"),
        # Not known in English: the word is looked for as it is.
        ("collège", "Plomberie du collège"),
    ],
)
def test_a_refusal_in_english_is_looked_for_in_french(word: str, title: str) -> None:
    profile = PROFILE.model_copy(update={"refused": [word]})

    (refused,) = [
        finding
        for finding in judge(notice(title=title), profile).findings
        if finding.code == "refused"
    ]
    # The words of the notice stay as they are.
    assert (refused.values["word"], refused.quote) == (word, title)


def test_a_qualification_is_only_asked_for_the_trade() -> None:
    asked = notice(lot("Plomberie"), capacity=["Lot 1 : Qualibat 5112"])
    assert levels(judge(asked))["qualification"] == "ask"

    owned = PROFILE.model_copy(update={"qualifications": ["Qualibat 5112"]})
    assert levels(judge(asked, owned))["qualification-owned"] == "ok"

    for text in ("Qualibat 2111 - Maçonnerie", "Uniquement lot 3 : Qualibat"):
        assert judge(notice(lot("Plomberie"), capacity=[text])).group == "evening"


@pytest.mark.parametrize(
    ("visit", "code"),
    [
        ("Visite obligatoire le 12/01/2027", "visit"),
        ("Visite obligatoire le 18 décembre 2026", "visit-gone"),
        ("Visite obligatoire : 18/12/2026 ou 6 janvier 2027", "visit"),
        ("La visite n'est pas obligatoire", None),
        ("Visite facultative", None),
    ],
)
def test_the_visit_is_an_obligation_or_not(visit: str, code: str | None) -> None:
    found = judge(notice(lot("Plomberie"), visit=visit))

    assert {c for c in levels(found) if c.startswith("visit")} == ({code} - {None})
    assert any(task.code.startswith("visit") for task in found.tasks)


def test_the_same_notice_sent_twice_is_shown_once() -> None:
    first = notice(lot("Plomberie"))
    second = replace(first, id="27-9", published=NOW.date() + timedelta(days=1))

    found = sort_all([second, first], PROFILE, 2, NOW)

    assert [item.id for item in found.evening] == ["27-9"]


def test_without_a_turnover_the_size_is_not_judged() -> None:
    profile = PROFILE.model_copy(update={"turnover": None})

    found = judge(notice(lot("Plomberie", amount=9_000_000)), profile)

    assert levels(found)["size-alone"] == "note"
    assert found.group == "evening"
