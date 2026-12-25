# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What reprise reads and writes in the database."""

import hashlib
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, cast

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session

from vps_api.reprise import access
from vps_api.reprise.documents import RuleFacts, Survey
from vps_api.reprise.history import Kind, Outcome, Said, Seen, Story, Taken, replay
from vps_api.reprise.limits import problem
from vps_api.reprise.matching import (
    Group,
    KnownFault,
    KnownMark,
    corrected,
    group,
    match,
)
from vps_api.reprise.traits import Traits
from vps_bdd.models.reprise import Fault, Key, Mark, Note, Report, Sighting, Site

LIFE = timedelta(days=365)
EXAMPLE_LIFE = timedelta(days=7)

MAX_REPORTS = 100
MAX_FAULTS = 2000
MAX_GROUPS = 1000
MAX_SIGHTINGS = 60_000
MAX_NOTES = 200


def open_site(
    session: Session, name: str, now: datetime, example: bool
) -> tuple[Site, str]:
    """Makes a site, and gives the secret of its link."""
    # Nothing else runs at night to do it: each new site takes away the ones that expired.
    expired = select(Site.id).where(Site.expires_at < now).limit(50)
    session.execute(delete(Site).where(Site.id.in_(expired)))
    life = EXAMPLE_LIFE if example else LIFE
    site = Site(name=name, example=example, expires_at=now + life)
    session.add(site)
    session.flush()
    return site, give_key(session, site, "owner")


def give_key(session: Session, site: Site, role: access.Role) -> str:
    """A new secret for this role. The one that it replaces opens nothing any more."""
    secret = access.new_secret(role)
    session.execute(delete(Key).where(Key.site_id == site.id, Key.role == role))
    session.add(Key(hash=access.hash_of(secret), site_id=site.id, role=role))
    return secret


def site_of(
    session: Session, secret: bytes, now: datetime
) -> tuple[Site, access.Role] | None:
    """The site that a secret opens, which lives longer for it."""
    row = session.execute(
        select(Site, Key.role)
        .join(Key, Key.site_id == Site.id)
        .where(Key.hash == secret, Site.expires_at >= now)
    ).one_or_none()
    if row is None:
        return None
    site, role = row
    if not site.example and site.expires_at < now + LIFE - timedelta(days=1):
        site.expires_at = now + LIFE
        session.commit()
    return site, cast(access.Role, role)


def lock(session: Session, site: Site) -> None:
    """What changes a site is done one after the other."""
    session.execute(select(Site.id).where(Site.id == site.id).with_for_update())


@dataclass
class Followed:
    """A fault, with everything that happened to it."""

    fault: Fault
    story: Story
    marks: list[Mark] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)
    # The page and the count of each report, and the last report of each page.
    seen: list[Seen] = field(default_factory=list)
    # The faults that may be this one, until a person says it.
    asked_by: list[int] = field(default_factory=list)

    @property
    def number(self) -> int:
        return self.fault.number

    @property
    def is_asked(self) -> bool:
        return bool(self.asked_by) or any(mark.maybe_id for mark in self.marks)

    @property
    def pages(self) -> set[str]:
        return {*self.story.open_pages, *self.story.closed_pages}


@dataclass
class Book:
    """All of a site."""

    reports: list[Report]
    faults: dict[int, Followed]


def read_book(session: Session, site: Site) -> Book:
    reports = list(
        session.scalars(
            select(Report).where(Report.site_id == site.id).order_by(Report.number)
        )
    )
    numbers = {one.id: one.number for one in reports}
    taken = [Taken(one.number, one.taken_at) for one in reports]
    marks: dict[int, list[Mark]] = defaultdict(list)
    fault_of: dict[int, int] = {}
    asked: dict[int, list[int]] = defaultdict(list)
    for mark in session.scalars(
        select(Mark).where(Mark.site_id == site.id).order_by(Mark.id)
    ):
        marks[mark.fault_id].append(mark)
        fault_of[mark.id] = mark.fault_id
        if mark.maybe_id:
            asked[mark.maybe_id].append(mark.fault_id)
    seen: dict[int, list[Seen]] = defaultdict(list)
    for mark_id, report_id, page, outcome, count in session.execute(
        select(
            Sighting.mark_id,
            Sighting.report_id,
            Sighting.page,
            Sighting.outcome,
            Sighting.count,
        ).where(Sighting.report_id.in_(numbers))
    ):
        seen[fault_of[mark_id]].append(
            Seen(numbers[report_id], page, cast(Outcome, outcome), count)
        )
    notes: dict[int, list[Note]] = defaultdict(list)
    for note in session.scalars(
        select(Note)
        .join(Fault, Fault.id == Note.fault_id)
        .where(Fault.site_id == site.id)
        .order_by(Note.at, Note.id)
    ):
        notes[note.fault_id].append(note)
    faults = {}
    for fault in session.scalars(
        select(Fault).where(Fault.site_id == site.id).order_by(Fault.number)
    ):
        said = [Said(note.at, cast(Kind, note.kind)) for note in notes[fault.id]]
        faults[fault.id] = Followed(
            fault,
            replay(taken, seen[fault.id], said, fault.pages),
            marks[fault.id],
            notes[fault.id],
            seen[fault.id],
        )
    for target, askers in asked.items():
        faults[target].asked_by = sorted({faults[one].number for one in askers})
    return Book(reports, faults)


