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

from sqlalchemy import select
from sqlalchemy.orm import Session

from vps_auth import accounts
from vps_auth.keyring import Keyring
from vps_auth.models import Account
from vps_auth.service import Service
from vps_auth.sign_ins import end_all

COMMANDS = {
    "invite": "prints a link that opens an account, once",
    "show": "tells about an account",
    "disable": "ends its sessions and refuses it",
    "enable": "accepts it again",
    "sign-out": "ends its sessions",
    "reset-factors": "removes its authenticator, its passkeys and its codes",
    "export": "prints everything that is kept about it",
    "delete": "removes it",
}


def read_arguments(arguments: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m vps_auth.admin")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in COMMANDS.items():
        command = commands.add_parser(name, help=text)
        command.add_argument("email")
        if name == "invite":
            command.add_argument("--administrator", action="store_true")
    commands.add_parser(
        "replace-keys", help="after a leak: every token signed before is refused"
    )
    return parser.parse_args(arguments)


def invite(service: Service, db: Session, email: str, administrator: bool) -> str:
    if db.scalar(select(Account.id).where(Account.email == email)):
        raise SystemExit("this address already has an account")
    purpose = accounts.FIRST if administrator else accounts.INVITATION
    service.record(db, "invited")
    lasts = accounts.INVITATION_LASTS
    return accounts.new_link(service, db, purpose, email, lasts=lasts)


def act(service: Service, db: Session, command: str, account: Account) -> str:
    if command == "export":
        service.record(db, "account-exported", account.id)
        return json.dumps(accounts.export(db, account), indent=2)
    if command == "show":
        content = accounts.export(db, account)
        content["disabled"] = account.disabled_at is not None
        content["sessions"] = len(content["sessions"])
        del content["events"], content["consents"]
        return json.dumps(content, indent=2)
    if command == "enable":
        account.disabled_at = None
        service.record(db, "account-enabled", account.id)
        return "done"
    if command == "delete":
        accounts.remove(service, db, account)
        return "done"
    if command == "disable":
        account.disabled_at = service.now()
        service.record(db, "account-disabled", account.id)
    elif command == "reset-factors":
        accounts.remove_second_factors(service, db, account)
    end_all(service, db, account.id)
    service.record(db, "sessions-ended", account.id)
    return "done"


def run(service: Service, arguments: Sequence[str]) -> str:
    options = read_arguments(arguments)
    with service.sessions.begin() as db:
        if options.command == "replace-keys":
            Keyring(service).replace(db)
            service.record(db, "keys-replaced")
            return "done: the service uses the new key within a minute"
        email = accounts.read_email(options.email)
        if email is None:
            raise SystemExit("this is not an email address")
        if options.command == "invite":
            return invite(service, db, email, options.administrator)
        account = db.scalar(select(Account).where(Account.email == email))
        if account is None:
            raise SystemExit("this address has no account")
        return act(service, db, options.command, account)


if __name__ == "__main__":
    print(run(Service.from_environment(os.environ), sys.argv[1:]))
