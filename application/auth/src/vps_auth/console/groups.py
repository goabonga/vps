# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The pages of the groups: who belongs to them, and what they give in each application."""

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vps_auth import accounts, groups, people
from vps_auth.console.access import Con, Console
from vps_auth.groups import NAME
from vps_auth.models import Account, Group, GroupRole, Membership

router = APIRouter()

# The members that a page shows. The others are found by their address.
SHOWN = 200


def look(db: Session, name: str) -> Group:
    found = select(Group).where(Group.name == name)
    group = db.scalar(found) if NAME.fullmatch(name) else None
    if group is None:
        raise HTTPException(404, "There is no such group.")
    return group


@router.get("/groups")
def show_all(console: Con) -> Response:
    members = (
        select(func.count())
        .where(Membership.group_id == Group.id)
        .correlate(Group)
        .scalar_subquery()
    )
    with console.reading() as db:
        found = db.execute(select(Group.name, members).order_by(Group.name)).all()
    return console.page("groups.html", groups=[tuple(row) for row in found])


@router.post("/groups")
def create(console: Con) -> Response:
    name = console.form.get("name", "").strip()
    with console.changing() as (service, db):
        groups.create(service, db, name)
        console.tell(db, f"The group {name} was created.")
    return console.done(f"/groups/{name}")


@router.get("/groups/{name}")
def show(console: Con, name: str) -> Response:
    clients = dict(console.ctx.service.settings.clients.items())
    with console.reading() as db:
        group = look(db, name)
        rows = select(GroupRole).where(GroupRole.group_id == group.id)
        order = (GroupRole.client_id, GroupRole.role)
        given = [(row.client_id, row.role) for row in db.scalars(rows.order_by(*order))]
        inside = Membership.account_id == Account.id
        query = select(Account).join(Membership, inside)
        query = query.where(Membership.group_id == group.id)
        members = db.scalars(query.order_by(Account.email).limit(SHOWN + 1)).all()
    return console.page(
        "group.html",
        name=name,
        given=[
            (client, role, client in clients and role in clients[client].roles)
            for client, role in given
        ],
        possible=[
            (client.id, client.name, role)
            for client in sorted(clients.values(), key=lambda one: one.id)
            for role in sorted(client.roles)
            if (client.id, role) not in given
        ],
        members=[(one.id, people.address_of(one)) for one in members[:SHOWN]],
        more=len(members) > SHOWN,
    )


@router.post("/groups/{name}/rename")
def rename(console: Con, name: str) -> Response:
    new = console.form.get("name", "").strip()
    with console.changing() as (service, db):
        groups.rename(service, db, name, new)
        console.tell(db, f"The group {name} is now called {new}.")
    return console.done(f"/groups/{new}")


@router.post("/groups/{name}/remove")
def remove(console: Con, name: str) -> Response:
    with console.changing() as (service, db):
        group = groups.find(db, name)
        rows = select(GroupRole).where(GroupRole.group_id == group.id)
        order = (GroupRole.client_id, GroupRole.role)
        given = [
            f"{row.role} in {row.client_id}"
            for row in db.scalars(rows.order_by(*order))
        ]
        inside = select(func.count()).where(Membership.group_id == group.id)
        people = db.scalar(inside) or 0
        said = [
            f"It has {people} members, and gives these roles: {', '.join(given) or 'none'}."
            " They lose them at once, unless another group gives them."
        ]
        if not console.accepts(said):
            return console.confirm(f"Remove the group {name}?", said, f"/groups/{name}")
        groups.remove(service, db, name)
        console.tell(db, f"The group {name} was removed.")
    return console.done("/groups")


def role_of(console: Console) -> tuple[str, str]:
    client, _, role = console.form.get("role", "").partition(":")
    return client, role


@router.post("/groups/{name}/give")
def give(console: Con, name: str) -> Response:
    client, role = role_of(console)
    with console.changing() as (service, db):
        groups.give_role(service, db, name, client, role)
        console.tell(db, f"The group {name} now gives the role {role} in {client}.")
    return console.done(f"/groups/{name}")


@router.post("/groups/{name}/take")
def take(console: Con, name: str) -> Response:
    client, role = role_of(console)
    with console.changing() as (service, db):
        group = groups.find(db, name)
        inside = select(func.count()).where(Membership.group_id == group.id)
        said = [
            f"{db.scalar(inside) or 0} people lose the role {role} in {client} at once, "
            "unless another group gives it."
        ]
        if not console.accepts(said):
            title = f"Take the role {role} from {name}?"
            return console.confirm(title, said, f"/groups/{name}")
        groups.take_role(service, db, name, client, role)
        told = f"The group {name} does not give the role {role} in {client} any more."
        console.tell(db, told)
    return console.done(f"/groups/{name}")


@router.post("/groups/{name}/add")
def add(console: Con, name: str) -> Response:
    with console.changing() as (service, db):
        account = accounts.find(db, console.form.get("email", ""))
        groups.add_member(service, db, name, account)
        console.tell(db, f"{people.address_of(account)} was added to the group {name}.")
    return console.done(f"/groups/{name}")


@router.post("/groups/{name}/leave")
def leave(console: Con, name: str) -> Response:
    with console.changing() as (service, db):
        account = accounts.find(db, console.form.get("email", ""))
        lost = only_from(db, account, groups.find(db, name))
        said = [f"They lose these roles at once: {', '.join(lost) or 'none'}."]
        if not console.accepts(said):
            title = f"Take {people.address_of(account)} out of {name}?"
            return console.confirm(title, said, f"/groups/{name}")
        groups.remove_member(service, db, name, account)
        told = f"{people.address_of(account)} was taken out of the group {name}."
        console.tell(db, told)
    return console.done(f"/groups/{name}")


def only_from(db: Session, account: Account, group: Group) -> list[str]:
    """The roles that somebody has from this group, and from no other one."""
    given = select(GroupRole).join(
        Membership, Membership.group_id == GroupRole.group_id
    )
    mine: set[str] = set()
    others: set[str] = set()
    for row in db.scalars(given.where(Membership.account_id == account.id)):
        found = mine if row.group_id == group.id else others
        found.add(f"{row.role} in {row.client_id}")
    return sorted(mine - others)
