# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The example: a shop that does not exist, seen by axe-core at four moments of its life.

The reports are real: axe-core read four versions of a small site made for this, whose faults were
put there on purpose. Between the first and the second one, all of its markup was written again.
"""

from datetime import datetime, timedelta
from importlib.resources import files

from sqlalchemy.orm import Session

from vps_api.reprise import store
from vps_api.reprise.documents import read
from vps_api.reprise.history import Kind
from vps_api.reprise.traits import Traits
from vps_bdd.models.reprise import Fault, Site

REPORTS = files("vps_api.reprise") / "example_reports"

# How many days ago each report was made.
AGES = {1: 190, 2: 113, 3: 64, 4: 15}

# What the agency wrote: the days ago, the rule and the component, what it says.
NOTES: tuple[tuple[int, str, str, Kind, str, str], ...] = (
    (
        *(110, "axe:link-name", "a.footer-social", "claimed"),
        *("Ines", "Label added to the icons of the footer."),
    ),
    (
        *(60, "axe:link-name", "a.footer-social", "comment"),
        *("Karim", "The label is in the mock-up, not in the published component."),
    ),
    (
        *(12, "axe:select-name", "select.field-select", "claimed"),
        *("Ines", "“Quantity” label added, online on Monday."),
    ),
    (
        *(58, "axe:color-contrast", "h1", "dismissed"),
        *("Karim", "Measured by hand on the lightest part of the gradient: 7.4:1."),
    ),
)


def fill(session: Session, site: Site, now: datetime) -> None:
    for number, age in AGES.items():
        content = (REPORTS / f"{number}.json").read_bytes()
        survey = read(content, now)
        survey.taken_at = now - timedelta(days=age)
        store.add_report(session, site, content, survey, now)
    number = store.next_number(session, site)
    session.add(
        Fault(
            site_id=site.id,
            number=number,
            rule=None,
            title="The error of the form is not announced",
            impact="serious",
            wcag=[],
            rgaa=["7.5"],
            pages=["/contact"],
            component="form",
            who="A blind person sends the form, and nothing says that it was refused.",
        )
    )
    session.flush()
    book = store.read_book(session, site)
    for age, rule, component, kind, author, text in NOTES:
        for one in book.faults.values():
            names = [Traits.load(mark.traits).name() for mark in one.marks]
            if one.fault.rule == rule and component in names:
                at = now - timedelta(days=age)
                store.add_note(session, one, kind, author, text, at)
                break
