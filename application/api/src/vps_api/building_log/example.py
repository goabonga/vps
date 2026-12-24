# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""An example to look around, with dates around today. The building, the people and the
companies are invented."""

from datetime import date

from fastapi import APIRouter, Request

from vps_api.building_log import access
from vps_api.building_log.buildings import create
from vps_api.building_log.entries import (
    Check,
    Contract,
    Event,
    Guarantee,
    Line,
    Part,
    Work,
    new_entry,
)
from vps_api.building_log.expenses import ExpenseBody, new_expense
from vps_api.building_log.rules import add_months
from vps_api.database import DatabaseSession

router = APIRouter()

NAME = "14 rue des Tilleuls (example)"
LOTS = [
    ("Shop on the ground floor", 187, 0),
    ("1st floor left", 142, 105),
    ("1st floor right", 158, 117),
    ("2nd floor left", 146, 186),
    ("2nd floor right", 162, 206),
    ("Attic", 205, 386),
]
GENERAL, LIFT = 7, 8


def lines(on: date) -> list[Line]:
    """The papers of the box, some of them about to matter."""

    def ago(months: int, days: int = 0) -> date:
        moved = add_months(on, -months)
        return date.fromordinal(moved.toordinal() + days)

    every: list[Guarantee] = ["completion", "equipment", "ten_year"]

    def work(part: Part, title: str, company: str, day: date, paper: str) -> Work:
        return Work(
            kind="work",
            part=part,
            title=title,
            company=company,
            received_on=day,
            guarantees=every,
            paper=paper,
        )

    roof = work(
        "roof",
        "New roof on the courtyard side",
        "Toitures Marchandeau",
        ago(116),
        "Box 1, red folder",
    )
    roof.damage_insurance = "Damage insurance no. DO-4471"
    return [
        roof,
        work(
            "facade",
            "New render on the street side",
            "Atelier Brisquet",
            ago(150),
            "Box 1, blue folder",
        ),
        work(
            "pipes",
            "New main pipe for the cold water",
            "Plomberie Vasseur-Lamy",
            ago(22, 20),
            "Box 2, in a plastic sleeve",
        ),
        work(
            "doors",
            "Motorised garage door",
            "Fermetures Oriel",
            ago(10),
            "Email of the works, printed",
        ),
        Contract(
            kind="contract",
            part="building",
            title="Insurance of the building",
            company="Mutuelle des Quatre Murs",
            reference="Policy 88 213",
            starts_on=ago(70, 45),
            ends_on=ago(58, 45),
            renewal=12,
            notice=1,
            paper="Box 2, green folder",
        ),
        Contract(
            kind="contract",
            part="lift",
            title="Maintenance of the lift",
            company="Ascenseurs Montelin",
            reference="Contract A-207",
            starts_on=ago(40),
            ends_on=ago(4, 10),
            renewal=12,
            notice=3,
            paper="Box 2, yellow folder",
        ),
        Contract(
            kind="contract",
            part="stairs",
            title="Cleaning of the stairs",
            company="Net et Clair",
            starts_on=ago(8),
            ends_on=ago(-4),
            paper="Box 3",
        ),
        Check(
            kind="check",
            part="lift",
            title="Technical inspection of the lift",
            company="Bureau Verdelin",
            every=60,
            done_on=[ago(117), ago(58, 12)],
            paper="Box 2, yellow folder",
        ),
        Check(
            kind="check",
            part="doors",
            title="Visit of the garage door",
            company="Fermetures Oriel",
            every=6,
            done_on=[ago(7)],
        ),
        Check(
            kind="check",
            part="roof",
            title="Cleaning of the gutters",
            every=12,
            note="No trace in the papers received.",
        ),
        Event(
            kind="event",
            part="roof",
            title="Damp patch on the ceiling of the attic",
            happened_on=ago(0, -9),
            note="Reported by the lot of the attic, photos sent by email.",
        ),
        Event(
            kind="event",
            part="building",
            title="Another volunteer manages the building",
            happened_on=ago(3),
            note="Three boxes of papers received.",
        ),
    ]


def expenses(on: date) -> list[ExpenseBody]:
    # (months ago, label, company, part, cents, key)
    rows: list[tuple[int, str, str, Part, int, int]] = [
        (0, "Search for a leak in the roof", "Vasseur-Lamy", "roof", 28_450, GENERAL),
        (1, "Maintenance of the lift", "Montelin", "lift", 41_237, LIFT),
        (2, "Cleaning of the stairs", "Net et Clair", "stairs", 19_800, GENERAL),
        (3, "Insurance of the building", "Quatre Murs", "building", 184_319, GENERAL),
        (4, "Maintenance of the lift", "Montelin", "lift", 41_237, LIFT),
        (6, "Refund for a water damage", "", "pipes", -63_075, GENERAL),
        (7, "Lock of the front door", "Oriel", "doors", 23_100, GENERAL),
        (10, "Motorised garage door", "Oriel", "doors", 412_600, GENERAL),
        (13, "Maintenance of the lift", "Montelin", "lift", 40_511, LIFT),
        (15, "Insurance of the building", "Quatre Murs", "building", 176_902, GENERAL),
        (22, "Main pipe for the cold water", "Vasseur-Lamy", "pipes", 387_460, GENERAL),
    ]
    return [
        ExpenseBody(
            spent_on=add_months(on, -months),
            label=label,
            company=company,
            part=part,
            cents=cents,
            key=key,
        )
        for months, label, company, part, cents, key in rows
    ]


@router.post("/example", status_code=201)
def open_example(request: Request, session: DatabaseSession) -> dict[str, str]:
    """A copy for who asks, deleted a week later."""
    building, answer = create(request, session, NAME, example=True)
    building.lots = [
        {"id": number, "name": name} for number, (name, _, _) in enumerate(LOTS, 1)
    ]
    building.keys = [
        {
            "id": number,
            "name": name,
            "total": 1000,
            "shares": [lot[column] for lot in LOTS],
        }
        for number, name, column in (
            (GENERAL, "General expenses", 1),
            (LIFT, "Lift", 2),
        )
    ]
    building.next_id = LIFT + 1
    on = access.today()
    session.add_all(new_entry(building, line) for line in lines(on))
    session.add_all(new_expense(building, body) for body in expenses(on))
    session.commit()
    return answer
