# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The accounts: links by email, passwords and second factors."""

import json
import re
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from vps_auth import texts
from vps_auth.emails import Email
from vps_auth.groups import groups_of
from vps_auth.models import (
    Account,
    Attempt,
    Consent,
    Event,
    FormerAddress,
    Link,
    Passkey,
    PersonalToken,
    RecoveryCode,
    SignIn,
)
from vps_auth.protocol.clients import digest
from vps_auth.service import (
    ATTACKED_FACTOR,
    ATTACKED_PAIR,
    ATTACKED_SIGN_IN,
    EVENTS,
    MAIL_TO,
    SECOND_FACTOR,
    SECOND_FACTOR_AGAIN,
    SECOND_FACTOR_DAY,
    SIGN_IN_ACCOUNT,
    SIGN_IN_ADDRESS,
    SIGN_IN_BROWSER,
    SIGN_IN_PAIR,
    WARNED,
    Service,
    TooMany,
    logger,
    network_of,
    new_secret,
)
from vps_auth.sign_ins import end_all
from vps_auth.totp import matching_step
from vps_auth.vault import Unreadable
from vps_auth.watch import ACCOUNT_GUESSED, LIST_TRIED, PASSWORD_KNOWN, SIGN_INS

ATTEMPT_LASTS = timedelta(minutes=10)
# As long as the count of the emails: whoever asked for them, when no more is sent the last one
# still works.
LINK_LASTS = MAIL_TO.lasts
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
    service: Service,
    email: str,
    password: str,
    address: str,
    known_browser: Callable[[Account | None], str | None],
    proved: bool = False,
) -> Checked | None:
    """The account of this address and password.

    known_browser gives the identifier of the browser, if this account signed in with it before.

    proved: this browser signed in here before, to some account. Somebody else at the same
    address does not stop it.

    An unknown address, a wrong password and a disabled account give the same answer, in the
    same time.
    """
    late = False
    try:
        service.throttle_address(SIGN_IN_ADDRESS, address)
        service.throttle(SIGN_IN_PAIR, address, email)
    except TooMany:
        if not proved:
            raise
        late = True
    # Read after the first limits: a request that they refuse says nothing by its time.
    with service.sessions() as db:
        account = db.scalar(select(Account).where(Account.email == email))
    if browser := known_browser(account):
        service.throttle(SIGN_IN_BROWSER, browser, email)
    elif late:
        raise TooMany
    else:
        tighten(service, email, address)
        service.throttle(SIGN_IN_ACCOUNT, email)
    # No connection is held while the password is checked: that takes time.
    right = service.passwords.matches(password, account.password if account else None)
    if account is None or not right or account.disabled_at is not None:
        identifier = account.id if account else None
        with service.sessions.begin() as db:
            service.record(db, "sign-in-refused", identifier, address=address)
        if not browser:
            watch_guess(service, email, address, identifier)
        return None
    known = account.password
    if service.passwords.outdated(known):
        renewed = service.passwords.hash(password)
        with service.sessions.begin() as db:
            if still_right(db, Checked(account.id, known)):
                db.get_one(Account, account.id).password = known = renewed
    service.forget(SIGN_IN_PAIR, address, email)
    return Checked(account.id, known)


def tighten(service: Service, email: str, address: str) -> None:
    """Fewer tries for one address, while the passwords are attacked. The same for an address
    without an account: else this would say it."""
    network, attacked = network_of(address), service.watch.attacked
    if attacked(LIST_TRIED, network) or attacked(SIGN_INS):
        service.throttle_address(ATTACKED_SIGN_IN, address)
    if attacked(ACCOUNT_GUESSED, digest(email)):
        service.throttle(ATTACKED_PAIR, address, email)


def watch_guess(
    service: Service, email: str, address: str, account: uuid.UUID | None
) -> None:
    network, identifier = network_of(address), str(account) if account else None
    service.saw(ACCOUNT_GUESSED, digest(email), other=network, account=identifier)
    service.saw(LIST_TRIED, network, other=email, address=address)
    service.saw(SIGN_INS)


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
        try:
            secret = service.unseal(account.totp, "totp", account.id)
            step = matching_step(secret, typed, service.clock())
        except Unreadable:
            # The factor stays asked. A recovery code still answers for it.
            step = None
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
    service: Service,
    account_id: uuid.UUID,
    typed: str,
    address: str,
    known: str | None = None,
) -> str | None:
    """What the code was, if it was right. Counted for the account, wherever it comes from: the password is known already.

    A browser that finished a sign-in before is counted apart: somebody else who has the
    password cannot close the account to its owner.
    """
    counted = (str(account_id), known or "")
    if not known and service.watch.attacked(PASSWORD_KNOWN, str(account_id)):
        # First: what it refuses does not use the tries of the owner in a new browser.
        service.throttle(ATTACKED_FACTOR, str(account_id), address)
    service.throttle(SECOND_FACTOR, *counted)
    service.throttle(SECOND_FACTOR_DAY, *counted)
    with service.sessions.begin() as db:
        account = db.get(Account, account_id)
        if account is None or account.disabled_at is not None:
            return None
        accepted = use_second_factor(service, db, account, typed)
        if not accepted:
            service.record(db, "second-factor-refused", account_id, address=address)
    if accepted:
        service.forget(SECOND_FACTOR, *counted)
    elif not known:
        service.saw(PASSWORD_KNOWN, str(account_id), account=str(account_id))
    return accepted


