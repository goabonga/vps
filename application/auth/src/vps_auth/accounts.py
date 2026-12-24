# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The accounts: links by email, passwords and second factors."""

import json
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from vps_auth.groups import groups_of
from vps_auth.models import (
    Account,
    Attempt,
    Consent,
    Event,
    Link,
    Passkey,
    PersonalToken,
    RecoveryCode,
    SignIn,
)
from vps_auth.protocol.clients import digest
from vps_auth.service import (
    EVENTS,
    SECOND_FACTOR,
    SECOND_FACTOR_DAY,
    SIGN_IN_ACCOUNT,
    SIGN_IN_ADDRESS,
    SIGN_IN_BROWSER,
    SIGN_IN_PAIR,
    Service,
    logger,
    new_secret,
)
from vps_auth.sign_ins import end_all
from vps_auth.totp import matching_step

ATTEMPT_LASTS = timedelta(minutes=10)
LINK_LASTS = timedelta(minutes=30)
INVITATION_LASTS = timedelta(days=1)
RECOVERY_CODES = 10
# How long a recovery takes back what somebody else may have added: the emails that warn say
# it. A second factor only protects from who reads the emails once it is older than that.
REGRET = timedelta(days=3)

SIGN_UP, INVITATION, FIRST = "sign-up", "invitation", "administrator"
RECOVERY, NEW_EMAIL = "recovery", "email"
# What an attempt can finish.
SECOND, PASSKEY = "second-factor", "passkey"
ADD_PASSKEY, ADD_TOTP = "add-passkey", "add-totp"

EMAIL = re.compile(
    r"[a-z0-9_%+'-]+(\.[a-z0-9_%+'-]+)*(?<!.{65})"
    r"@(?=.{4,190}\Z)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]"
)


def read_email(text: str) -> str | None:
    """The address as it is kept. ASCII only: two that look the same are the same.

    Nor what RFC 2047 encodes ("=?utf-8?q?..."): the server of emails would read another one.
    """
    address = text.strip().lower()
    return address if EMAIL.fullmatch(address) else None


@dataclass(frozen=True)
class Checked:
    """The password was right when it was checked: it may have changed since."""

    account: uuid.UUID
    password: str


def lock_account(db: Session, account: uuid.UUID) -> Account | None:
    """The account as it is now. Until the end of the transaction, nobody else changes it."""
    # A session that opens meanwhile only needs the account to stay: it does not wait.
    query = select(Account).where(Account.id == account)
    query = query.with_for_update(key_share=True)
    return db.scalar(query.execution_options(populate_existing=True))


def still_right(db: Session, checked: Checked) -> Account | None:
    """The account, unless its password changed while it was being checked.

    Else who knows the old one could open a session just after the change ended them all.
    """
    account = lock_account(db, checked.account)
    if account is None or account.disabled_at is not None:
        return None
    return account if account.password == checked.password else None


def check_password(
    service: Service, email: str, password: str, address: str, browser: str | None
) -> Checked | None:
    """The account of this address and password.

    browser is the identifier of one where this address signed in before, if it is one.

    An unknown address, a wrong password and a disabled account give the same answer, in the
    same time.
    """
    service.throttle(SIGN_IN_ADDRESS, address)
    service.throttle(SIGN_IN_PAIR, address, email)
    if browser:
        service.throttle(SIGN_IN_BROWSER, browser, email)
    else:
        service.throttle(SIGN_IN_ACCOUNT, email)
    with service.sessions() as db:
        account = db.scalar(select(Account).where(Account.email == email))
    # No connection is held while the password is checked: that takes time.
    right = service.passwords.matches(password, account.password if account else None)
    if account is None or not right or account.disabled_at is not None:
        with service.sessions.begin() as db:
            service.record(
                db, "sign-in-refused", account.id if account else None, address=address
            )
        return None
    known = account.password
    if service.passwords.outdated(known):
        renewed = service.passwords.hash(password)
        with service.sessions.begin() as db:
            if still_right(db, Checked(account.id, known)):
                db.get_one(Account, account.id).password = known = renewed
    service.forget(SIGN_IN_PAIR, address, email)
    return Checked(account.id, known)


