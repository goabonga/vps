# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What an administrator changes in the applications of the database, and what it breaks.

In the transaction of the caller, which makes one change at a time: a service is never
removed while another application starts to call it. What an application may declare is
decided by Client. Here are only the rules between applications, and the ones that bound what
an administrator who was robbed can do.
"""

import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import ColumnElement, any_, delete, func, literal, select, update
from sqlalchemy.orm import InstrumentedAttribute, Session

from vps_auth.applications import Applications
from vps_auth.models import (
    Application,
    ApplicationSecret,
    Consent,
    DeviceRequest,
    Grant,
    Group,
    GroupRole,
    LogoutNotice,
    Membership,
    PersonalToken,
    SignedInto,
    SignIn,
)
from vps_auth.protocol.clients import IDENTIFIER, Client, digest
from vps_auth.protocol.redirects import origin
from vps_auth.service import Refusal, Service, new_secret
from vps_auth.settings import CONSOLE, read_declaration

MOST = 100
# For how long the previous secret can still be accepted.
OVERLAPS = {"0": timedelta(0), "1": timedelta(hours=1), "24": timedelta(hours=24)}
# A process that has not read yet that it was disabled gives nothing more after that.
SETTLED = timedelta(minutes=1)


class Stale(Refusal):
    """The page that was answered shows something older."""


def declared(service: Service) -> Mapping[str, Client]:
    clients = service.settings.clients
    return clients.declared if isinstance(clients, Applications) else clients


def own(service: Service, address: str) -> bool:
    """Whether an address is on one of the hosts that the settings say are ours."""
    host = urlsplit(address).hostname or ""
    domains = service.settings.own_domains
    return any(host == one or host.endswith(f".{one}") for one in domains)


def read(service: Service, declaration: Mapping[str, Any]) -> Client:
    """The application of a declaration, when an administrator may add it."""
    try:
        client = read_declaration(dict(declaration))
    except ValueError as error:
        raise Refusal(str(error)) from error
    if not declaration.get("name"):
        raise Refusal("An application needs a name, that people read.")
    # Nobody is asked, or this server calls the address: only for what Git names.
    if client.first_party and not all(
        own(service, uri) for uri in client.redirect_uris
    ):
        raise Refusal(
            "People are only not asked for an application on one of the own_domains of the "
            "settings."
        )
    called = client.backchannel_logout_uri
    if called and not own(service, called):
        raise Refusal(
            "This service only calls an address on one of the own_domains of the settings."
        )
    return client


@dataclass(frozen=True)
class Called:
    """A service that an application can call."""

    id: str
    name: str
    scopes: Mapping[str, str]


def callable_ones(db: Session, service: Service) -> dict[str, Called]:
    """The services that an application can call: no device, nor us.

    From what is written, and not from a Client: one that is wrong does not stop the others.
    """
    known = {
        one.id: Called(one.id, one.name, dict(one.service_scopes))
        for one in declared(service).values()
        if not one.device and one.id != CONSOLE
    }
    for row in db.scalars(select(Application)):
        if row.id not in declared(service) and not row.declaration.get("device"):
            scopes = row.declaration.get("service_scopes", {})
            known[row.id] = Called(row.id, row.declaration["name"], scopes)
    return known


def check_called(db: Session, service: Service, client: Client) -> None:
    """The services that it calls exist, receive tokens, and declare what it asks for."""
    known = callable_ones(db, service)
    for name in client.audiences:
        if name == client.id or name not in known:
            raise Refusal(f"{name} is not a service that can be called.")
    for scope in client.scopes:
        name, found, wanted = scope.partition(":")
        if found and wanted not in known[name].scopes:
            raise Refusal(f"{name} does not declare the scope {wanted}.")


def as_read(name: str) -> str:
    """The same for two names that a person takes for one: not the case, the width, nor the
    marks on the letters. Look-alike letters of other alphabets are not known here.
    """
    letters = unicodedata.normalize("NFKD", name.casefold())
    shown = (one for one in letters if not unicodedata.category(one).startswith("M"))
    return " ".join("".join(shown).casefold().split())


def check_name(db: Session, service: Service, client: Client) -> None:
    """People read the name of an application before they accept: it is the one of nobody else."""
    added = {
        row.id: row.declaration["name"] for row in db.scalars(select(Application)).all()
    }
    known = {**added, **{one.id: one.name for one in declared(service).values()}}
    known.pop(client.id, None)
    taken = {as_read(name) for name in (*known.values(), service.settings.product_name)}
    if as_read(client.name) in taken:
        raise Refusal("Another application has this name.")


def find(db: Session, name: str, version: int | None = None) -> Application:
    found = None
    if IDENTIFIER.fullmatch(name):
        query = select(Application).where(Application.id == name).with_for_update()
        found = db.scalar(query.execution_options(populate_existing=True))
    if found is None:
        raise Refusal("This application does not exist any more.")
    if version is not None and found.version != version:
        raise Stale("Somebody changed this application meanwhile. Read it again.")
    return found


def touch(service: Service, row: Application) -> None:
    row.version += 1
    row.changed_at = service.now()


def add(service: Service, db: Session, declaration: Mapping[str, Any]) -> str:
    """The secret, that nobody sees again. Nothing for a device, that has none."""
    client = read(service, declaration)
    if client.id == CONSOLE or client.id in declared(service):
        raise Refusal("The settings have this identifier already.")
    if db.get(Application, client.id):
        raise Refusal("This identifier is taken already.")
    if (db.scalar(select(func.count()).select_from(Application)) or 0) >= MOST:
        raise Refusal(f"There are {MOST} applications already.")
    check_called(db, service, client)
    check_name(db, service, client)
    # One of the settings may have had this name before: nobody accepted this one.
    forget(db, client.id)
    now = service.now()
    kept = {name: value for name, value in declaration.items() if name != "id"}
    db.add(
        Application(
            id=client.id, declaration=kept, version=1, created_at=now, changed_at=now
        )
    )
    db.flush()
    changes = {name: (None, value) for name, value in kept.items()}
    service.record(db, "application-added", client=client.id, changes=changes)
    return "" if client.device else add_secret(service, db, client.id)


def add_secret(service: Service, db: Session, name: str) -> str:
    secret = new_secret()
    db.add(
        ApplicationSecret(
            application_id=name, digest=digest(secret), created_at=service.now()
        )
    )
    return secret


def change(
    service: Service, db: Session, row: Application, declaration: Mapping[str, Any]
) -> bool:
    """Whether something was changed. What the application lost is taken from everybody."""
    before = read_declaration({**row.declaration, "id": row.id})
    after = read(service, declaration)
    if after.id != row.id or kind_of(after) != kind_of(before):
        raise Refusal("An application keeps its identifier and its kind.")
    check_called(db, service, after)
    if after.name != before.name:
        check_name(db, service, after)
    kept = {name: value for name, value in declaration.items() if name != "id"}
    changes = {
        name: (row.declaration.get(name), kept.get(name))
        for name in sorted({*row.declaration, *kept})
        if row.declaration.get(name) != kept.get(name)
    }
    if not changes:
        return False
    take_away(db, before, after)
    lost = dict(before.service_scopes).keys() - dict(after.service_scopes).keys()
    ask_no_more(service, db, {f"{row.id}:{one}" for one in lost})
    row.declaration = kept
    touch(service, row)
    service.record(db, "application-changed", client=row.id, changes=changes)
    return True


def kind_of(client: Client) -> str:
    return kind(client.device, client.redirect_uris)


def kind(device: object, addresses: object) -> str:
    if device:
        return "device"
    return "web" if addresses else "service"


def without(
    db: Session,
    column: InstrumentedAttribute[list[str]],
    gone: Iterable[str],
    *where: ColumnElement[bool],
) -> None:
    """Takes names out of a list that many lines have."""
    for name in gone:
        query = update(column.class_).where(literal(name) == any_(column), *where)
        db.execute(
            query.values({column: func.array_remove(column, name)}),
            execution_options={"synchronize_session": False},
        )


def roles_declared(service: Service, db: Session, name: str) -> frozenset[str]:
    """The roles of an application now, and until the end of the transaction: none is given
    while it is being removed."""
    if name in declared(service):
        return declared(service)[name].roles
    query = select(Application).where(Application.id == name).with_for_update(read=True)
    row = db.scalar(query.execution_options(populate_existing=True))
    return frozenset(row.declaration.get("roles", [])) if row else frozenset()


def new_origins(before: Client, after: Client) -> set[str]:
    return {origin(uri) for uri in after.redirect_uris} - {
        origin(uri) for uri in before.redirect_uris
    }


def take_away(db: Session, before: Client, after: Client) -> None:
    """What is not declared any more is gone for good: declared again, it gives nothing back
    to who had it."""
    name = before.id
    roles = before.roles - after.roles
    if roles:
        given = delete(GroupRole).where(
            GroupRole.client_id == name, GroupRole.role.in_(roles)
        )
        db.execute(given)
        without(db, PersonalToken.roles, roles, PersonalToken.audience == name)
    rights = before.token_scopes - after.token_scopes
    without(db, PersonalToken.scopes, rights, PersonalToken.audience == name)
    if before.personal_tokens and not after.personal_tokens:
        db.execute(delete(PersonalToken).where(PersonalToken.audience == name))
    lost = set(before.audiences) - set(after.audiences)
    without(db, Consent.audiences, lost, Consent.client_id == name)
    without(db, Grant.audiences, lost, Grant.client_id == name)
    # It asks again for what it lost, once it can again: nothing is given back by itself.
    scopes = before.scopes - after.scopes
    without(db, Consent.scopes, scopes, Consent.client_id == name)
    without(db, Grant.scopes, scopes, Grant.client_id == name)
    changed = set(before.service_scopes) - set(after.service_scopes)
    # People accepted other words. What they gave with them goes on until it is removed.
    without(db, Consent.scopes, [f"{name}:{one}" for one, _ in changed])
    gone = dict(before.service_scopes).keys() - dict(after.service_scopes).keys()
    without(db, Grant.scopes, [f"{name}:{one}" for one in gone])
    if new_origins(before, after):
        # People accepted to go back to somewhere else.
        db.execute(delete(Consent).where(Consent.client_id == name))


def ask_no_more(service: Service, db: Session, scopes: set[str]) -> None:
    """Takes scopes that are gone out of what the other applications may ask for."""
    if not scopes:
        return
    for other in db.scalars(select(Application).order_by(Application.id)).all():
        asked = other.declaration.get("scopes", [])
        if left := [one for one in asked if one not in scopes]:
            write(service, db, other, {"scopes": left})


def write(
    service: Service, db: Session, row: Application, values: Mapping[str, Any]
) -> None:
    """A part of a declaration, changed by a change of another application."""
    changes = {
        name: (row.declaration.get(name), value)
        for name, value in values.items()
        if value != row.declaration.get(name)
    }
    if changes:
        kept = {**row.declaration, **values}
        row.declaration = {name: value for name, value in kept.items() if value}
        touch(service, row)
        service.record(db, "application-changed", client=row.id, changes=changes)


def replace_secret(
    service: Service, db: Session, row: Application, overlap: str
) -> str:
    """The new secret. The one of before still works for a while, or not at all."""
    if row.declaration.get("device"):
        raise Refusal("A device has no secret.")
    if overlap not in OVERLAPS:
        raise Refusal("Choose for how long the previous secret still works.")
    end_secrets(db, row.id, previous_only=True)
    ends_at = service.now() + OVERLAPS[overlap]
    if OVERLAPS[overlap]:
        mine = ApplicationSecret.application_id == row.id
        db.execute(update(ApplicationSecret).where(mine).values(ends_at=ends_at))
    else:
        end_secrets(db, row.id)
    secret = add_secret(service, db, row.id)
    touch(service, row)
    service.record(
        db, "secret-replaced", client=row.id, detail=f"the previous one: {overlap} h"
    )
    return secret


def end_secrets(db: Session, name: str, previous_only: bool = False) -> int:
    query = delete(ApplicationSecret).where(ApplicationSecret.application_id == name)
    if previous_only:
        query = query.where(ApplicationSecret.ends_at.is_not(None))
    return len(db.scalars(query.returning(ApplicationSecret.id)).all())


def end_previous_secret(service: Service, db: Session, row: Application) -> None:
    if end_secrets(db, row.id, previous_only=True):
        touch(service, row)
        service.record(db, "secret-ended", client=row.id)


def end_what_it_has(db: Session, name: str) -> None:
    """Every code and token of an application, from everybody.

    The sessions are locked first, in one order, as by everything that ends what they gave.
    """
    given = select(Grant.sign_in_id).where(Grant.client_id == name)
    query = select(SignIn).where(SignIn.id.in_(given)).order_by(SignIn.id)
    for sign_in in db.scalars(query.with_for_update()).all():
        if sign_in.device:
            # The session of a device is only for it.
            db.delete(sign_in)
    db.flush()
    db.execute(delete(DeviceRequest).where(DeviceRequest.client_id == name))
    db.execute(delete(Grant).where(Grant.client_id == name))
    db.execute(delete(SignedInto).where(SignedInto.client_id == name))
    db.execute(delete(LogoutNotice).where(LogoutNotice.client_id == name))


def disable(service: Service, db: Session, row: Application) -> None:
    if row.disabled_at is None:
        row.disabled_at = service.now()
        end_what_it_has(db, row.id)
        touch(service, row)
        service.record(db, "application-disabled", client=row.id)


def enable(service: Service, db: Session, row: Application) -> None:
    if row.disabled_at is not None:
        row.disabled_at = None
        # What a process gave before it read that the application was disabled.
        end_what_it_has(db, row.id)
        touch(service, row)
        service.record(db, "application-enabled", client=row.id)


def check_disabled(service: Service, row: Application) -> None:
    if row.disabled_at is None or service.now() < row.disabled_at + SETTLED:
        raise Refusal("Disable it first, then wait for a minute.")


def remove(service: Service, db: Session, row: Application) -> None:
    check_disabled(service, row)
    forget(db, row.id)
    for other in db.scalars(select(Application).order_by(Application.id)).all():
        called = other.declaration.get("audiences", [])
        if row.id in called:
            scopes = other.declaration.get("scopes", [])
            left = {
                "audiences": [name for name in called if name != row.id],
                "scopes": [one for one in scopes if not one.startswith(f"{row.id}:")],
            }
            write(service, db, other, left)
    before = {name: (value, None) for name, value in row.declaration.items()}
    service.record(db, "application-removed", client=row.id, changes=before)
    db.delete(row)


def forget(db: Session, name: str) -> None:
    """Everything that this name gives or has, so that another application can take it."""
    end_what_it_has(db, name)
    db.execute(delete(Consent).where(Consent.client_id == name))
    db.execute(delete(GroupRole).where(GroupRole.client_id == name))
    db.execute(delete(PersonalToken).where(PersonalToken.audience == name))
    without(db, Consent.audiences, [name])
    without(db, Grant.audiences, [name])
    prefix = f"{name}:%"
    for column in (Consent.scopes, Grant.scopes):
        each = select(func.unnest(column).label("scope")).distinct().subquery()
        found = select(each.c.scope).where(each.c.scope.like(prefix))
        without(db, column, db.scalars(found).all())


def names(items: Iterable[str]) -> str:
    return ", ".join(sorted(items))


def people_with(db: Session, name: str, role: str) -> tuple[list[str], int]:
    """The groups that give a role, and how many people have it by them."""
    gives = select(GroupRole.group_id).where(
        GroupRole.client_id == name, GroupRole.role == role
    )
    groups = select(Group.name).where(Group.id.in_(gives)).order_by(Group.name)
    people = select(func.count(Membership.account_id.distinct()))
    people = people.where(Membership.group_id.in_(gives))
    return list(db.scalars(groups)), db.scalar(people) or 0


def tokens_with(db: Session, name: str, *where: ColumnElement[bool]) -> int:
    query = select(func.count()).select_from(PersonalToken)
    return db.scalar(query.where(PersonalToken.audience == name, *where)) or 0


def what_breaks(db: Session, before: Client, after: Client) -> list[str]:
    """Said to the administrator before the change is made."""
    said, name = [], before.id
    for role in sorted(before.roles - after.roles):
        groups, people = people_with(db, name, role)
        by = f"by the groups {names(groups)}" if groups else "by no group"
        said.append(
            f"The role {role} is removed. It is given {by}, to "
            f"{people} {'person' if people == 1 else 'people'}, who lose it at once."
        )
    for right in sorted(before.token_scopes - after.token_scopes):
        found = tokens_with(db, name, literal(right) == any_(PersonalToken.scopes))
        said.append(
            f"The right {right} is taken from the personal tokens: {found} have it."
        )
    if before.personal_tokens and not after.personal_tokens:
        said.append(f"The personal tokens for it are removed: {tokens_with(db, name)}.")
    asked, offered = dict(before.service_scopes), dict(after.service_scopes)
    for scope in sorted(asked):
        accepted = select(func.count()).select_from(Consent)
        accepted = accepted.where(literal(f"{name}:{scope}") == any_(Consent.scopes))
        people = db.scalar(accepted) or 0
        if scope not in offered:
            said.append(
                f"The scope {scope} is removed. {people} people accepted it. The "
                "applications that have it lose it at once, and cannot ask for it any more."
            )
        elif offered[scope] != asked[scope]:
            said.append(
                f"The scope {scope} has other words: the {people} people who accepted it "
                "are asked again, at their next sign-in."
            )
    if gone := set(before.audiences) - set(after.audiences):
        said.append(f"It cannot call {names(gone)} any more, within 5 minutes.")
    if new := set(after.audiences) - set(before.audiences):
        said.append(
            f"To call {names(new)}, it needs a new sign-in of each person"
            + (", who is not asked." if after.first_party else ", who is asked again.")
        )
    if gone := set(before.redirect_uris - after.redirect_uris):
        said.append(f"Nobody can sign in with the address {names(gone)} any more.")
    if new_origins(before, after) and not after.first_party:
        said.append("People are asked again: it sends them to another address.")
    if gone := set(before.scopes - after.scopes):
        said.append(f"It loses these scopes at once: {names(gone)}.")
    if (new := set(after.scopes - before.scopes)) and not after.first_party:
        said.append(f"People are asked when it wants these scopes: {names(new)}.")
    if after.first_party and not before.first_party:
        said.append("Nobody is asked any more before it knows who they are.")
    if before.second_factor and not after.second_factor:
        said.append("A password alone is enough to use it.")
    if before.first_party and not after.first_party:
        said.append(
            "People are asked, at their next sign-in, whether it may know them."
        )
    if after.second_factor and not before.second_factor:
        said.append("Who has no second factor must add one, and signs in again.")
    if before.backchannel_logout_uri and not after.backchannel_logout_uri:
        said.append("It is not told any more when a session ends.")
    return said


def what_ends(
    service: Service, db: Session, client: Client, removed: bool
) -> list[str]:
    """Said before an application is disabled, or removed."""
    grants = select(func.count(SignIn.account_id.distinct()))
    grants = grants.join(Grant, Grant.sign_in_id == SignIn.id)
    people = db.scalar(grants.where(Grant.client_id == client.id)) or 0
    said = [
        f"{people} {'person uses' if people == 1 else 'people use'} it now. Its tokens stop, "
        "and it is not told."
    ]
    calling = [
        one.name
        for one in service.settings.clients.values()
        if client.id in one.audiences
    ]
    if calling:
        said.append(f"It does not answer any more to {names(calling)}.")
    if removed:
        given = select(func.count()).select_from(GroupRole)
        roles = db.scalar(given.where(GroupRole.client_id == client.id)) or 0
        said.append(
            f"What was given for it is removed for good: {roles} roles of groups, "
            f"{tokens_with(db, client.id)} personal tokens, and what people accepted."
        )
        named = [
            one.id for one in declared(service).values() if client.id in one.audiences
        ]
        if named:
            said.append(
                f"The settings still name it, for {names(named)}: change them too."
            )
    return said
