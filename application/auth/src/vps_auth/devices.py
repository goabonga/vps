# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The sign-in of a program that has no browser, such as a command line (RFC 8628).

The program shows a code. The person types it in their own browser, where they are signed in,
sees which program asks and from where, and accepts or refuses. The program asks again until it
knows. What is accepted is a session like the others: it is in the list of the account, and
ends with them.
"""

import re
import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vps_auth.grants import Refused, tokens
from vps_auth.models import Account, DeviceRequest, Grant, SignIn
from vps_auth.protocol.clients import Client, digest
from vps_auth.protocol.errors import ProtocolError
from vps_auth.protocol.tokens import Issuer
from vps_auth.service import Limit, Service, new_secret
from vps_auth.sign_ins import lock_grant

LASTS = timedelta(minutes=10)
INTERVAL = 5
# Consonants only, without the letters that look like others: no word appears, and what is
# read aloud is understood. 8 of 20 letters are 34 bits, for 10 minutes, and few tries.
LETTERS = "BCDFGHJKLMNPQRSTVWXZ"
CODE = re.compile(rf"[{LETTERS}]{{8}}")
QUARTER = timedelta(minutes=15)
START_ADDRESS = Limit("device start", 20, QUARTER)
TYPE_ACCOUNT = Limit("device code account", 10, QUARTER)
TYPE_ADDRESS = Limit("device code address", 30, QUARTER)
# Waiting at the same time: more of them would make a guess easier.
MOST_WAITING = 10_000

WAITING, ACCEPTED, REFUSED = "waiting", "accepted", "refused"


def read_code(typed: str) -> str | None:
    """The code as it is kept, however it was typed (RFC 8628, 6.1)."""
    code = re.sub(r"[\s-]", "", typed).upper()
    return code if CODE.fullmatch(code) else None


def shown(code: str) -> str:
    return f"{code[:4]}-{code[4:]}"


def code_mac(service: Service, code: str) -> str:
    """Too short for a plain hash: who reads the database would find the code."""
    return service.settings.vault.mac(f"device {code}")


def start(
    service: Service,
    db: Session,
    client: Client,
    scopes: tuple[str, ...],
    address: str,
) -> dict[str, Any]:
    """RFC 8628, 3.2."""
    now = service.now()
    waiting = select(func.count()).where(DeviceRequest.expires_at > now)
    if (db.scalar(waiting) or 0) >= MOST_WAITING:
        raise ProtocolError("temporarily_unavailable", "too many requests wait", 503)
    code, device_code = "".join(secrets.choice(LETTERS) for _ in range(8)), new_secret()
    db.add(
        DeviceRequest(
            digest=digest(device_code),
            code=code_mac(service, code),
            client_id=client.id,
            scopes=list(scopes),
            state=WAITING,
            address=address,
            created_at=now,
            expires_at=now + LASTS,
            interval=INTERVAL,
        )
    )
    # The code is unique: twice the same one is an error, and the program starts again.
    db.flush()
    page = f"{service.settings.issuer}/device"
    return {
        "device_code": device_code,
        "user_code": shown(code),
        "verification_uri": page,
        "verification_uri_complete": f"{page}?user_code={shown(code)}",
        "expires_in": int(LASTS.total_seconds()),
        "interval": INTERVAL,
    }


@dataclass(frozen=True)
class Asked:
    """What the person must see before they accept."""

    request: DeviceRequest
    client: Client


def find(service: Service, db: Session, code: str) -> Asked | None:
    """The request that waits behind a code. The caller has counted the try."""
    macs = service.settings.vault.all_macs(f"device {code}")
    query = select(DeviceRequest).where(DeviceRequest.code.in_(macs)).with_for_update()
    found = db.scalar(query)
    if found is None or found.state != WAITING or service.now() >= found.expires_at:
        return None
    client = service.settings.clients.get(found.client_id)
    return Asked(found, client) if client and client.device else None


def accept(
    service: Service, db: Session, asked: Asked, account: Account, sign_in: SignIn
) -> None:
    """Opens the session of the device. It is worth what the sign-in of the person is."""
    now, request = service.now(), asked.request
    opened = SignIn(
        account_id=account.id,
        # No browser has it: it opens no page.
        digest=digest(new_secret()),
        authenticated_at=sign_in.authenticated_at,
        methods=sign_in.methods,
        created_at=now,
        seen_at=now,
        address=request.address,
        browser=asked.client.name[:60],
        device=True,
    )
    db.add(opened)
    db.flush()
    grant = Grant(
        sign_in_id=opened.id,
        client_id=asked.client.id,
        scopes=request.scopes,
        created_at=now,
    )
    db.add(grant)
    db.flush()
    request.state, request.grant_id = ACCEPTED, grant.id
    service.record(db, "device-accepted", account.id, asked.client.id, request.address)


def refuse(service: Service, db: Session, asked: Asked, account: Account) -> None:
    asked.request.state = REFUSED
    service.record(
        db, "device-refused", account.id, asked.client.id, asked.request.address
    )


def use_device_code(
    service: Service,
    db: Session,
    client: Client,
    issuer: Issuer,
    parameters: dict[str, str],
) -> dict[str, Any]:
    """RFC 8628, 3.4 and 3.5. The errors that write something are Refused: they commit."""
    if not (given := parameters.get("device_code")):
        raise ProtocolError("invalid_request", "device_code is required")
    query = select(DeviceRequest).where(DeviceRequest.digest == digest(given))
    if (before := db.scalar(query)) and before.grant_id:
        # In the order of what ends a session: see lock_grant.
        lock_grant(db, before.grant_id)
    query = query.with_for_update().execution_options(populate_existing=True)
    request, now = db.scalar(query), service.now()
    if request is None or request.client_id != client.id:
        raise ProtocolError("invalid_grant", "the code is not valid")
    if now >= request.expires_at:
        raise ProtocolError("expired_token", "the code is over: start again")
    early = request.polled_at and now < request.polled_at + timedelta(
        seconds=request.interval
    )
    request.polled_at = now
    if early:
        # For this request and the next ones (3.5).
        request.interval += INTERVAL
        raise Refused(ProtocolError("slow_down", "wait longer between two requests"))
    if request.state == WAITING:
        raise Refused(ProtocolError("authorization_pending", "nobody answered yet"))
    # It works once, whatever the answer is.
    db.delete(request)
    grant = db.get(Grant, request.grant_id) if request.grant_id else None
    if request.state == REFUSED or grant is None:
        raise Refused(ProtocolError("access_denied", "the person refused, or left"))
    sign_in = db.get_one(SignIn, grant.sign_in_id)
    return tokens(service, db, client, issuer, grant, sign_in)
