# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The pages where an administrator adds, changes and removes applications."""

from collections.abc import Mapping
from typing import Any

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from vps_auth import changes
from vps_auth.console import access
from vps_auth.console.access import Con, Console
from vps_auth.models import Application, ApplicationSecret
from vps_auth.protocol.clients import IDENTIFIER, SCOPES, Client
from vps_auth.service import Refusal
from vps_auth.settings import CLIENT_SETTINGS, CONSOLE, read_declaration

router = APIRouter()
BLANK = dict.fromkeys(CLIENT_SETTINGS, "")
access.FORMS |= {"/new-application", "/applications/{name}/change"}

KINDS = {
    "web": "A web application that people sign in to",
    "service": "A service that only receives tokens",
    "device": "A program on the computer of a person",
}
# What each kind may declare: the names of the fields, by how they are written.
LINES = {
    "web": ("redirect_uris", "post_logout_redirect_uris", "roles"),
    "service": ("roles", "token_scopes"),
    "device": ("roles",),
}
CHOICES = {
    "web": ("first_party", "second_factor"),
    "service": ("second_factor", "personal_tokens"),
    "device": ("second_factor",),
}


def read(kind: str, form: Mapping[str, str]) -> dict[str, Any]:
    """The form as a declaration of the settings, with nothing that is empty."""
    found: dict[str, Any] = {"name": form.get("name", "").strip()}
    for name in LINES[kind]:
        lines = [line.strip() for line in form.get(name, "").splitlines()]
        found[name] = list(dict.fromkeys(line for line in lines if line))
    for name in CHOICES[kind]:
        found[name] = form.get(name) == "yes"
    if kind == "web":
        found["backchannel_logout_uri"] = form.get("backchannel_logout_uri", "").strip()
    if kind == "device":
        found["device"] = True
    if kind != "service":
        found["audiences"] = chosen(form, "audience.")
        # openid is what a sign-in is. The scopes of a service go with it.
        scopes = [
            scope
            for scope in chosen(form, "scope.")
            if ":" not in scope or scope.partition(":")[0] in found["audiences"]
        ]
        found["scopes"] = [SCOPES[0], *scopes]
    if kind == "service":
        found["service_scopes"] = read_words(form.get("service_scopes", ""))
    return {name: value for name, value in found.items() if value}


def read_words(text: str) -> dict[str, str]:
    """One scope on each line: its name, then what people read."""
    found: dict[str, str] = {}
    for line in filter(None, map(str.strip, text.splitlines())):
        name, _, words = line.partition(":")
        if name.strip() in found:
            raise HTTPException(400, f"The scope {name.strip()} is there twice.")
        found[name.strip()] = words.strip()
    return found


def chosen(form: Mapping[str, str], prefix: str) -> list[str]:
    return sorted(
        name.removeprefix(prefix)
        for name, value in form.items()
        if name.startswith(prefix) and value == "yes"
    )


def written(row: Application) -> Client:
    return read_declaration({**row.declaration, "id": row.id})


def named(row: Application) -> str:
    return f"{row.declaration['name']} ({row.id})"


def look(db: Session, name: str) -> Application:
    row = db.get(Application, name) if IDENTIFIER.fullmatch(name) else None
    if row is None:
        raise HTTPException(404, "There is no such application.")
    return row


def services(console: Console, db: Session, but: str = "") -> list[changes.Called]:
    known = changes.callable_ones(db, console.ctx.service)
    return [one for id, one in sorted(known.items()) if id != but]


@router.get("/applications")
def show_all(console: Con) -> Response:
    declared = changes.declared(console.ctx.service)
    with console.reading() as db:
        rows = db.scalars(select(Application).order_by(Application.id)).all()
        added = [
            (row, changes.kind(told.get("device"), told.get("redirect_uris")))
            for row in rows
            for told in [row.declaration]
        ]
    settings = [
        (client, changes.kind_of(client))
        for name, client in sorted(declared.items())
        if name != CONSOLE
    ]
    return console.page(
        "applications.html",
        added=added,
        declared=settings,
        kinds=KINDS,
        both={row.id for row in rows} & set(declared),
    )


@router.get("/new-application")
def show_new(console: Con) -> Response:
    kind = console.ctx.request.query_params.get("kind", "")
    if kind not in KINDS:
        return console.page("new-application.html", kinds=KINDS)
    with console.reading() as db:
        return show_form(console, db, kind, {"scopes": list(SCOPES)})


def show_form(
    console: Console,
    db: Session,
    kind: str,
    values: Mapping[str, Any],
    row: Application | None = None,
    name: str = "",
    error: str = "",
) -> Response:
    return console.page(
        "application-form.html",
        400 if error else 200,
        kind=kind,
        kinds=KINDS,
        values={**BLANK, **values},
        words=[f"{k}: {v}" for k, v in values.get("service_scopes", {}).items()],
        row=row,
        name=name,
        error=error,
        services=services(console, db, row.id if row else ""),
        domains=console.ctx.service.settings.own_domains,
        lines=LINES[kind],
        choices=CHOICES[kind],
    )


