# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The accounts: links by email, passwords and second factors."""

import re
import secrets
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from vps_auth import addresses, outbox, texts
from vps_auth.addresses import REGRET
from vps_auth.groups import groups_of
from vps_auth.models import (
    Account,
    Address,
    Attempt,
    Consent,
    Event,
    Link,
    Passkey,
    PersonalToken,
    RecoveryCode,
    SignIn,
    WaitingEmail,
)
from vps_auth.outbox import Message
from vps_auth.protocol.clients import digest
from vps_auth.service import (
    ATTACKED_FACTOR,
    ATTACKED_PAIR,
    ATTACKED_SIGN_IN,
    MAIL_TO,
    SECOND_FACTOR,
    SECOND_FACTOR_AGAIN,
    SECOND_FACTOR_DAY,
    SIGN_IN_ACCOUNT,
    SIGN_IN_ADDRESS,
    SIGN_IN_BROWSER,
    SIGN_IN_PAIR,
    WARNED,
    Limit,
    Refusal,
    Service,
    TooMany,
    network_of,
    new_secret,
)
from vps_auth.sign_ins import end_all
from vps_auth.totp import matching_step
from vps_auth.vault import Unreadable
from vps_auth.watch import (
    ACCOUNT_GUESSED,
    ADDRESS_GUESSED,
    LIST_TRIED,
    PASSWORD_KNOWN,
    SIGN_INS,
)

ATTEMPT_LASTS = timedelta(minutes=10)
# As long as the count of the emails: whoever asked for them, when no more is sent the last one
# still works.
LINK_LASTS = MAIL_TO.lasts
INVITATION_LASTS = timedelta(days=1)
RECOVERY_CODES = 10

SIGN_UP, INVITATION, FIRST = "sign-up", "invitation", "administrator"
RECOVERY, NEW_EMAIL = "recovery", "email"
# What an attempt can finish.
SECOND, PASSKEY = "second-factor", "passkey"
# The second factor too, but asked by the page of an application of ours.
CHALLENGE = "challenge"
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


def find(db: Session, typed: str) -> Account:
    """The account that an administrator names by its address."""
    email = read_email(typed)
    if email is None:
        raise Refusal("this is not an email address")
    account = addresses.account_of(db, email)
    if account is None:
        raise Refusal("this address has no account")
    return account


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
        service.throttle_pair(SIGN_IN_PAIR, address, email)
    except TooMany:
        if not proved:
            raise
        late = True
    # Read after the first limits: a request that they refuse says nothing by its time.
    with service.sessions() as db:
        account = addresses.account_of(db, email)
    whole = str(account.id) if account else f"nobody {email}"
    if browser := known_browser(account):
        service.throttle(SIGN_IN_BROWSER, browser, email)
        closed = is_over(service.throttle, SIGN_IN_BROWSER, browser, whole)
    elif late:
        raise TooMany
    else:
        tighten(service, email, address)
        service.throttle(SIGN_IN_ACCOUNT, email)
        closed = is_closed(service, whole, address)
    # No connection is held while the password is checked: that takes time.
    right = service.passwords.matches(password, account.password if account else None)
    if account is None or closed or not right or account.disabled_at is not None:
        identifier = account.id if account else None
        with service.sessions.begin() as db:
            service.record(db, "sign-in-refused", identifier, address=address)
        if not browser:
            watch_guess(service, email, whole, address, identifier)
        return None
    known = account.password
    if service.passwords.outdated(known):
        renewed = service.passwords.hash(password)
        with service.sessions.begin() as db:
            if still_right(db, Checked(account.id, known)):
                db.get_one(Account, account.id).password = known = renewed
    for name in (email, whole):
        service.forget_pair(SIGN_IN_PAIR, address, name)
    return Checked(account.id, known)


def is_over(count: Callable[..., None], limit: Limit, *key: str) -> bool:
    """Counts one more try on an account, whichever of its addresses was typed.

    What it refuses looks like a wrong password: another answer would say that two addresses
    have the same account. An address without an account is counted too: it takes the same time.
    """
    try:
        count(limit, *key)
    except TooMany:
        return True
    return False


def is_closed(service: Service, whole: str, address: str) -> bool:
    """Each one is counted, also when another one already refuses."""
    closed = is_over(service.throttle_pair, SIGN_IN_PAIR, address, whole)
    closed |= is_over(service.throttle, SIGN_IN_ACCOUNT, whole)
    if service.watch.attacked(ACCOUNT_GUESSED, whole):
        closed |= is_over(service.throttle_pair, ATTACKED_PAIR, address, whole)
    return closed


