# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the routes write. Each function is a part of one transaction, that the route commits."""

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from vps_api.remise import access
from vps_api.remise.bodies import DepartureBody, LoanBody, ReturnBody
from vps_api.remise.limits import problem
from vps_bdd.models.remise import PROMISE, Crate, Handover, Hold, Item, Line, Loan, Shed

UNUSED = timedelta(days=365)
UNUSED_EXAMPLE = timedelta(days=7)
# After the return, the people are forgotten, then the loan.
PEOPLE = timedelta(days=30)
HISTORY = timedelta(days=400)
# How long the QR code of a crate opens a signature.
SIGNING = timedelta(minutes=30)
MAX_LOANS = 500


def today_of(session: Session) -> date:
    """The day of the database, which is the one that its trigger uses."""
    found: date = session.scalars(select(func.remise_today())).one()
    return found


def forget_sheds(session: Session, today: date) -> None:
    old_example = and_(Shed.example, Shed.used_on < today - UNUSED_EXAMPLE)
    session.execute(
        delete(Shed)
        .where(or_(Shed.used_on < today - UNUSED, old_example))
        .execution_options(synchronize_session=False)
    )


def forget(session: Session, shed: UUID, today: date) -> None:
    """Once a day, when the shed is opened: erases what is no longer needed."""
    ended = select(Loan.id).where(Loan.shed_id == shed, Loan.closed_at.is_not(None))
    session.execute(
        delete(Loan)
        .where(Loan.id.in_(ended), Loan.closed_at < func.now() - HISTORY)
        .execution_options(synchronize_session=False)
    )
    old = ended.where(Loan.closed_at < func.now() - PEOPLE)
    session.execute(
        update(Loan)
        .where(Loan.id.in_(old))
        .values(contact="", phone="")
        .execution_options(synchronize_session=False)
    )
    session.execute(
        update(Handover)
        .where(Handover.loan_id.in_(old))
        .values(signer="", remark="", note="")
        .execution_options(synchronize_session=False)
    )
    # Nobody came to take them.
    for loan in session.scalars(
        select(Loan).where(
            Loan.shed_id == shed,
            Loan.went_at.is_(None),
            Loan.closed_at.is_(None),
            Loan.last_day < today - PEOPLE,
        )
    ).all():
        close(session, loan)


def close(session: Session, loan: Loan) -> None:
    """Gives back what a loan promised, before it went."""
    session.execute(update(Line).where(Line.loan_id == loan.id).values(held=0))
    loan.closed_at = func.now()


def new_crate(key: str, item_id: UUID, label: str) -> Crate:
    crate_id = uuid4()
    tag = access.tag_of(key, crate_id)
    return Crate(
        id=crate_id, item_id=item_id, label=label, tag_hash=access.hash_of(tag)
    )