@router.post("/applications")
def add(console: Con) -> Response:
    kind, name = console.form.get("kind", ""), console.form.get("id", "").strip()
    if kind not in KINDS:
        raise HTTPException(400, "Choose what this application is.")
    declaration = read(kind, console.form)
    try:
        with console.changing() as (service, db):
            if kind == "web" and "redirect_uris" not in declaration:
                raise Refusal("A web application needs an address to come back to.")
            secret = changes.add(service, db, {**declaration, "id": name})
            told = f"The application {declaration['name']} ({name}) was added."
            console.tell(db, told)
    except Refusal as error:
        with console.reading() as db:
            return show_form(
                console, db, kind, declaration, name=name, error=str(error)
            )
    console.refresh()
    return console.page("secret.html", name=name, secret=secret, added=True)


@router.get("/applications/{name}")
def show(console: Con, name: str) -> Response:
    declared = changes.declared(console.ctx.service)
    with console.reading() as db:
        if name in declared and name != CONSOLE:
            client, row, secrets = declared[name], None, []
        else:
            row = look(db, name)
            client = written(row)
            mine = select(ApplicationSecret).where(
                ApplicationSecret.application_id == name
            )
            now = console.ctx.service.now()
            secrets = [
                one
                for one in db.scalars(mine.order_by(ApplicationSecret.created_at))
                if one.ends_at is None or one.ends_at > now
            ]
    return console.page(
        "application.html",
        client=client,
        row=row,
        kind=KINDS[changes.kind_of(client)],
        previous=next((one for one in secrets if one.ends_at), None),
        overlaps=changes.OVERLAPS,
    )


@router.get("/applications/{name}/change")
def show_change(console: Con, name: str) -> Response:
    with console.reading() as db:
        row = look(db, name)
        kind = changes.kind_of(written(row))
        return show_form(console, db, kind, row.declaration, row)


@router.post("/applications/{name}/change")
def change(console: Con, name: str) -> Response:
    with console.reading() as db:
        kind = changes.kind_of(written(look(db, name)))
    declaration = read(kind, console.form)
    try:
        with console.changing() as (service, db):
            row = changes.find(db, name, console.version)
            after = changes.read(service, {**declaration, "id": name})
            said = changes.what_breaks(db, written(row), after)
            if not console.accepts(said):
                return console.confirm(
                    f"Change {row.declaration['name']}?", said, f"/applications/{name}"
                )
            before = row.declaration
            if changes.change(service, db, row, {**declaration, "id": name}):
                changed = sorted(
                    key
                    for key in {*before, *declaration}
                    if before.get(key) != declaration.get(key)
                )
                told = f"changed: {', '.join(changed)}."
                console.tell(db, f"The application {named(row)} was {told}")
    except changes.Stale:
        raise
    except Refusal as error:
        with console.reading() as db:
            row = look(db, name)
            return show_form(console, db, kind, declaration, row, error=str(error))
    console.refresh()
    return console.done(f"/applications/{name}")


@router.post("/applications/{name}/secret")
def replace_secret(console: Con, name: str) -> Response:
    overlap = console.form.get("overlap", "")
    with console.changing() as (service, db):
        row = changes.find(db, name, console.version)
        said = [
            "Everything that uses the current secret stops at once."
            if overlap == "0"
            else f"The current secret stops in {overlap} h. One that was replaced before "
            "stops now."
        ]
        if not console.accepts(said):
            title = f"Replace the secret of {row.declaration['name']}?"
            return console.confirm(title, said, f"/applications/{name}")
        secret = changes.replace_secret(service, db, row, overlap)
        console.tell(db, f"The secret of the application {named(row)} was replaced.")
    console.refresh()
    return console.page("secret.html", name=name, secret=secret, added=False)


@router.post("/applications/{name}/previous-secret")
def end_previous_secret(console: Con, name: str) -> Response:
    with console.changing() as (service, db):
        row = changes.find(db, name, console.version)
        changes.end_previous_secret(service, db, row)
        told = f"The previous secret of the application {named(row)} was ended."
        console.tell(db, told)
    console.refresh()
    return console.done(f"/applications/{name}")


@router.post("/applications/{name}/disable")
def disable(console: Con, name: str) -> Response:
    with console.changing() as (service, db):
        row = changes.find(db, name, console.version)
        said = changes.what_ends(service, db, written(row), removed=False)
        if not console.accepts(said):
            title = f"Disable {row.declaration['name']}?"
            return console.confirm(title, said, f"/applications/{name}")
        changes.disable(service, db, row)
        console.tell(db, f"The application {named(row)} was disabled.")
    console.refresh()
    return console.done(f"/applications/{name}")


@router.post("/applications/{name}/enable")
def enable(console: Con, name: str) -> Response:
    with console.changing() as (service, db):
        row = changes.find(db, name, console.version)
        changes.enable(service, db, row)
        console.tell(db, f"The application {named(row)} was enabled again.")
    console.refresh()
    return console.done(f"/applications/{name}")


@router.post("/applications/{name}/remove")
def remove(console: Con, name: str) -> Response:
    with console.changing() as (service, db):
        row = changes.find(db, name, console.version)
        changes.check_disabled(service, row)
        said = changes.what_ends(service, db, written(row), removed=True)
        if not console.accepts(said):
            title = f"Remove {row.declaration['name']}?"
            return console.confirm(title, said, f"/applications/{name}")
        console.tell(db, f"The application {named(row)} was removed.")
        changes.remove(service, db, row)
    console.refresh()
    return console.done("/applications")