def tighten(service: Service, email: str, address: str) -> None:
    """Fewer tries for one address, while the passwords are attacked. The same for an address
    without an account: else this would say it."""
    network, attacked = network_of(address), service.watch.attacked
    if attacked(LIST_TRIED, network) or attacked(SIGN_INS):
        service.throttle_address(ATTACKED_SIGN_IN, address)
    if attacked(ADDRESS_GUESSED, digest(email)):
        service.throttle_pair(ATTACKED_PAIR, address, email)


def watch_guess(
    service: Service, email: str, whole: str, address: str, account: uuid.UUID | None
) -> None:
    """whole: the account, for the guesses that are spread over its addresses."""
    network, identifier = network_of(address), str(account) if account else None
    service.saw(ACCOUNT_GUESSED, whole, other=network, account=identifier)
    # The first one is written: this one is for the limits that who guesses sees.
    service.saw(ADDRESS_GUESSED, digest(email), other=network)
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
    page: str = "",
) -> str:
    """The address of a new link: on our page, or on the one of an application of ours. There,
    the token is in the fragment, that a browser sends to nobody. The previous ones for the same thing stop working.

    But for a recovery: a stranger who asks for one would close the link that the owner is
    about to open. The first one that is used ends them all.
    """
    # An invitation replaces one that would have opened an account of an administrator.
    same = (INVITATION, FIRST) if purpose in (INVITATION, FIRST) else (purpose,)
    if purpose != RECOVERY:
        ended = delete(Link).where(Link.purpose.in_(same), Link.email == email)
        if purpose == NEW_EMAIL:
            # Another account that asks for the same address does not close this one's link.
            ended = ended.where(Link.account_id == account)
        db.execute(ended)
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
    return (
        f"{page}#token={token}"
        if page
        else f"{service.settings.issuer}/link?token={token}"
    )


def digest_of(link: str) -> str:
    """What the database knows a link by."""
    return digest(link.rpartition("token=")[2])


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


# What the emails that somebody asked for say: chosen when they are sent, long after the answer,
# whose time says nothing about the address.


def sign_up_message(service: Service, db: Session, email: str, name: str) -> Message:
    """The page says the same for an address that has an account: only its email tells.

    name: the application whose page was asked, if there is one.
    """
    if addresses.account_of(db, email):
        return Message(email, None, texts.known_address(service.settings))
    if addresses.formerly(service, db, email):
        # Another account with this address would close the way back to the first one.
        told = texts.left_address(service.settings, REGRET.days)
        return Message(email, None, told)
    client = service.settings.clients.get(name)
    page = client.sign_up_uri if client else ""
    link = new_link(service, db, SIGN_UP, email, page=page)
    return Message(email, None, texts.sign_up(service.settings, link), link)


def recovery_message(
    service: Service, db: Session, email: str, _: str
) -> Message | None:
    """Nothing for an unknown address: the page does not say so."""
    account = addresses.account_of(db, email)
    if account is None:
        account = addresses.formerly(service, db, email)
    if account is None or account.disabled_at is not None:
        return None
    known = addresses.find(db, account, email)
    if known and not addresses.recovering(service, db, account, email):
        until = moment_of(known.added_at + REGRET)
        told = texts.waiting_address(service.settings, until)
        return Message(email, account.id, told)
    link = new_link(service, db, RECOVERY, email, account.id)
    service.record(db, "recovery-asked", account.id)
    told = texts.recovery(service.settings, link, REGRET.days)
    return Message(email, account.id, told, link)


def new_email_message(service: Service, db: Session, email: str, link: str) -> Message:
    """The page says the same for an address that another account has: only its mailbox tells."""
    asks = db.get_one(Link, digest_of(link)).account_id
    if addresses.account_of(db, email):
        return Message(email, asks, texts.taken_address(service.settings), link)
    return Message(email, asks, texts.new_address(service.settings, link), link)


ANSWERS: Mapping[str, Callable[[Service, Session, str, str], Message | None]] = {
    SIGN_UP: sign_up_message,
    RECOVERY: recovery_message,
    NEW_EMAIL: new_email_message,
}


def waiting(service: Service, db: Session, account: Account) -> list[Link]:
    """The links to the addresses that are not confirmed. An hour later, nothing is left."""
    query = select(Link).where(Link.account_id == account.id, Link.purpose == NEW_EMAIL)
    query = query.where(Link.expires_at > service.now())
    return list(db.scalars(query.order_by(Link.expires_at)))


def refusal(service: Service, db: Session, account: Account, email: str) -> str | None:
    """Why this account cannot ask for an address. It never says that another one has it."""
    known = {address.email for address in addresses.used(db, account)}
    if email in known:
        return "This address is already one of yours."
    asked = {link.email for link in waiting(service, db, account)}
    if len(known | asked | {email}) > addresses.MOST:
        return f"An account has {addresses.MOST} addresses at most: remove one first."
    return None


