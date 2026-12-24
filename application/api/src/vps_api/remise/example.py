# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""A shed that opens in one click. The town, the associations and the people are invented, and
the phone numbers are the ones that Arcep, the French telecom regulator, keeps for fiction."""

from datetime import date, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vps_api.remise import access, store
from vps_bdd.models.remise import Handover, Hold, Item, Line, Loan, Shed

NAME = "Shed of Saint-Aubin-les-Tilleuls"

CHAIRS, TABLES, TENTS, SOUND, BARRIERS, COFFEE = (
    "Folding chairs",
    "Tables 2 m",
    "Tents 3 × 3 m",
    "Portable speakers",
    "Barriers",
    "Coffee urns",
)
STOCK = {CHAIRS: 200, TABLES: 40, TENTS: 6, SOUND: 2, BARRIERS: 50, COFFEE: 2}
CRATES = {
    CHAIRS: ("Trolley A · 50 chairs", "Trolley B · 50 chairs"),
    TABLES: ("Rack 1 · 20 tables",),
    TENTS: ("Bag 1", "Bag 2", "Bag 3"),
    SOUND: ("Red trunk", "Blue trunk"),
}


class Filler:
    def __init__(self, session: Session, shed: UUID, today: date) -> None:
        self.session = session
        self.shed = shed
        self.today = today
        self.items: dict[str, UUID] = {}

    def day(self, number: int) -> date:
        return self.today + timedelta(days=number)

    def loan(
        self,
        borrower: str,
        contact: str,
        phone: str,
        days: tuple[int, int],
        lines: dict[str, int],
        gone: bool = False,
        signed: bool = True,
    ) -> UUID:
        first, last = map(self.day, days)
        loan = Loan(
            id=uuid4(),
            shed_id=self.shed,
            borrower=borrower,
            contact=contact,
            phone=phone,
            first_day=first,
            last_day=last,
            went_at=func.now() + timedelta(days=days[0]) if gone else None,
        )
        self.session.add(loan)
        self.session.flush()
        for name, count in lines.items():
            self.session.add(
                Line(
                    loan_id=loan.id,
                    item_id=self.items[name],
                    first_day=first,
                    last_day=last,
                    asked=count,
                    held=count,
                    went=count if gone else None,
                )
            )
        if gone:
            done = func.now() + timedelta(days=days[0])
            self.session.add(
                Handover(
                    id=uuid4(),
                    loan_id=loan.id,
                    kind="departure",
                    lines=[
                        {"item": name, "asked": count, "went": count}
                        for name, count in lines.items()
                    ],
                    done_at=done,
                    open_until=done if signed else func.now() + store.SIGNING,
                    signed_at=done if signed else None,
                    signer=contact if signed else "",
                    signed_on="crate" if signed else "",
                )
            )
        self.session.flush()
        return loan.id

    def hold(
        self, name: str, count: int, reason: str, until: int | None, note: str
    ) -> None:
        self.session.add(
            Hold(
                id=uuid4(),
                item_id=self.items[name],
                quantity=count,
                reason=reason,
                since=self.day(-1),
                until=None if until is None else self.day(until),
                note=note,
            )
        )


def fill(session: Session, key: str) -> None:
    shed = session.scalars(
        select(Shed.id).where(Shed.key_hash == access.hash_of(key))
    ).one()
    filler = Filler(session, shed, store.today_of(session))
    for name, stock in STOCK.items():
        item = Item(shed_id=shed, name=name, stock=stock)
        session.add(item)
        session.flush()
        filler.items[name] = item.id
        for label in CRATES.get(name, ()):
            session.add(store.new_crate(key, item.id, label))
    filler.loan(
        "Tilleuls petanque club",
        "Maurice Abadie",
        "06 39 98 12 40",
        (-6, -2),
        {CHAIRS: 24, TABLES: 4},
        gone=True,
    )
    filler.loan(
        "East Wind choir",
        "Inès Kermadec",
        "06 39 98 27 15",
        (0, 2),
        {CHAIRS: 60, SOUND: 1},
        gone=True,
        signed=False,
    )
    filler.loan(
        "Green Meadow school",
        "Samira Lodève",
        "06 39 98 44 02",
        (0, 1),
        {TABLES: 10, BARRIERS: 12},
    )
    filler.loan(
        "Festival committee",
        "Paul Hingant",
        "06 39 98 61 73",
        (8, 11),
        {CHAIRS: 110, TABLES: 20, TENTS: 3, SOUND: 2},
    )
    filler.hold(CHAIRS, 6, "broken", None, "Seats to screw back on")
    filler.hold(TENTS, 2, "dirty", 2, "Canvas drying in the workshop")
    # It broke after it was promised: the festival committee has to know.
    filler.hold(SOUND, 1, "broken", None, "Microphone out of order, quote requested")
    session.flush()