def lock_items(session: Session, shed: UUID, items: Sequence[UUID]) -> dict[UUID, Item]:
    """The items, always locked in the same order: two loans of the same ones cannot block each
    other. The trigger would only lock them one by one."""
    found = session.scalars(
        select(Item)
        .where(Item.shed_id == shed, Item.id.in_(items))
        .order_by(Item.id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    ).all()
    if len(found) != len(items):
        raise problem(404, "unknown_item", "this equipment is not in the shed")
    return {item.id: item for item in found}


def lock_loan(session: Session, shed: UUID, loan_id: UUID) -> Loan:
    loan = session.scalars(
        select(Loan)
        .where(Loan.id == loan_id, Loan.shed_id == shed)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one_or_none()
    if loan is None:
        raise problem(404, "unknown_loan", "there is no such loan")
    return loan


def lines_of(session: Session, loan: Loan) -> dict[UUID, Line]:
    lines = session.scalars(select(Line).where(Line.loan_id == loan.id))
    return {line.item_id: line for line in lines}


def is_same(session: Session, loan: Loan, body: LoanBody) -> bool:
    wanted = {line.item_id: line.count for line in body.lines}
    written = {item: line.asked for item, line in lines_of(session, loan).items()}
    return (loan.borrower, loan.first_day, loan.last_day, written) == (
        body.borrower,
        body.first_day,
        body.last_day,
        wanted,
    )


def broken_constraint(error: IntegrityError) -> str:
    return getattr(getattr(error.orig, "diag", None), "constraint_name", None) or ""


def is_refused_promise(error: IntegrityError) -> bool:
    return broken_constraint(error) == PROMISE


def promise(session: Session, shed: UUID, loan_id: UUID, body: LoanBody) -> None:
    items = lock_items(session, shed, [line.item_id for line in body.lines])
    opened = select(func.count(Loan.id)).where(
        Loan.shed_id == shed, Loan.closed_at.is_(None)
    )
    if session.scalars(opened).one() >= MAX_LOANS:
        raise problem(409, "too_many", f"{MAX_LOANS} loans are open")
    session.add(
        Loan(
            id=loan_id,
            shed_id=shed,
            borrower=body.borrower,
            contact=body.contact,
            phone=body.phone,
            first_day=body.first_day,
            last_day=body.last_day,
        )
    )
    session.flush()
    for line in body.lines:
        session.add(
            Line(
                loan_id=loan_id,
                item_id=items[line.item_id].id,
                first_day=body.first_day,
                last_day=body.last_day,
                asked=line.count,
                held=line.count,
            )
        )
    session.flush()


def names_of(session: Session, items: Sequence[UUID]) -> dict[UUID, str]:
    rows = session.execute(select(Item.id, Item.name).where(Item.id.in_(items)))
    return {row.id: row.name for row in rows}


def is_done(session: Session, loan: Loan, handover: UUID, kind: str) -> bool:
    """Whether this very request was already counted: its answer was lost on the way."""
    done = session.get(Handover, handover)
    if done is None:
        return False
    if done.loan_id != loan.id or done.kind != kind:
        raise problem(409, "already_sent", "this count is another one")
    return True


def record(
    session: Session, loan: Loan, body: DepartureBody | ReturnBody, lines: list[Any]
) -> None:
    kind = "departure" if isinstance(body, DepartureBody) else "return"
    session.add(
        Handover(
            id=body.id,
            loan_id=loan.id,
            kind=kind,
            lines=lines,
            note=body.note,
            open_until=func.now() + SIGNING,
        )
    )
    session.flush()


def matched[T](lines: dict[UUID, Line], counts: dict[UUID, T]) -> list[tuple[Line, T]]:
    if not counts.keys() <= lines.keys():
        raise problem(409, "not_in_loan", "this equipment is not in the loan")
    return [(lines[item], count) for item, count in counts.items()]


def depart(session: Session, loan: Loan, body: DepartureBody, today: date) -> None:
    if is_done(session, loan, body.id, "departure"):
        return
    if loan.closed_at or loan.went_at:
        raise problem(409, "already_gone", "this loan already went or was cancelled")
    if loan.last_day < today:
        raise problem(409, "period_over", "the days of this loan are over")
    lines = lines_of(session, loan)
    lock_items(session, loan.shed_id, list(lines))
    counts = matched(lines, {line.item_id: line.count for line in body.lines})
    if len(counts) != len(lines) or not any(count for _, count in counts):
        raise problem(409, "nothing_counted", "every line needs its count")
    if any(count > line.asked for line, count in counts):
        raise problem(409, "more_than_promised", "more than what was promised")
    names = names_of(session, list(lines))
    written = [
        {"item": names[line.item_id], "asked": line.asked, "went": count}
        for line, count in counts
    ]
    for line, count in counts:
        session.execute(
            update(Line).where(Line.id == line.id).values(went=count, held=count)
        )
    if today < loan.first_day:
        # Taken earlier: the days before must be free too.
        loan.first_day = today
        session.flush()
    loan.went_at = func.now()
    record(session, loan, body, written)


def come_back(session: Session, loan: Loan, body: ReturnBody, today: date) -> None:
    if is_done(session, loan, body.id, "return"):
        return
    if loan.closed_at or not loan.went_at:
        raise problem(409, "not_out", "this loan is not out")
    lines = lines_of(session, loan)
    lock_items(session, loan.shed_id, list(lines))
    counts = matched(lines, {line.item_id: line for line in body.lines})
    if not any(count.total for _, count in counts):
        raise problem(409, "nothing_counted", "nothing came back")
    if any(count.total > line.held for line, count in counts):
        raise problem(409, "more_than_out", "more than what was still out")
    names = names_of(session, list(lines))
    written = []
    for line, count in counts:
        state = count.model_dump(exclude={"item_id"})
        left = line.held - count.total
        if count.total or left:
            written.append({"item": names[line.item_id], **state, "still_out": left})
        if not count.total:
            continue
        for reason in ("dirty", "broken", "missing"):
            if state[reason]:
                session.add(
                    Hold(
                        id=uuid4(),
                        item_id=line.item_id,
                        loan_id=loan.id,
                        quantity=state[reason],
                        reason=reason,
                        since=today,
                    )
                )
        for name, number in state.items():
            setattr(line, name, getattr(line, name) + number)
        line.held = left
    session.flush()
    if not any(line.held for line in lines.values()):
        loan.closed_at = func.now()
    record(session, loan, body, written)


def sign(
    session: Session, handover: Handover, signer: str, remark: str, where: str
) -> None:
    """Once. The same signature sent again changes nothing."""
    if handover.signed_at:
        if (handover.signer, handover.remark) == (signer, remark):
            return
        raise problem(409, "already_signed", "this count is already signed")
    handover.signed_at = func.now()
    handover.signer = signer
    handover.remark = remark
    handover.signed_on = where


def is_open(handover: Handover, now: datetime) -> bool:
    return handover.signed_at is None and handover.open_until > now