def has_second_factor(db: Session, account: Account) -> bool:
    count = select(func.count()).where(Passkey.account_id == account.id)
    return account.totp is not None or bool(db.scalar(count))


def begin_attempt(
    service: Service,
    db: Session,
    purpose: str,
    account: uuid.UUID | None = None,
    challenge: bytes | None = None,
) -> str:
    """Remembers what is not finished. Its token goes in a cookie."""
    token = new_secret()
    db.add(
        Attempt(
            digest=digest(token),
            purpose=purpose,
            account_id=account,
            challenge=challenge,
            expires_at=service.now() + ATTEMPT_LASTS,
        )
    )
    return token


def find_attempt(
    service: Service, db: Session, token: str | None, purpose: str
) -> Attempt | None:
    attempt = db.get(Attempt, digest(token)) if token else None
    if attempt is None or attempt.purpose != purpose:
        return None
    return attempt if service.now() < attempt.expires_at else None


def take_attempt(
    service: Service, db: Session, token: str | None, purpose: str
) -> Attempt | None:
    """The attempt, for one request only: a challenge is never accepted twice."""
    if not token:
        return None
    query = (
        delete(Attempt)
        .where(Attempt.digest == digest(token), Attempt.purpose == purpose)
        .returning(Attempt)
    )
    attempt = db.scalar(query)
    return attempt if attempt and service.now() < attempt.expires_at else None


def use_second_factor(
    service: Service, db: Session, account: Account, typed: str
) -> str | None:
    """What the code was: "authenticator" or "recovery-code". Each one works once."""
    if account.totp is not None:
        secret = service.settings.vault.open(account.totp, f"totp {account.id}")
        step = matching_step(secret, typed, service.clock())
        # The condition is in the update: one of two requests at the same time gets it.
        if step is not None and db.scalar(
            update(Account)
            .where(Account.id == account.id, Account.totp_step < step)
            .values(totp_step=step)
            .returning(Account.id)
        ):
            return "authenticator"
    code = re.sub(r"[\s-]", "", typed).upper()
    macs = service.settings.vault.all_macs(f"{account.id} {code}")
    used = (
        delete(RecoveryCode)
        .where(RecoveryCode.account_id == account.id, RecoveryCode.mac.in_(macs))
        .returning(RecoveryCode.mac)
    )
    if db.scalar(used):
        service.record(db, "recovery-code-used", account.id)
        return "recovery-code"
    return None


def check_second_factor(
    service: Service, account_id: uuid.UUID, typed: str, address: str
) -> str | None:
    """What the code was, if it was right. Counted for the account, wherever it comes from: the password is known already."""
    service.throttle(SECOND_FACTOR, str(account_id))
    service.throttle(SECOND_FACTOR_DAY, str(account_id))
    with service.sessions.begin() as db:
        account = db.get(Account, account_id)
        if account is None or account.disabled_at is not None:
            return None
        accepted = use_second_factor(service, db, account, typed)
        if not accepted:
            service.record(db, "second-factor-refused", account_id, address=address)
    if accepted:
        service.forget(SECOND_FACTOR, str(account_id))
    return accepted


def new_recovery_codes(service: Service, db: Session, account: Account) -> list[str]:
    """Replaces the ones that were left. Shown once, 50 random bits each."""
    letters = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    codes = [
        "".join(secrets.choice(letters) for _ in range(10))
        for _ in range(RECOVERY_CODES)
    ]
    db.execute(delete(RecoveryCode).where(RecoveryCode.account_id == account.id))
    vault = service.settings.vault
    db.add_all(
        RecoveryCode(account_id=account.id, mac=vault.mac(f"{account.id} {code}"))
        for code in codes
    )
    service.record(db, "recovery-codes-made", account.id)
    return [f"{code[:5]}-{code[5:]}" for code in codes]


def new_link(
    service: Service,
    db: Session,
    purpose: str,
    email: str,
    account: uuid.UUID | None = None,
    lasts: timedelta = LINK_LASTS,
) -> str:
    """The address of a new link. The previous ones for the same thing stop working."""
    db.execute(delete(Link).where(Link.purpose == purpose, Link.email == email))
    token = new_secret()
    db.add(
        Link(
            digest=digest(token),
            purpose=purpose,
            email=email,
            account_id=account,
            expires_at=service.now() + lasts,
        )
    )
    return f"{service.settings.issuer}/link?token={token}"


