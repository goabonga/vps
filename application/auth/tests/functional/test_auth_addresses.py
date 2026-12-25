# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The email addresses of an account."""

import uuid

import pytest
from auth_world import ME, World
from sqlalchemy.exc import IntegrityError

from vps_auth import accounts, addresses
from vps_auth.models import Account

OTHER, SECOND = "friend@mail.test", "second@mail.test"


def give(world: World, email: str, to: str = ME) -> None:
    """One more confirmed address, without the pages."""
    with world.service.sessions.begin() as db:
        account = addresses.account_of(db, to)
        assert account
        addresses.give(world.service, db, account, email)


def test_an_address_has_one_account(world: World) -> None:
    """The database refuses the second one, whatever comes at the same time."""
    world.open_account(OTHER)
    give(world, SECOND)
    with pytest.raises(IntegrityError, match="uq_address_used"):
        give(world, SECOND, to=OTHER)
    with (
        pytest.raises(IntegrityError, match="uq_address_used"),
        world.service.sessions.begin() as db,
    ):
        accounts.open_account(world.service, db, SECOND, "a hash")


@pytest.mark.parametrize("default", [None, OTHER])
def test_the_default_address_is_one_of_the_account(
    world: World, default: str | None
) -> None:
    world.open_account(OTHER)
    world.admin("delete", OTHER)
    with (
        pytest.raises(IntegrityError, match="fk_account_id_email_address"),
        world.service.sessions.begin() as db,
    ):
        if default:
            db.get_one(Account, world.account().id).email = default
        else:
            db.add(Account(id=uuid.uuid4(), email=OTHER, password="a hash"))
