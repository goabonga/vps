# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The groups: who belongs to them, and the roles that they give in each application.

The roles are declared with the application. The groups are data: commands and the console
change them, and each change is in the audit log.
"""

import re
import uuid
from collections.abc import Sequence

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from vps_auth.changes import roles_declared
from vps_auth.models import Account, Group, GroupRole, Membership
from vps_auth.service import Refusal, Service

NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")


def roles_of(
    service: Service, db: Session, account: uuid.UUID, application: str
) -> list[str]:
    """The roles of now, in one application. It never learns the ones of another.

    A role that is not declared any more gives nothing, whatever the groups say.
    """
    client = service.settings.clients.get(application)
    if client is None or not client.roles:
        return []
    query = (
        select(GroupRole.role)
        .join(Membership, Membership.group_id == GroupRole.group_id)
        .where(Membership.account_id == account, GroupRole.client_id == application)
    )
    return sorted(set(db.scalars(query)) & client.roles)


def groups_of(db: Session, account: uuid.UUID) -> list[str]:
    query = select(Group.name).join(Membership, Membership.group_id == Group.id)
    query = query.where(Membership.account_id == account).order_by(Group.name)
    return list(db.scalars(query))


def find(db: Session, name: str) -> Group:
    query = select(Group).where(Group.name == name).with_for_update()
    group = db.scalar(query) if NAME.fullmatch(name) else None
    if group is None:
        raise Refusal("this group does not exist")
    return group


def create(service: Service, db: Session, name: str) -> None:
    if not NAME.fullmatch(name):
        raise Refusal("a group has lowercase letters, digits and dashes")
    if db.scalar(select(Group.id).where(Group.name == name)):
        raise Refusal("this group exists already")
    db.add(Group(name=name))
    service.record(db, "group-made", detail=name)


def rename(service: Service, db: Session, name: str, new: str) -> None:
    """What it gives, and to whom, stays."""
    group = find(db, name)
    if not NAME.fullmatch(new):
        raise Refusal("a group has lowercase letters, digits and dashes")
    if db.scalar(select(Group.id).where(Group.name == new)):
        raise Refusal("this group exists already")
    group.name = new
    service.record(db, "group-renamed", detail=new, changes={"name": (name, new)})


def remove(service: Service, db: Session, name: str) -> None:
    db.delete(find(db, name))
    service.record(db, "group-removed", detail=name)


def give_role(
    service: Service, db: Session, name: str, application: str, role: str
) -> None:
    if role not in roles_declared(service, db, application):
        raise Refusal("this application does not declare this role")
    values = {"group_id": find(db, name).id, "client_id": application, "role": role}
    db.execute(insert(GroupRole).values(values).on_conflict_do_nothing())
    service.record(db, "role-given", client=application, detail=f"{name}: {role}")


def take_role(
    service: Service, db: Session, name: str, application: str, role: str
) -> None:
    """Also for a role, or an application, that is not declared any more."""
    query = delete(GroupRole).where(
        GroupRole.group_id == find(db, name).id,
        GroupRole.client_id == application,
        GroupRole.role == role,
    )
    if not db.scalars(query.returning(GroupRole.role)).all():
        raise Refusal("this group does not give this role")
    service.record(db, "role-taken", client=application, detail=f"{name}: {role}")


def add_member(service: Service, db: Session, name: str, account: Account) -> None:
    values = {"group_id": find(db, name).id, "account_id": account.id}
    db.execute(insert(Membership).values(values).on_conflict_do_nothing())
    service.record(db, "member-added", account.id, detail=name)


def remove_member(service: Service, db: Session, name: str, account: Account) -> None:
    query = delete(Membership).where(
        Membership.group_id == find(db, name).id, Membership.account_id == account.id
    )
    if not db.scalars(query.returning(Membership.account_id)).all():
        raise Refusal("this account is not in this group")
    service.record(db, "member-removed", account.id, detail=name)


def describe(db: Session) -> list[dict[str, object]]:
    """Every group, for the command that shows them."""
    members = select(Account.email).join(
        Membership, Membership.account_id == Account.id
    )

    def rows(group: Group) -> Sequence[GroupRole]:
        return db.scalars(
            select(GroupRole)
            .where(GroupRole.group_id == group.id)
            .order_by(GroupRole.client_id, GroupRole.role)
        ).all()

    return [
        {
            "name": group.name,
            "roles": [f"{row.client_id}: {row.role}" for row in rows(group)],
            "members": sorted(
                db.scalars(members.where(Membership.group_id == group.id))
            ),
        }
        for group in db.scalars(select(Group).order_by(Group.name)).all()
    ]