def usable(service: Service, link: Link | None) -> bool:
    if link is None or service.now() >= link.expires_at:
        return False
    # Closing the sign-up closes the links that are on their way. An invitation still works.
    return link.purpose != SIGN_UP or service.settings.sign_up_open


def find_link(service: Service, db: Session, token: str) -> Link | None:
    link = db.get(Link, digest(token))
    return link if usable(service, link) else None


def take_link(service: Service, db: Session, token: str) -> Link | None:
    """The link, for one request only."""
    query = delete(Link).where(Link.digest == digest(token)).returning(Link)
    link = db.scalar(query)
    return link if usable(service, link) else None


@dataclass(frozen=True)
class Message:
    to: str
    subject: str
    text: str


def send(service: Service, message: Message | None) -> None:
    """After what it tells is done: without an email, the audit log still has it."""
    if message is None or service.settings.mail is None:
        return
    try:
        service.settings.mail.send(message.to, message.subject, message.text)
    except Exception as error:
        # Neither the address nor the link is in the log.
        EVENTS.labels("mail-failed").inc()
        logger.error(json.dumps({"event": "mail-failed", "why": type(error).__name__}))


def sign_up_message(service: Service, email: str) -> Message:
    """The page says the same for an address that has an account: only its email tells."""
    name = service.settings.product_name
    with service.sessions.begin() as db:
        if db.scalar(select(Account.id).where(Account.email == email)):
            return Message(
                email,
                f"You already have an account at {name}",
                f"Somebody, probably you, asked to open an account at {name} with this\n"
                "address, which already has one. To sign in, or to choose a new password:\n\n"
                f"{service.settings.issuer}/sign-in\n\n"
                "If it was not you, there is nothing to do.\n",
            )
        link = new_link(service, db, SIGN_UP, email)
    return Message(
        email,
        f"Open your account at {name}",
        f"To open your account at {name}, choose a password on this page:\n\n{link}\n\n"
        "The link works once, for 30 minutes. If you did not ask for it, ignore it: no\n"
        "account is opened without it.\n",
    )


def recovery_message(service: Service, email: str) -> Message | None:
    """Nothing for an unknown address: the page does not say so."""
    name = service.settings.product_name
    with service.sessions.begin() as db:
        account = db.scalar(select(Account).where(Account.email == email))
        if account is None:
            account = formerly(service, db, email)
        if account is None or account.disabled_at is not None:
            return None
        link = new_link(service, db, RECOVERY, email, account.id)
        service.record(db, "recovery-asked", account.id)
    return Message(
        email,
        f"Choose a new password at {name}",
        f"To choose a new password at {name}:\n\n{link}\n\n"
        "The link works once, for 30 minutes. It ends every session, and takes back the\n"
        f"second factors that were added in the last {REGRET.days} days. An older one is asked at the\n"
        "next sign-in. If you did not ask for it, ignore it: nothing changed.\n",
    )


def formerly(service: Service, db: Session, email: str) -> Account | None:
    """The account that just left this address: perhaps its owner did not want it."""
    since = service.now() - REGRET
    query = select(Account).where(
        Account.former_email == email, Account.email_changed_at > since
    )
    return db.scalar(query.order_by(Account.email_changed_at.desc()).limit(1))


def change_address(service: Service, db: Session, account: Account, email: str) -> None:
    """Of several changes in a row, the address before the first one is the one to keep."""
    now = service.now()
    if account.email_changed_at is None or account.email_changed_at <= now - REGRET:
        account.former_email, account.email_changed_at = account.email, now
    account.email = email
    db.execute(delete(Link).where(Link.account_id == account.id))
    db.flush()


