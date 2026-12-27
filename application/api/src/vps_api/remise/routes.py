# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of remise, under /api/remise.

The keeper has the key of the link of the shed. A borrower has nothing: the QR code of a crate
only opens the signature of what was just counted.
"""

from datetime import date, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from sqlalchemy import Row, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from vps_api.database import DatabaseSession
from vps_api.remise import access, example, shelf, store
from vps_api.remise.bodies import (
    CrateBody,
    Day,
    DepartureBody,
    ExtendBody,
    HoldBody,
    ItemBody,
    LiftBody,
    LoanBody,
    NewShed,
    ReturnBody,
    SignatureBody,
)
from vps_api.remise.limits import Limiter, Rate, problem
from vps_bdd.models.remise import Crate, Handover, Hold, Item, Line, Loan, Shed

router = APIRouter(prefix="/api/remise", tags=["remise"])

NEW_SHEDS = Rate(20, 3600)
ALL_NEW_SHEDS = Rate(300, 3600)
BAD_SECRETS = Rate(60, 600)
WRITES = Rate(1200, 3600)

MAX_SHEDS = 5_000
MAX_ITEMS = 80
MAX_CRATES = 200
MAX_HOLDS = 300
# How long a loan can last, and how far it can be promised.
LONGEST = timedelta(days=62)
FURTHEST = timedelta(days=730)
# The loans that ended, on the page.
RECENT = 20


def limiter_of(request: Request) -> Limiter:
    limiter: Limiter = request.app.state.limiter
    return limiter


Limits = Annotated[Limiter, Depends(limiter_of)]
Secret = Annotated[str | None, Header(alias="Authorization", include_in_schema=False)]


def address(request: Request) -> str:
    return request.client.host if request.client else ""


def key_of(request: Request, limiter: Limits, authorization: Secret = None) -> str:
    key = access.bearer(authorization, access.KEY)
    if key is None:
        limiter.hit("bad secret", address(request), BAD_SECRETS)
        raise problem(401, "unknown_link", "this link opens nothing")
    return key


Key = Annotated[str, Depends(key_of)]


def current_shed(
    request: Request, session: DatabaseSession, limiter: Limits, key: Key
) -> Shed:
    shed = session.scalars(
        select(Shed).where(Shed.key_hash == access.hash_of(key))
    ).one_or_none()
    if shed is None:
        limiter.hit("bad secret", address(request), BAD_SECRETS)
        raise problem(401, "unknown_link", "this link opens nothing")
    if request.method != "GET":
        limiter.hit("write", str(shed.id), WRITES)
    today = store.today_of(session)
    if shed.used_on < today:
        shed.used_on = today
        store.forget(session, shed.id, today)
        session.commit()
    return shed


CurrentShed = Annotated[Shed, Depends(current_shed)]


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat(timespec="seconds") if moment else None


def _count(session: Session, what: Any, *conditions: Any) -> int:
    return session.scalars(select(func.count(what)).where(*conditions)).one()


# The shed.


@router.post("/sheds", status_code=201)
def create_shed(
    body: NewShed, request: Request, session: DatabaseSession, limiter: Limits
) -> dict[str, str]:
    """Creates a shed. Its key is only given here: it is not kept."""
    key = _new_shed(session, limiter, address(request), body.name)
    session.commit()
    return {"key": key}


@router.post("/sheds/example", status_code=201)
def create_example(
    request: Request, session: DatabaseSession, limiter: Limits
) -> dict[str, str]:
    """A shed of invented people, with a late loan, a shortage and a count to sign."""
    name = example.NAME
    key = _new_shed(session, limiter, address(request), name, example=True)
    example.fill(session, key)
    session.commit()
    return {"key": key}


def _new_shed(
    session: Session, limiter: Limiter, client: str, name: str, example: bool = False
) -> str:
    limiter.hit("new shed", client, NEW_SHEDS)
    limiter.hit("new shed", "", ALL_NEW_SHEDS)
    today = store.today_of(session)
    store.forget_sheds(session, today)
    if _count(session, Shed.id) >= MAX_SHEDS:
        raise problem(503, "service_full", "the service is full")
    key = access.new_key()
    session.add(
        Shed(name=name, key_hash=access.hash_of(key), example=example, used_on=today)
    )
    session.flush()
    return key


def _state(loan: Loan, today: date) -> str:
    if loan.closed_at:
        return "closed" if loan.went_at else "cancelled"
    if loan.went_at:
        return "late" if loan.last_day < today else "out"
    return "expired" if loan.last_day < today else "promised"


def _handover(handover: Handover, now: datetime) -> dict[str, Any]:
    return {
        "id": str(handover.id),
        "kind": handover.kind,
        "lines": handover.lines,
        "note": handover.note,
        "done_at": _iso(handover.done_at),
        "open": store.is_open(handover, now),
        "signed_at": _iso(handover.signed_at),
        "signer": handover.signer,
        "signed_on": handover.signed_on,
        "remark": handover.remark,
    }


@router.get("/shed")
def read_shed(shed: CurrentShed, session: DatabaseSession) -> dict[str, Any]:
    """Everything that the counter shows."""
    today = store.today_of(session)
    now = session.scalars(select(func.now())).one()
    items = session.scalars(
        select(Item).where(Item.shed_id == shed.id).order_by(func.lower(Item.name))
    ).all()
    taken = shelf.read_taken(session, shed.id)
    holds: dict[UUID, list[Hold]] = {}
    for hold in session.scalars(
        select(Hold)
        .join(Item, Item.id == Hold.item_id)
        .where(Item.shed_id == shed.id)
        .order_by(Hold.since, Hold.id)
    ):
        holds.setdefault(hold.item_id, []).append(hold)
    crates: dict[UUID, list[Crate]] = {}
    for crate in session.scalars(
        select(Crate)
        .join(Item, Item.id == Crate.item_id)
        .where(Item.shed_id == shed.id)
        .order_by(Crate.label, Crate.id)
    ):
        crates.setdefault(crate.item_id, []).append(crate)
    ended = (
        select(Loan.id)
        .where(Loan.shed_id == shed.id, Loan.closed_at.is_not(None))
        .order_by(Loan.closed_at.desc())
        .limit(RECENT)
    )
    loans = session.scalars(
        select(Loan)
        .where(
            Loan.shed_id == shed.id, or_(Loan.closed_at.is_(None), Loan.id.in_(ended))
        )
        .order_by(Loan.first_day, Loan.last_day, Loan.borrower, Loan.id)
    ).all()
    ids = [loan.id for loan in loans]
    lines: dict[UUID, list[Row[UUID, UUID, int, int, int | None]]] = {}
    for line in session.execute(
        select(Line.loan_id, Line.item_id, Line.asked, Line.held, Line.went)
        .join(Item, Item.id == Line.item_id)
        .where(Line.loan_id.in_(ids))
        .order_by(func.lower(Item.name))
    ):
        lines.setdefault(line.loan_id, []).append(line)
    handovers: dict[UUID, list[Handover]] = {}
    for handover in session.scalars(
        select(Handover)
        .where(Handover.loan_id.in_(ids))
        .order_by(Handover.done_at, Handover.id)
    ):
        handovers.setdefault(handover.loan_id, []).append(handover)
    shortages = {
        item.id: shelf.shortage(item.stock, taken[item.id], today) for item in items
    }
    return {
        "name": shed.name,
        "example": shed.example,
        "today": today.isoformat(),
        "deleted_on": (
            shed.used_on + (store.UNUSED_EXAMPLE if shed.example else store.UNUSED)
        ).isoformat(),
        "items": [
            {
                "id": str(item.id),
                "name": item.name,
                "stock": item.stock,
                "taken": shelf.why(taken[item.id], today, today),
                "holds": [
                    {
                        "id": str(hold.id),
                        "quantity": hold.quantity,
                        "reason": hold.reason,
                        "since": hold.since.isoformat(),
                        "until": hold.until.isoformat() if hold.until else None,
                        "note": hold.note,
                        "loan_id": str(hold.loan_id) if hold.loan_id else None,
                    }
                    for hold in holds.get(item.id, [])
                ],
                "crates": [
                    {"id": str(crate.id), "label": crate.label}
                    for crate in crates.get(item.id, [])
                ],
            }
            for item in items
        ],
        "loans": [
            {
                "id": str(loan.id),
                "borrower": loan.borrower,
                "contact": loan.contact,
                "phone": loan.phone,
                "first_day": loan.first_day.isoformat(),
                "last_day": loan.last_day.isoformat(),
                "state": _state(loan, today),
                "lines": [
                    {
                        "item_id": str(line.item_id),
                        "asked": line.asked,
                        "held": line.held,
                        "went": line.went,
                    }
                    for line in lines.get(loan.id, [])
                ],
                "handovers": [
                    _handover(handover, now) for handover in handovers.get(loan.id, [])
                ],
            }
            for loan in loans
        ],
        "shortages": [
            {"item_id": str(item), **found}
            for item, found in shortages.items()
            if found
        ],
    }


@router.delete("/shed", status_code=204)
def delete_shed(shed: CurrentShed, session: DatabaseSession) -> Response:
    """Everything goes away at once."""
    session.delete(shed)
    session.commit()
    return Response(status_code=204)


# The equipment.


def _item(session: Session, shed: Shed, item_id: UUID, lock: bool = False) -> Item:
    if lock:
        return store.lock_items(session, shed.id, [item_id])[item_id]
    item = session.get(Item, item_id)
    if item is None or item.shed_id != shed.id:
        raise problem(404, "unknown_item", "this equipment is not in the shed")
    return item


def _commit_item(session: Session) -> None:
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise problem(409, "name_taken", "another item has this name") from error


@router.post("/items", status_code=201)
def add_item(
    body: ItemBody, shed: CurrentShed, session: DatabaseSession
) -> dict[str, str]:
    if _count(session, Item.id, Item.shed_id == shed.id) >= MAX_ITEMS:
        raise problem(409, "too_many", f"a shed has {MAX_ITEMS} items at most")
    item = Item(shed_id=shed.id, name=body.name, stock=body.stock)
    session.add(item)
    _commit_item(session)
    return {"id": str(item.id)}


@router.put("/items/{item_id}", status_code=204)
def change_item(
    item_id: UUID, body: ItemBody, shed: CurrentShed, session: DatabaseSession
) -> Response:
    """A stock is a fact: it can be less than what was promised, and the page says so."""
    item = _item(session, shed, item_id, lock=True)
    item.name = body.name
    item.stock = body.stock
    _commit_item(session)
    return Response(status_code=204)


@router.delete("/items/{item_id}", status_code=204)
def delete_item(item_id: UUID, shed: CurrentShed, session: DatabaseSession) -> Response:
    item = _item(session, shed, item_id, lock=True)
    if _count(session, Line.id, Line.item_id == item.id):
        raise problem(409, "was_lent", "a loan names it: set its stock to 0 instead")
    session.delete(item)
    session.commit()
    return Response(status_code=204)


@router.post("/items/{item_id}/crates", status_code=201)
def add_crate(
    item_id: UUID,
    body: CrateBody,
    shed: CurrentShed,
    key: Key,
    session: DatabaseSession,
) -> dict[str, str]:
    item = _item(session, shed, item_id)
    there = select(func.count(Crate.id)).join(Item).where(Item.shed_id == shed.id)
    if session.scalars(there).one() >= MAX_CRATES:
        raise problem(409, "too_many", f"a shed has {MAX_CRATES} labels at most")
    crate = store.new_crate(key, item.id, body.label)
    session.add(crate)
    session.commit()
    return {"id": str(crate.id)}


@router.delete("/crates/{crate_id}", status_code=204)
def delete_crate(
    crate_id: UUID, shed: CurrentShed, session: DatabaseSession
) -> Response:
    """The printed code opens nothing any more."""
    crate = session.get(Crate, crate_id)
    if crate is None:
        raise problem(404, "unknown_crate", "there is no such label")
    _item(session, shed, crate.item_id)
    session.delete(crate)
    session.commit()
    return Response(status_code=204)


@router.get("/labels")
def read_labels(
    shed: CurrentShed, key: Key, session: DatabaseSession
) -> list[dict[str, str]]:
    """What to print on the crates, with the secret of each QR code."""
    rows = session.execute(
        select(Crate.id, Crate.label, Item.name)
        .join(Item, Item.id == Crate.item_id)
        .where(Item.shed_id == shed.id)
        .order_by(func.lower(Item.name), Crate.label, Crate.id)
    )
    return [
        {
            "id": str(row.id),
            "label": row.label,
            "item": row.name,
            "tag": access.tag_of(key, row.id),
        }
        for row in rows
    ]


@router.post("/holds", status_code=204)
def add_hold(body: HoldBody, shed: CurrentShed, session: DatabaseSession) -> Response:
    """Puts equipment aside. It is a fact: it is never refused for a promise."""
    item = _item(session, shed, body.item_id, lock=True)
    known = session.get(Hold, body.id)
    if known:
        if known.item_id != item.id:
            raise problem(409, "already_sent", "this hold is another one")
        return Response(status_code=204)
    if body.quantity > item.stock:
        raise problem(409, "more_than_stock", "more than what the shed has")
    there = select(func.count(Hold.id)).join(Item).where(Item.shed_id == shed.id)
    if session.scalars(there).one() >= MAX_HOLDS:
        raise problem(409, "too_many", f"{MAX_HOLDS} holds are open")
    session.add(Hold(**body.model_dump(), since=store.today_of(session)))
    session.commit()
    return Response(status_code=204)


@router.post("/holds/{hold_id}/lift", status_code=204)
def lift_hold(
    hold_id: UUID, body: LiftBody, shed: CurrentShed, session: DatabaseSession
) -> Response:
    """Clean, repaired or found again; or gone for good, and the stock says so."""
    hold = session.scalars(
        select(Hold).where(Hold.id == hold_id).with_for_update()
    ).one_or_none()
    if hold is None:
        raise problem(404, "unknown_hold", "it is not aside any more")
    item = _item(session, shed, hold.item_id, lock=True)
    if hold.quantity != body.held or body.quantity > hold.quantity:
        raise problem(409, "changed", "it changed meanwhile")
    if body.gone:
        item.stock = max(0, item.stock - body.quantity)
    if hold.quantity == body.quantity:
        session.delete(hold)
    else:
        hold.quantity -= body.quantity
    session.commit()
    return Response(status_code=204)


# The loans.


def _check_days(first: date, last: date, today: date) -> None:
    if last - first >= LONGEST:
        raise problem(422, "too_long", f"{LONGEST.days} days at most")
    if last > today + FURTHEST:
        raise problem(422, "too_far", f"at most {FURTHEST.days} days from now")


@router.get("/availability")
def read_availability(
    first_day: Annotated[Day, Query()],
    last_day: Annotated[Day, Query()],
    shed: CurrentShed,
    session: DatabaseSession,
) -> dict[str, Any]:
    """How many of each item are free during all of these days, and why the others are not."""
    today = store.today_of(session)
    if not today <= first_day <= last_day:
        raise problem(422, "past", "these days are over, or not in order")
    _check_days(first_day, last_day, today)
    return {
        "first_day": first_day.isoformat(),
        "last_day": last_day.isoformat(),
        "items": _availability(session, shed.id, first_day, last_day),
    }


def _availability(
    session: Session, shed: UUID, first: date, last: date
) -> list[dict[str, Any]]:
    taken = shelf.read_taken(session, shed)
    items = session.scalars(
        select(Item).where(Item.shed_id == shed).order_by(func.lower(Item.name))
    )
    found = []
    for item in items:
        days = shelf.free_days(item.stock, taken[item.id], first, last)
        found.append(
            {
                "item_id": str(item.id),
                "stock": item.stock,
                "free": max(0, min(days)),
                "days": [max(0, day) for day in days],
                "why": shelf.why(taken[item.id], first, last),
            }
        )
    return found


@router.put("/loans/{loan_id}", status_code=204)
def promise_loan(
    loan_id: UUID, body: LoanBody, shed: CurrentShed, session: DatabaseSession
) -> Response:
    """Promises the equipment, all of it or nothing. The page chooses the id, so a request sent
    twice makes one loan."""
    shed_id = shed.id
    today = store.today_of(session)
    known = session.get(Loan, loan_id)
    if known is None:
        if body.first_day < today:
            raise problem(422, "past", "these days are over")
        _check_days(body.first_day, body.last_day, today)
        try:
            store.promise(session, shed_id, loan_id, body)
            session.commit()
            return Response(status_code=204)
        except IntegrityError as error:
            session.rollback()
            if store.is_refused_promise(error):
                raise _not_enough(
                    session,
                    shed_id,
                    {line.item_id: line.count for line in body.lines},
                    body.first_day,
                    body.last_day,
                ) from error
            # The same request, at the same time.
            known = session.get(Loan, loan_id)
            if known is None:
                raise
    if known.shed_id != shed_id or not store.is_same(session, known, body):
        raise problem(409, "already_sent", "this loan is another one")
    return Response(status_code=204)


def _not_enough(
    session: Session, shed: UUID, wanted: dict[UUID, int], first: date, last: date
) -> Exception:
    """What to tell: how many are left of what was refused."""
    items = [
        {"item_id": one["item_id"], "free": one["free"], "wanted": wanted[item]}
        for one in _availability(session, shed, first, last)
        if (item := UUID(one["item_id"])) in wanted and wanted[item] > one["free"]
    ]
    return problem(409, "not_enough", "not enough is free", items=items)


@router.post("/loans/{loan_id}/extend", status_code=204)
def extend_loan(
    loan_id: UUID, body: ExtendBody, shed: CurrentShed, session: DatabaseSession
) -> Response:
    """Another last day. The added days must be free; a loan can always be shorter."""
    shed_id = shed.id
    loan = store.lock_loan(session, shed_id, loan_id)
    today = store.today_of(session)
    if loan.closed_at:
        raise problem(409, "closed", "this loan is over")
    if body.last_day < max(today, loan.first_day):
        raise problem(422, "past", "this day is over")
    before = loan.last_day
    _check_days(max(today, loan.first_day), body.last_day, today)
    held = {item: line.held for item, line in store.lines_of(session, loan).items()}
    store.lock_items(session, shed_id, list(held))
    loan.last_day = body.last_day
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        first = max(today, before + timedelta(days=1))
        raise _not_enough(session, shed_id, held, first, body.last_day) from error
    return Response(status_code=204)


@router.post("/loans/{loan_id}/cancel", status_code=204)
def cancel_loan(loan_id: UUID, shed: CurrentShed, session: DatabaseSession) -> Response:
    loan = store.lock_loan(session, shed.id, loan_id)
    if loan.went_at:
        raise problem(409, "already_gone", "this loan already went")
    if not loan.closed_at:
        store.close(session, loan)
        session.commit()
    return Response(status_code=204)


@router.post("/loans/{loan_id}/departure", status_code=204)
def record_departure(
    loan_id: UUID, body: DepartureBody, shed: CurrentShed, session: DatabaseSession
) -> Response:
    """What was counted at the door. The QR codes of its crates then open the signature."""
    shed_id = shed.id
    loan = store.lock_loan(session, shed_id, loan_id)
    today = store.today_of(session)
    wanted = {line.item_id: line.count for line in body.lines}
    before = loan.first_day - timedelta(days=1)
    try:
        store.depart(session, loan, body, today)
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if store.is_refused_promise(error):
            raise _not_enough(session, shed_id, wanted, today, before) from error
        raise
    return Response(status_code=204)


@router.post("/loans/{loan_id}/return", status_code=204)
def record_return(
    loan_id: UUID, body: ReturnBody, shed: CurrentShed, session: DatabaseSession
) -> Response:
    """What came back, and in which state. The rest is still out."""
    loan = store.lock_loan(session, shed.id, loan_id)
    store.come_back(session, loan, body, store.today_of(session))
    session.commit()
    return Response(status_code=204)


# The signatures.


def _locked_handover(session: Session, handover_id: UUID) -> Handover | None:
    return session.scalars(
        select(Handover).where(Handover.id == handover_id).with_for_update()
    ).one_or_none()


def _handover_of(session: Session, shed: Shed, handover_id: UUID) -> Handover:
    handover = _locked_handover(session, handover_id)
    loan = session.get(Loan, handover.loan_id) if handover else None
    if handover is None or loan is None or loan.shed_id != shed.id:
        raise problem(404, "unknown_handover", "there is no such count")
    return handover


@router.post("/handovers/{handover_id}/open", status_code=204)
def open_signature(
    handover_id: UUID, shed: CurrentShed, session: DatabaseSession
) -> Response:
    """Lets the QR codes of the crates open this signature again, for a while."""
    handover = _handover_of(session, shed, handover_id)
    if handover.signed_at:
        raise problem(409, "already_signed", "this count is already signed")
    handover.open_until = func.now() + store.SIGNING
    session.commit()
    return Response(status_code=204)


@router.post("/handovers/{handover_id}/sign", status_code=204)
def sign_at_the_counter(
    handover_id: UUID, body: SignatureBody, shed: CurrentShed, session: DatabaseSession
) -> Response:
    """The borrower signs on the phone of the keeper."""
    handover = _handover_of(session, shed, handover_id)
    store.sign(session, handover, body.signer, body.remark, "counter")
    session.commit()
    return Response(status_code=204)


def current_crate(
    request: Request,
    session: DatabaseSession,
    limiter: Limits,
    authorization: Secret = None,
) -> Crate:
    tag = access.bearer(authorization, access.CRATE)
    crate = (
        tag
        and session.scalars(
            select(Crate).where(Crate.tag_hash == access.hash_of(tag))
        ).one_or_none()
    )
    if not crate:
        limiter.hit("bad secret", address(request), BAD_SECRETS)
        raise problem(401, "unknown_link", "this code opens nothing")
    if request.method != "GET":
        limiter.hit("write", str(crate.id), WRITES)
    return crate


CurrentCrate = Annotated[Crate, Depends(current_crate)]


def _waiting(session: Session, crate: Crate) -> list[tuple[Handover, Loan]]:
    """The counts to sign now, of the loans that hold what this crate holds."""
    rows = session.execute(
        select(Handover, Loan)
        .join(Loan, Loan.id == Handover.loan_id)
        .join(Line, Line.loan_id == Loan.id)
        .where(
            Line.item_id == crate.item_id,
            Handover.signed_at.is_(None),
            Handover.open_until > func.now(),
        )
        .order_by(Handover.done_at.desc())
        .limit(10)
    )
    return [(handover, loan) for handover, loan in rows]


@router.get("/crate")
def read_crate(crate: CurrentCrate, session: DatabaseSession) -> dict[str, Any]:
    """What somebody who scans a crate sees: nothing about any loan, but while the keeper waits
    for a signature."""
    item = session.get_one(Item, crate.item_id)
    shed = session.get_one(Shed, item.shed_id)
    return {
        "shed": shed.name,
        "item": item.name,
        "label": crate.label,
        "waiting": [
            {
                "id": str(handover.id),
                "kind": handover.kind,
                "borrower": loan.borrower,
                "last_day": loan.last_day.isoformat(),
                "lines": handover.lines,
                "note": handover.note,
            }
            for handover, loan in _waiting(session, crate)
        ],
    }


@router.post("/crate/{handover_id}/sign", status_code=204)
def sign_from_a_crate(
    handover_id: UUID,
    body: SignatureBody,
    crate: CurrentCrate,
    session: DatabaseSession,
) -> Response:
    """The borrower signs on their own phone."""
    handover = _locked_handover(session, handover_id)
    held = select(Line.item_id).where(
        Line.loan_id == (handover.loan_id if handover else None),
        Line.item_id == crate.item_id,
    )
    if handover is None or session.scalars(held).first() is None:
        raise problem(404, "unknown_handover", "there is no such count")
    now = session.scalars(select(func.now())).one()
    if handover.open_until <= now:
        raise problem(409, "signature_closed", "the time to sign is over")
    store.sign(session, handover, body.signer, body.remark, "crate")
    session.commit()
    return Response(status_code=204)