def allow_codes_again(service: Service, account: uuid.UUID) -> None:
    """After a recovery, that is done whatever happens here."""
    try:
        service.throttle(SECOND_FACTOR_AGAIN, str(account))
    except (TooMany, OperationalError):
        return
    for limit in (SECOND_FACTOR, SECOND_FACTOR_DAY):
        service.forget(limit, str(account), "")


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
        RecoveryCode(
            account_id=account.id,
            mac=vault.mac(f"{account.id} {code}"),
            made_at=service.now(),
        )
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
    ends_former: bool = False,
) -> str:
    """The address of a new link. The previous ones for the same thing stop working.

    But for a recovery: a stranger who asks for one would close the link that the owner is
    about to open. The first one that is used ends them all.
    """
    # An invitation replaces one that would have opened an account of an administrator.
    same = (INVITATION, FIRST) if purpose in (INVITATION, FIRST) else (purpose,)
    if purpose != RECOVERY:
        db.execute(delete(Link).where(Link.purpose.in_(same), Link.email == email))
    token = new_secret()
    db.add(
        Link(
            digest=digest(token),
            purpose=purpose,
            email=email,
            account_id=account,
            expires_at=service.now() + lasts,
            ends_former=ends_former,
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
    email: Email


def send(service: Service, message: Message | None) -> None:
    """After what it tells is done: without an email, the audit log still has it."""
    if message is None or service.settings.mail is None:
        return
    try:
        service.settings.mail.send(message.to, *message.email)
    except Exception as error:
        # Neither the address nor the link is in the log.
        EVENTS.labels("mail-failed").inc()
        logger.error(json.dumps({"event": "mail-failed", "why": type(error).__name__}))


def sign_up_message(service: Service, email: str) -> Message:
    """The page says the same for an address that has an account: only its email tells."""
    with service.sessions.begin() as db:
        if db.scalar(select(Account.id).where(Account.email == email)):
            return Message(email, texts.known_address(service.settings))
        if formerly(service, db, email):
            # Another account with this address would close the way back to the first one.
            return Message(email, texts.left_address(service.settings, REGRET.days))
        link = new_link(service, db, SIGN_UP, email)
    return Message(email, texts.sign_up(service.settings, link))


def recovery_message(service: Service, email: str) -> Message | None:
    """Nothing for an unknown address: the page does not say so."""
    with service.sessions.begin() as db:
        account = db.scalar(select(Account).where(Account.email == email))
        if account is None:
            account = formerly(service, db, email)
        if account is None or account.disabled_at is not None:
            return None
        link = new_link(service, db, RECOVERY, email, account.id)
        service.record(db, "recovery-asked", account.id)
    return Message(email, texts.recovery(service.settings, link, REGRET.days))


def formerly(service: Service, db: Session, email: str) -> Account | None:
    """The account that just left this address: perhaps its owner did not want it."""
    since = service.now() - REGRET
    query = select(Account).join(FormerAddress, FormerAddress.account_id == Account.id)
    query = query.where(FormerAddress.email == email, FormerAddress.left_at > since)
    return db.scalar(query.order_by(FormerAddress.left_at.desc()).limit(1))


def change_address(service: Service, db: Session, account: Account, email: str) -> None:
    """Every address that was left lately still recovers the account, not only the last one:
    its owner may have changed it just before somebody else does."""
    now = service.now()
    query = insert(FormerAddress).values(
        account_id=account.id, email=account.email, left_at=now
    )
    keys = [FormerAddress.account_id, FormerAddress.email]
    db.execute(query.on_conflict_do_update(index_elements=keys, set_={"left_at": now}))
    account.email = email
    mine = FormerAddress.account_id == account.id
    db.execute(delete(FormerAddress).where(mine, FormerAddress.email == email))
    other = Link.purpose != RECOVERY
    db.execute(delete(Link).where(Link.account_id == account.id, other))
    db.flush()


def former_addresses(
    service: Service, db: Session, account: Account
) -> list[FormerAddress]:
    """The ones that still recover the account."""
    since = service.now() - REGRET
    query = select(FormerAddress).where(
        FormerAddress.account_id == account.id, FormerAddress.left_at > since
    )
    return list(db.scalars(query.order_by(FormerAddress.left_at)))


def has_old_factor(service: Service, db: Session, account: Account) -> bool:
    """A second factor that a recovery keeps.

    Nobody adds nor removes one without the ones that are there: who signed in to this account
    with a factor had this one, or was accepted by who had it. A newer factor alone proves
    nothing: who stole the password can add one.
    """
    since = service.now() - REGRET
    if account.totp_added_at and account.totp_added_at <= since:
        return True
    keys = select(func.count()).where(
        Passkey.account_id == account.id, Passkey.created_at <= since
    )
    return bool(db.scalar(keys))


def forget_addresses(
    service: Service, db: Session, account: Account, address: str | None = None
) -> list[str]:
    """Ends the right of the former addresses to recover the account, and gives them."""
    mine = FormerAddress.account_id == account.id
    known = delete(FormerAddress).where(mine).returning(FormerAddress.email)
    left = sorted(db.scalars(known))
    links = delete(Link).where(Link.account_id == account.id, Link.purpose == RECOVERY)
    db.execute(links.where(Link.email != account.email))
    service.record(db, "former-addresses-removed", account.id, address=address)
    return left


def closed_message(service: Service, email: str, moved: bool = False) -> Message:
    """moved: the account left this address at the same moment."""
    told = texts.closed_address(service.settings, moment_of(service), moved)
    return Message(email, told)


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
        if db.scalar(select(Account.id).where(Account.email == email)):
            return False
        account.email = email
        # The ones that came after it do not take the account back: somebody else chose them.
        mine = FormerAddress.account_id == account.id
        left = select(FormerAddress.left_at).where(mine, FormerAddress.email == email)
        after = FormerAddress.left_at >= left.scalar_subquery()
        db.execute(
            delete(FormerAddress).where(mine, after),
            execution_options={"synchronize_session": False},
        )
    db.execute(delete(Link).where(Link.account_id == account.id))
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
    codes = delete(RecoveryCode).where(RecoveryCode.account_id == account.id)
    if has_second_factor(db, account):
        codes = codes.where(RecoveryCode.made_at > since)
    db.execute(codes)
    return True


def new_email_message(
    service: Service, account: uuid.UUID, email: str, ends_former: bool = False
) -> Message:
    with service.sessions.begin() as db:
        if db.scalar(select(Account.id).where(Account.email == email)):
            return Message(email, texts.taken_address(service.settings))
        link = new_link(service, db, NEW_EMAIL, email, account, ends_former=ends_former)
    return Message(email, texts.new_address(service.settings, link))


def moment_of(service: Service) -> str:
    return service.now().strftime("%d %B %Y at %H:%M UTC").lstrip("0")


def warn_attacked(service: Service, account: uuid.UUID, known: bool) -> None:
    """Tells the person, once a day at most. known: the right password was typed."""
    if service.settings.mail is None:
        return
    try:
        service.throttle(WARNED, str(account), str(known))
    except TooMany:
        return
    with service.sessions() as db:
        owner = db.get(Account, account)
        email = owner.email if owner and owner.disabled_at is None else None
    if email:
        told = texts.attacked(service.settings, moment_of(service), known)
        send(service, Message(email, told))


def notice(service: Service, email: str, what: str) -> Message:
    """Tells the person what happened, in case it was not them.

    No link in it opens or changes anything: whoever finds this email later gets nothing.
    """
    moment = moment_of(service)
    return Message(email, texts.notice(service.settings, what, moment, REGRET.days))


def set_password(service: Service, db: Session, account: Account, known: str) -> None:
    """known is the hash. What was begun with the previous password stops there.

    The personal tokens go too: whoever had the previous password may have made some.
    """
    lock_account(db, account.id)
    account.password = known
    db.execute(delete(Attempt).where(Attempt.account_id == account.id))
    db.execute(delete(PersonalToken).where(PersonalToken.account_id == account.id))
    # Not the links of a recovery: somebody else with the password would change it again and
    # again, so that the owner finds none that works.
    other = Link.purpose != RECOVERY
    db.execute(delete(Link).where(Link.account_id == account.id, other))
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
        "administrator": account.administrator,
        "created_at": account.created_at.isoformat(),
        "groups": groups_of(db, account.id),
        "authenticator": account.totp is not None,
        "passkeys": rows(Passkey, "name", "created_at", "used_at"),
        "sessions": rows(SignIn, "created_at", "seen_at", "address", "browser"),
        "former_addresses": rows(FormerAddress, "email", "left_at"),
        "personal_tokens": rows(
            PersonalToken,
            *("name", "audience", "scopes", "roles"),
            *("created_at", "expires_at", "used_at"),
        ),
        "consents": rows(Consent, "client_id", "scopes", "audiences", "given_at"),
        "events": rows(Event, "at", "kind", "client_id", "address", "detail"),
    }