def find(book: Book, number: int) -> Followed:
    for one in book.faults.values():
        if one.number == number:
            return one
    raise problem(404, "no_fault", "there is no fault with this number")


def next_number(session: Session, site: Site) -> int:
    """The number of a new fault, when there is room for it."""
    count, last = session.execute(
        select(func.count(), func.max(Fault.number)).where(Fault.site_id == site.id)
    ).one()
    if count >= MAX_FAULTS:
        raise problem(409, "too_many_faults", f"a site has {MAX_FAULTS} faults at most")
    return (last or 0) + 1


def fault_from(survey: Survey, one: Group, site: Site, number: int) -> Fault:
    facts = survey.rules.get(one.rule, RuleFacts())
    return Fault(
        site_id=site.id,
        number=number,
        rule=one.rule,
        title=facts.title or one.rule.partition(":")[2],
        impact=facts.impact,
        wcag=list(facts.wcag),
        rgaa=list(facts.rgaa),
        pages=[],
        component="",
        who="",
    )


def add_report(
    session: Session, site: Site, content: bytes, survey: Survey, now: datetime
) -> dict[str, Any]:
    """Keeps what a survey says of each fault, known or new. Tells what changed."""
    lock(session, site)
    before = read_book(session, site)
    digest = hashlib.sha256(content).digest()
    taken_at = survey.taken_at or now
    last = before.reports[-1] if before.reports else None
    if any(one.digest == digest for one in before.reports):
        raise problem(409, "already_sent", "this report was already sent")
    if last and taken_at < last.taken_at:
        raise problem(409, "too_old", "the site has a more recent report")
    if len(before.reports) >= MAX_REPORTS:
        raise problem(
            409, "too_many_reports", f"a site has {MAX_REPORTS} reports at most"
        )

    groups = group(survey)
    if len(groups) > MAX_GROUPS:
        raise problem(422, "too_many_groups", f"more than {MAX_GROUPS} components")
    marks = [
        KnownMark(
            mark.id,
            one.fault.id,
            one.fault.rule or "",
            mark.key,
            Traits.load(mark.traits),
        )
        for one in before.faults.values()
        for mark in one.marks
    ]
    known = {
        one.fault.id: KnownFault(
            set(one.story.open_pages), one.pages, not one.story.sure
        )
        for one in before.faults.values()
    }
    matches = match(groups, marks, known, survey)
    closed = corrected(matches, marks, known, survey)

    lines = sum(len(one.seen) for one in before.faults.values())
    if lines + len(closed) + sum(len(one.pages) for one in groups) > MAX_SIGHTINGS:
        raise problem(409, "too_large_site", "this site has too many pages and faults")
    report = Report(
        site_id=site.id,
        number=(last.number if last else 0) + 1,
        digest=digest,
        taken_at=taken_at,
        tools=sorted(survey.tools),
        pages=sorted(survey.pages),
        rules=sorted(
            {
                rule
                for page in survey.pages.values()
                for rule in page.judged | page.nothing
            }
        ),
        criteria=sorted(survey.criteria),
        occurrences=sum(len(page.hits) for page in survey.pages.values()),
    )
    session.add(report)
    session.flush()

    number = next_number(session, site) if any(not one.mark for one in matches) else 0
    rows: list[dict[str, Any]] = []
    for one in matches:
        found = one.group
        if one.exact and one.mark:
            mark_id = one.mark.mark
        else:
            if one.mark is None:
                fault = fault_from(survey, found, site, number)
                number += 1
                session.add(fault)
                session.flush()
                fault_id = fault.id
            else:
                fault_id = one.mark.fault
            mark = Mark(
                site_id=site.id,
                fault_id=fault_id,
                report_id=report.id,
                key=found.key,
                traits=found.traits.stored(),
                how="alike" if one.mark else "new",
                score=round(one.likeness.score * 100),
                reasons=one.likeness.reasons,
                maybe_id=one.maybe.fault if one.maybe else None,
            )
            session.add(mark)
            session.flush()
            mark_id = mark.id
        rows += [
            {
                "mark_id": mark_id,
                "report_id": report.id,
                "page": path,
                "outcome": "doubt" if place.doubt else "seen",
                "count": place.count,
                "selector": place.element.selector,
                "snippet": place.element.snippet,
            }
            for path, place in found.pages.items()
        ]
    rows += [
        {
            "mark_id": one.mark,
            "report_id": report.id,
            "page": one.page,
            "outcome": one.outcome,
            "count": 0,
            "selector": "",
            "snippet": "",
        }
        for one in closed
    ]
    if rows:
        session.execute(insert(Sighting), rows)
    if len(before.faults) + sum(not one.mark for one in matches) > MAX_FAULTS:
        raise problem(409, "too_many_faults", f"a site has {MAX_FAULTS} faults at most")
    session.flush()
    session.expire_all()
    return told(before, read_book(session, site), report.number, matches)