def add_address(service: Service, db: Session, account: Account, link: Link) -> bool:
    """Once its link is opened. The database refuses an address that another account uses."""
    if refusal(service, db, account, link.email):
        return False
    addresses.give(service, db, account, link.email)
    return True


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


def open_account(
    service: Service, db: Session, email: str, known: str, administrator: bool = False
) -> Account:
    """known is the hash. The database refuses an address that another account uses."""
    account = Account(
        id=uuid.uuid4(),
        email=email,
        password=known,
        administrator=administrator,
        created_at=service.now(),
    )
    db.add(account)
    db.flush()
    addresses.give(service, db, account, email)
    return account


def closed_message(
    service: Service, account: Account, email: str, removed: bool = False
) -> Message:
    """removed: it was an address of the account until then."""
    told = texts.closed_address(service.settings, moment_of(service.now()), removed)
    return Message(email, account.id, told)


def recover(
    service: Service, db: Session, account: Account, email: str, known: str
) -> list[str] | None:
    """Gives the account back to who reads the emails of email.

    Returns the addresses that it takes away, or None when nothing was done.

    A second factor stays, but for the new ones: the owner was warned of them, and somebody
    else may have added them to keep the account.
    """
    address = addresses.recovering(service, db, account, email)
    if address is None:
        return None
    gone = addresses.take_back(service, db, account, address)
    # Not the links on their way to an older address: a thief whose own address is old enough
    # would end the ones of the owner, each time.
    kept = addresses.older(service, db, account, address)
    ended = or_(Link.purpose != RECOVERY, Link.email.not_in(kept))
    db.execute(delete(Link).where(Link.account_id == account.id, ended))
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
    return gone


def moment_of(moment: datetime) -> str:
    return moment.strftime("%d %B %Y at %H:%M UTC").lstrip("0")


def warn_attacked(service: Service, account: uuid.UUID, known: bool) -> None:
    """Tells the person, once a day at most. known: the right password was typed."""
    if service.settings.mail is None:
        return
    try:
        service.throttle(WARNED, str(account), str(known))
    except TooMany:
        return
    told = texts.attacked(service.settings, moment_of(service.now()), known)
    with service.sessions.begin() as db:
        owner = db.get(Account, account)
        there = owner is not None and owner.disabled_at is None
        for email in addresses.emails(db, owner) if owner and there else []:
            outbox.put(service, db, Message(email, account, told))


def notice(
    service: Service, account: Account, email: str, what: str, waits: bool = False
) -> Message:
    """Tells the person what happened, in case it was not them.

    No link in it opens or changes anything: whoever finds this email later gets nothing.
    waits: this address does not recover the account yet.
    """
    moment = moment_of(service.now())
    told = texts.notice(service.settings, what, moment, REGRET.days, waits)
    return Message(email, account.id, told)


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
    used = addresses.emails(db, account)
    db.execute(delete(Link).where(Link.email.in_(used)))
    service.record(db, "account-removed", account.id)
    db.delete(account)


def export(db: Session, account: Account) -> dict[str, Any]:
    """Everything that is kept about a person, without the secrets."""

    def rows(model: Any, *names: str, whose: Any = None) -> list[dict[str, Any]]:
        owner = model.account_id if whose is None else whose
        found = db.scalars(select(model).where(owner == account.id))
        return [
            {
                name: value.isoformat() if hasattr(value, "isoformat") else value
                for name in names
                for value in [getattr(row, name)]
            }
            for row in found
        ]

    def happened() -> list[dict[str, Any]]:
        """Without the address of an administrator: it is not about this person."""
        names = "at", "kind", "client_id", "address", "detail", "source"
        found = rows(Event, *names)
        return [{**row, "address": None} if row["source"] else row for row in found]

    return {
        "id": str(account.id),
        "email": account.email,
        "administrator": account.administrator,
        "created_at": account.created_at.isoformat(),
        "groups": groups_of(db, account.id),
        "authenticator": account.totp is not None,
        "passkeys": rows(Passkey, "name", "created_at", "used_at"),
        "sessions": rows(SignIn, "created_at", "seen_at", "address", "browser"),
        "addresses": rows(Address, "email", "added_at", "left_at"),
        "personal_tokens": rows(
            PersonalToken,
            *("name", "audience", "scopes", "roles"),
            *("created_at", "expires_at", "used_at"),
        ),
        # What they say is encrypted, and is for the mailbox: it may have a link.
        "waiting_emails": rows(WaitingEmail, "written_at", "expires_at"),
        "consents": rows(Consent, "client_id", "scopes", "audiences", "given_at"),
        "events": happened(),
        # What an administrator did to others.
        "actions": rows(
            Event, "at", "kind", "client_id", "address", "detail", whose=Event.actor_id
        ),
    }
