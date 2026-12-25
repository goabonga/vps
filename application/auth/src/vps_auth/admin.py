# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The commands of who runs the service. Nothing here is reachable by the network.

python -m vps_auth.admin invite somebody@example.org --administrator
"""

import argparse
import json
import os
import sys
from collections.abc import Sequence
from dataclasses import replace

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from vps_auth import accounts, addresses, applications, groups, personal_tokens
from vps_auth.keyring import Keyring
from vps_auth.models import (
    Account,
    Attempt,
    Code,
    DeviceRequest,
    Grant,
    Link,
    PersonalToken,
    RefreshToken,
    SignIn,
)
from vps_auth.service import COMMAND, TURN_LASTS, Refusal, Service
from vps_auth.sign_ins import end_all

COMMANDS = {
    "invite": "prints a link that opens an account, once",
    "show": "tells about an account",
    "disable": "ends its sessions and refuses it",
    "enable": "accepts it again",
    "sign-out": "ends its sessions and removes its personal tokens",
    "reset-factors": "removes its authenticator, its passkeys and its codes",
    "forget-addresses": "ends the right of its former addresses to recover it",
    "export": "prints everything that is kept about it",
    "delete": "removes it",
}


# What each one needs after its name.
GROUP_COMMANDS = {
    "list": ("prints the groups, their roles and their members", ()),
    "create": ("makes a group", ("name",)),
    "delete": ("removes a group, with what it gave", ("name",)),
    "give": ("gives a role in an application", ("name", "application", "role")),
    "take": ("takes a role back", ("name", "application", "role")),
    "add": ("adds somebody", ("name", "email")),
    "remove": ("removes somebody", ("name", "email")),
}


def read_arguments(arguments: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m vps_auth.admin")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, tells in COMMANDS.items():
        command = commands.add_parser(name, help=tells)
        command.add_argument("email")
        if name == "invite":
            command.add_argument("--administrator", action="store_true")
    keys = commands.add_parser(
        "replace-keys", help="after a leak: every token signed before is refused"
    )
    keys.add_argument(
        "--end-everything",
        action="store_true",
        help="ends every session, token, link and request of everybody too",
    )
    group = commands.add_parser("group", help="changes the groups and their roles")
    actions = group.add_subparsers(dest="action", required=True)
    for name, (tells, needed) in GROUP_COMMANDS.items():
        action = actions.add_parser(name, help=tells)
        for argument in needed:
            action.add_argument(argument)
    return parser.parse_args(arguments)


def change_groups(service: Service, db: Session, options: argparse.Namespace) -> str:
    if options.action == "list":
        return json.dumps(groups.describe(db), indent=2)
    if options.action == "create":
        groups.create(service, db, options.name)
    elif options.action == "delete":
        groups.remove(service, db, options.name)
    elif options.action in {"give", "take"}:
        change = groups.give_role if options.action == "give" else groups.take_role
        change(service, db, options.name, options.application, options.role)
    else:
        account = find_account(db, options.email)
        move = groups.add_member if options.action == "add" else groups.remove_member
        move(service, db, options.name, account)
    return "done"


def find_account(db: Session, typed: str) -> Account:
    email = accounts.read_email(typed)
    if email is None:
        raise SystemExit("this is not an email address")
    account = addresses.account_of(db, email)
    if account is None:
        raise SystemExit("this address has no account")
    return account


def invite(service: Service, db: Session, email: str, administrator: bool) -> str:
    if addresses.account_of(db, email):
        raise SystemExit("this address already has an account")
    purpose = accounts.FIRST if administrator else accounts.INVITATION
    service.record(db, "invited")
    lasts = accounts.INVITATION_LASTS
    return accounts.new_link(service, db, purpose, email, lasts=lasts)


# What was given to somebody, or is on its way.
GIVEN = (SignIn, Grant, Code, RefreshToken, PersonalToken, DeviceRequest, Attempt, Link)


def end_everything(service: Service, db: Session) -> None:
    """All of it or nothing. The applications are told, as after any sign-out.

    The tables are locked first: a request that is being answered is either finished, and what
    it gave is removed, or it waits and finds nothing.
    """
    names = ", ".join(f'"{model.__tablename__}"' for model in (Account, *GIVEN))
    db.execute(text("SET LOCAL statement_timeout = '5min'"))
    db.execute(text(f"SET LOCAL lock_timeout = '{TURN_LASTS}'"))
    db.execute(text(f"LOCK TABLE {names} IN EXCLUSIVE MODE"))
    for account in db.scalars(select(SignIn.account_id).distinct()).all():
        end_all(service, db, account)
    for model in GIVEN[1:]:
        db.execute(delete(model))
    service.record(db, "everything-ended")


def act(service: Service, db: Session, command: str, account: Account) -> str:
    if command == "export":
        service.record(db, "account-exported", account.id)
        return json.dumps(accounts.export(db, account), indent=2)
    if command == "show":
        content = accounts.export(db, account)
        content["disabled"] = account.disabled_at is not None
        content["sessions"] = len(content["sessions"])
        del content["events"], content["actions"], content["consents"]
        return json.dumps(content, indent=2)
    if command == "enable":
        account.disabled_at = None
        service.record(db, "account-enabled", account.id)
        return "done"
    if command == "forget-addresses":
        addresses.forget(service, db, account)
        return "done"
    if command == "delete":
        accounts.remove(service, db, account)
        return "done"
    if command == "disable":
        account.disabled_at = service.now()
        personal_tokens.remove(service, db, account.id)
        service.record(db, "account-disabled", account.id)
    elif command == "reset-factors":
        accounts.remove_second_factors(service, db, account)
    elif command == "sign-out":
        personal_tokens.remove(service, db, account.id)
    end_all(service, db, account.id)
    service.record(db, "sessions-ended", account.id)
    return "done"


def run(service: Service, arguments: Sequence[str]) -> str:
    service = replace(service, actor=COMMAND)
    applications.refresh(service)
    try:
        return run_command(service, read_arguments(arguments))
    except Refusal as refusal:
        raise SystemExit(str(refusal)) from refusal


def run_command(service: Service, options: argparse.Namespace) -> str:
    messages = []
    with service.sessions.begin() as db:
        if options.command == "replace-keys":
            if options.end_everything:
                end_everything(service, db)
            Keyring(service).replace(db)
            service.record(db, "keys-replaced")
            if options.end_everything:
                return "done: nothing that was given before is accepted any more"
            return "done: the service uses the new key within a minute"
        if options.command == "group":
            return change_groups(service, db, options)
        if options.command == "invite":
            email = accounts.read_email(options.email)
            if email is None:
                raise SystemExit("this is not an email address")
            return invite(service, db, email, options.administrator)
        account = find_account(db, options.email)
        done = act(service, db, options.command, account)
        if options.command == "reset-factors":
            told = "Its second factors were removed by who administers the accounts."
            for email in addresses.emails(db, account):
                messages.append(accounts.notice(service, email, told))
    for message in messages:
        accounts.send(service, message)
    return done


if __name__ == "__main__":
    found = applications.with_applications(Service.from_environment(os.environ))
    print(run(found, sys.argv[1:]))