def told(before: Book, after: Book, number: int, matches: list[Any]) -> dict[str, Any]:
    """What a report changed: the numbers of the faults."""
    new: list[int] = []
    returned: list[int] = []
    fixed: list[int] = []
    alike: list[int] = []
    asked: list[int] = []
    for key, one in after.faults.items():
        old = before.faults.get(key)
        if old is None:
            (asked if one.is_asked else new).append(one.number)
        elif one.story.returns > old.story.returns:
            returned.append(one.number)
        elif one.story.state == "fixed" != old.story.state and not one.is_asked:
            fixed.append(one.number)
        if old and len(one.marks) > len(old.marks):
            alike.append(one.number)
    return {
        "number": number,
        "components": len(matches),
        "new": new,
        "asked": asked,
        "returned": returned,
        "fixed": fixed,
        "alike": alike,
    }


def drop_last_report(session: Session, site: Site) -> None:
    """Forgets the last report, and the faults that only it knew."""
    lock(session, site)
    last = session.scalar(
        select(Report)
        .where(Report.site_id == site.id)
        .order_by(Report.number.desc())
        .limit(1)
    )
    if last is None:
        raise problem(404, "no_report", "this site has no report")
    session.delete(last)
    session.flush()
    session.execute(
        delete(Fault).where(
            Fault.site_id == site.id,
            Fault.rule.is_not(None),
            ~select(Mark.id).where(Mark.fault_id == Fault.id).exists(),
        )
    )


def add_note(
    session: Session, one: Followed, kind: Kind, author: str, text: str, now: datetime
) -> None:
    if len(one.notes) >= MAX_NOTES:
        raise problem(409, "too_many_notes", f"a fault has {MAX_NOTES} notes at most")
    session.add(
        Note(fault_id=one.fault.id, at=now, kind=kind, author=author, text=text)
    )


def join_faults(session: Session, one: Followed, other: Followed) -> int:
    """They are the same fault: it keeps the smallest number, and both looks."""
    if one.number == other.number:
        raise problem(409, "same_fault", "this is the same fault")
    if one.fault.rule is None or one.fault.rule != other.fault.rule:
        raise problem(409, "other_rule", "these faults do not come from the same rule")
    kept, gone = sorted((one, other), key=lambda followed: followed.number)
    for model in (Mark, Note):
        session.execute(
            update(model)
            .where(model.fault_id == gone.fault.id)
            .values(fault_id=kept.fault.id)
        )
    moved = [mark.id for mark in gone.marks]
    session.execute(
        update(Mark).where(Mark.id.in_(moved)).values(how="person", maybe_id=None)
    )
    # The other questions that this answers, or that would now ask about itself.
    session.execute(
        update(Mark)
        .where(Mark.maybe_id == gone.fault.id)
        .values(maybe_id=kept.fault.id)
    )
    session.execute(
        update(Mark)
        .where(Mark.fault_id == kept.fault.id, Mark.maybe_id == kept.fault.id)
        .values(maybe_id=None)
    )
    session.execute(delete(Fault).where(Fault.id == gone.fault.id))
    return kept.number


def refuse_likeness(session: Session, one: Followed) -> None:
    """They are not the same fault: the question is not asked again."""
    session.execute(
        update(Mark).where(Mark.fault_id == one.fault.id).values(maybe_id=None)
    )


def take_apart(session: Session, site: Site, one: Followed, mark_id: int) -> int:
    """A look that was given to the wrong fault becomes a fault of its own."""
    mark = next((mark for mark in one.marks if mark.id == mark_id), None)
    if mark is None:
        raise problem(404, "no_mark", "this fault does not have this look")
    if len(one.marks) < 2:
        raise problem(409, "only_mark", "a fault keeps one look at least")
    source = one.fault
    fault = Fault(
        site_id=site.id,
        number=next_number(session, site),
        rule=source.rule,
        title=source.title,
        impact=source.impact,
        wcag=source.wcag,
        rgaa=source.rgaa,
        pages=[],
        component="",
        who="",
    )
    session.add(fault)
    session.flush()
    mark.fault_id = fault.id
    mark.how = "person"
    mark.maybe_id = None
    return fault.number
