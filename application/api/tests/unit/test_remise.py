# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of remise: its secrets, its limits, and what it counts."""

from datetime import date, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from vps_api.remise import access, shelf
from vps_api.remise.bodies import LoanBody, NewShed, SignatureBody
from vps_api.remise.limits import Limiter, Rate

TODAY = date(2026, 6, 1)


def test_a_label_is_printed_again_with_the_same_code() -> None:
    key, crate = access.new_key(), uuid4()

    tag = access.tag_of(key, crate)

    assert tag == access.tag_of(key, crate)
    assert tag not in (
        access.tag_of(key, uuid4()),
        access.tag_of(access.new_key(), crate),
    )
    assert len(tag) == len(access.CRATE) + 43


@pytest.mark.parametrize(
    "header",
    [None, "", "Bearer", "Basic remise_key_x", "Bearer x", "Bearer remise_key_£"],
)
def test_only_a_secret_of_ours_is_looked_for(header: str | None) -> None:
    assert access.bearer(header, access.KEY) is None


def test_a_secret_is_only_good_for_what_it_opens() -> None:
    key = access.new_key()

    assert access.bearer(f"Bearer {key}", access.KEY) == key
    assert access.bearer(f"Bearer {key}", access.CRATE) is None


def test_the_limit_starts_again_in_the_next_window() -> None:
    now = 0.0
    limiter = Limiter(lambda: now)
    rate = Rate(2, 60)
    limiter.hit("x", "a", rate)
    limiter.hit("x", "a", rate)
    limiter.hit("x", "b", rate)

    with pytest.raises(HTTPException) as error:
        limiter.hit("x", "a", rate)
    assert error.value.status_code == 429
    assert error.value.headers == {"Retry-After": "61"}
    now = 60.0
    limiter.hit("x", "a", rate)


def test_the_limiter_does_not_grow_for_ever() -> None:
    limiter = Limiter(lambda: 0.0)
    for number in range(Limiter.MAX_KEYS + 50):
        limiter.hit("x", str(number), Rate(1, 60))

    assert len(limiter._counts) == Limiter.MAX_KEYS


def test_a_text_is_on_one_visible_line() -> None:
    assert NewShed(name="  The \n shed ").name == "The shed"
    for text in ("", "   ", "a\x00b", "a\u202eb", "x" * 81):
        with pytest.raises(ValidationError):
            NewShed(name=text)
    with pytest.raises(ValidationError):
        SignatureBody(signer=" ")


def test_an_item_is_asked_once() -> None:
    line = {"item_id": str(uuid4()), "count": 1}
    days = {"first_day": TODAY, "last_day": TODAY}

    LoanBody.model_validate({"borrower": "B", **days, "lines": [line]})
    with pytest.raises(ValidationError, match="twice"):
        LoanBody.model_validate({"borrower": "B", **days, "lines": [line, line]})


def taken(
    quantity: int,
    first: int,
    last: int | None,
    reason: str | None = None,
    went: bool = False,
    loan: UUID | None = None,
) -> shelf.Taken:
    return shelf.Taken(
        item_id=uuid4(),
        quantity=quantity,
        first_day=TODAY + timedelta(first),
        last_day=None if last is None else TODAY + timedelta(last),
        loan_id=loan or uuid4(),
        borrower="B",
        reason=reason,
        went=went,
        due=TODAY - timedelta(1),
    )


def test_each_day_has_its_count() -> None:
    chairs = [taken(3, 0, 1), taken(5, 1, 2), taken(1, -9, None, went=True)]

    assert shelf.free_days(10, chairs, TODAY, TODAY + timedelta(3)) == [6, 1, 4, 9]
    assert [one["kind"] for one in shelf.why(chairs, TODAY, TODAY)] == [
        "promised",
        "late",
    ]
    # What was agreed, and not that nobody knows.
    assert shelf.why(chairs, TODAY, TODAY)[1]["last_day"] == "2026-05-31"


def test_a_shortage_is_the_one_of_a_promise() -> None:
    first, second = uuid4(), uuid4()
    chairs = [
        taken(6, 0, 5, "broken"),
        taken(5, 2, 3, loan=first),
        taken(7, 4, 5, loan=second),
    ]

    assert shelf.shortage(20, chairs, TODAY) is None
    assert shelf.shortage(10, chairs, TODAY) == {
        "first_day": "2026-06-03",
        "count": 3,
        "loans": [str(first), str(second)],
    }
    # Nothing to announce when nobody waits for them.
    assert shelf.shortage(1, chairs[:1], TODAY) is None