def recover(
    service: Service, db: Session, account: Account, email: str, known: str
) -> bool:
    """Gives the account back to who reads the emails of email.

    A second factor stays, but for the new ones: the owner was warned of them, and somebody
    else may have added them to keep the account.
    """
    if account.email != email:
        if formerly(service, db, email) is not account:
            return False
        account.email, account.former_email, account.email_changed_at = (
            email,
            None,
            None,
        )
    set_password(service, db, account, known)
    end_all(service, db, account.id)
    since = service.now() - REGRET
    if account.totp_added_at and account.totp_added_at > since:
        account.totp = account.totp_added_at = None
        service.record(db, "authenticator-removed", account.id)
    recent = delete(Passkey).where(
        Passkey.account_id == account.id, Passkey.created_at > since
    )
    for _ in db.scalars(recent.returning(Passkey.id)).all():
        service.record(db, "passkey-removed", account.id)
    db.flush()
    if not has_second_factor(db, account):
        db.execute(delete(RecoveryCode).where(RecoveryCode.account_id == account.id))
    return True


def at(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M UTC")


def new_email_message(service: Service, account: uuid.UUID, email: str) -> Message:
    name = service.settings.product_name
    with service.sessions.begin() as db:
        if db.scalar(select(Account.id).where(Account.email == email)):
            return Message(
                email,
                f"This address already has an account at {name}",
                f"Somebody asked to use this address for another account at {name}. An\n"
                "address has one account: nothing changed.\n",
            )
        link = new_link(service, db, NEW_EMAIL, email, account)
    return Message(
        email,
        f"Confirm your new address at {name}",
        f"To use this address for your account at {name}:\n\n{link}\n\n"
        "The link works once, for 30 minutes. If you did not ask for it, ignore it.\n",
    )


def notice(service: Service, email: str, what: str) -> Message:
    """Tells the person what happened, in case it was not them.

    No link in it opens or changes anything: whoever finds this email later gets nothing.
    """
    name = service.settings.product_name
    return Message(
        email,
        f"About your account at {name}",
        f"{what}\n\n"
        f"It was on {at(service.now())}. If it was you, there is nothing to do. If it was not,\n"
        f"choose a new password within {REGRET.days} days, with this address:\n\n"
        f"{service.settings.issuer}/recover\n\n"
        "It ends every session, and takes back the second factors and the change of address\n"
        f"of the last {REGRET.days} days.\n",
    )


def set_password(service: Service, db: Session, account: Account, known: str) -> None:
    """known is the hash. What was begun with the previous password stops there.

    The personal tokens go too: whoever had the previous password may have made some.
    """
    lock_account(db, account.id)
    account.password = known
    db.execute(delete(Attempt).where(Attempt.account_id == account.id))
    db.execute(delete(PersonalToken).where(PersonalToken.account_id == account.id))
    db.execute(delete(Link).where(Link.account_id == account.id))
    service.record(db, "password-changed", account.id)


def remove_second_factors(service: Service, db: Session, account: Account) -> None:
    account.totp = account.totp_added_at = None
    db.execute(delete(Passkey).where(Passkey.account_id == account.id))
    db.execute(delete(RecoveryCode).where(RecoveryCode.account_id == account.id))
    service.record(db, "second-factors-removed", account.id)


def remove(service: Service, db: Session, account: Account) -> None:
    """The account and everything about it, but for the lines of the audit log."""
    end_all(service, db, account.id)
    db.execute(delete(Link).where(Link.email == account.email))
    service.record(db, "account-removed", account.id)
    db.delete(account)


def export(db: Session, account: Account) -> dict[str, Any]:
    """Everything that is kept about a person, without the secrets."""

    def rows(model: Any, *names: str) -> list[dict[str, Any]]:
        found = db.scalars(select(model).where(model.account_id == account.id))
        return [
            {
                name: value.isoformat() if hasattr(value, "isoformat") else value
                for name in names
                for value in [getattr(row, name)]
            }
            for row in found
        ]

    return {
        "id": str(account.id),
        "email": account.email,
        "former_email": account.former_email,
        "administrator": account.administrator,
        "created_at": account.created_at.isoformat(),
        "groups": groups_of(db, account.id),
        "authenticator": account.totp is not None,
        "passkeys": rows(Passkey, "name", "created_at", "used_at"),
        "sessions": rows(SignIn, "created_at", "seen_at", "address", "browser"),
        "personal_tokens": rows(
            PersonalToken,
            *("name", "audience", "scopes", "roles"),
            *("created_at", "expires_at", "used_at"),
        ),
        "consents": rows(Consent, "client_id", "scopes", "given_at"),
        "events": rows(Event, "at", "kind", "client_id", "address", "detail"),
    }
