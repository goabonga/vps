# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the database keeps. A code, a token or a link is only kept as a hash, but for the link
of an email that waits: it is encrypted."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    MetaData,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from vps_bdd.base import Base as OtherBase

DEFAULT_DATABASE = "postgresql://auth@127.0.0.1:5432/auth"


class Base(DeclarativeBase):
    """The tables of this database, apart from the ones of the application."""

    metadata = MetaData(naming_convention=OtherBase.metadata.naming_convention)
    type_annotation_map = {
        datetime: DateTime(timezone=True),
        list[str]: ARRAY(String),
        bytes: LargeBinary,
        int: BigInteger,
        dict[str, Any]: JSONB,
    }


def identifier() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


def belongs_to(
    column: str, nullable: bool = False, index: bool = True
) -> Mapped[uuid.UUID]:
    """Goes away with what it belongs to."""
    return mapped_column(
        ForeignKey(column, ondelete="CASCADE"), nullable=nullable, index=index
    )


class Account(Base):
    """A person, whose address was verified before the account was made."""

    __tablename__ = "account"

    # The "sub" of the tokens: it never changes, and tells nothing.
    id: Mapped[uuid.UUID] = identifier()
    # The default one of its addresses.
    email: Mapped[str] = mapped_column(String(254), unique=True)
    # Argon2id.
    password: Mapped[str]
    administrator: Mapped[bool] = mapped_column(server_default="false")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    disabled_at: Mapped[datetime | None]
    # The secret of the authenticator, encrypted, and the last step that was used.
    totp: Mapped[bytes | None]
    totp_step: Mapped[int] = mapped_column(server_default="0")
    totp_added_at: Mapped[datetime | None]
    # The database refuses a default address that is not one of the account. Checked at the
    # end of the transaction: both are made together.
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "email"],
            ["address.account_id", "address.email"],
            deferrable=True,
            initially="DEFERRED",
            use_alter=True,
        ),
    )


class Address(Base):
    """A verified address of an account. Once it is left, it still recovers it for some days."""

    __tablename__ = "address"

    # Their order, whatever the clock says.
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[uuid.UUID] = belongs_to("account.id", index=False)
    email: Mapped[str] = mapped_column(String(254), index=True)
    added_at: Mapped[datetime]
    left_at: Mapped[datetime | None]
    __table_args__ = (
        UniqueConstraint("account_id", "email"),
        # One account at a time uses an address.
        Index(
            "uq_address_used",
            "email",
            unique=True,
            postgresql_where=text("left_at IS NULL"),
        ),
    )


class Passkey(Base):
    __tablename__ = "passkey"

    id: Mapped[uuid.UUID] = identifier()
    account_id: Mapped[uuid.UUID] = belongs_to("account.id")
    credential: Mapped[bytes] = mapped_column(unique=True)
    public_key: Mapped[bytes]
    sign_count: Mapped[int]
    name: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    used_at: Mapped[datetime | None]


class RecoveryCode(Base):
    """It is removed when it is used."""

    __tablename__ = "recovery_code"

    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("account.id", ondelete="CASCADE"), primary_key=True
    )
    mac: Mapped[str] = mapped_column(String(64), primary_key=True)
    made_at: Mapped[datetime]


class SignIn(Base):
    """A session of a browser. What it gave to the applications goes away with it."""

    __tablename__ = "sign_in"

    # The "sid" of the tokens.
    id: Mapped[uuid.UUID] = identifier()
    account_id: Mapped[uuid.UUID] = belongs_to("account.id")
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    # When the person last proved who they are ("auth_time"), and how ("amr").
    authenticated_at: Mapped[datetime]
    methods: Mapped[list[str]]
    created_at: Mapped[datetime]
    seen_at: Mapped[datetime]
    address: Mapped[str] = mapped_column(String(45))
    browser: Mapped[str] = mapped_column(String(60))
    # A program without a browser, that somebody accepted by its code.
    device: Mapped[bool] = mapped_column(server_default="false")


class Attempt(Base):
    """A sign-in that is not finished, or a passkey that is being added."""

    __tablename__ = "attempt"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    # What it can finish, and nothing else.
    purpose: Mapped[str] = mapped_column(String(20))
    account_id: Mapped[uuid.UUID | None] = belongs_to("account.id", nullable=True)
    # The challenge of a passkey, or the encrypted secret of a new authenticator.
    challenge: Mapped[bytes | None]
    expires_at: Mapped[datetime]


class Link(Base):
    """A link sent by email. It works once: it is removed when it is used."""

    __tablename__ = "link"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    purpose: Mapped[str] = mapped_column(String(20))
    email: Mapped[str] = mapped_column(String(254))
    account_id: Mapped[uuid.UUID | None] = belongs_to("account.id", nullable=True)
    expires_at: Mapped[datetime]


class Application(Base):
    """An application that an administrator added. The ones of the settings are not here."""

    __tablename__ = "application"

    id: Mapped[str] = mapped_column(String(63), primary_key=True)
    # Written and checked as in the settings.
    declaration: Mapped[dict[str, Any]]
    # One more at each change: a page that shows an older one changes nothing.
    version: Mapped[int]
    created_at: Mapped[datetime]
    changed_at: Mapped[datetime]
    disabled_at: Mapped[datetime | None]


class ApplicationSecret(Base):
    """What proves an application. There are two of them only while one replaces the other."""

    __tablename__ = "application_secret"

    id: Mapped[uuid.UUID] = identifier()
    application_id: Mapped[str] = mapped_column(
        ForeignKey("application.id", ondelete="CASCADE"), index=True
    )
    digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime]
    # For the one that is replaced.
    ends_at: Mapped[datetime | None]


class Group(Base):
    """People who have the same roles."""

    __tablename__ = "group"

    id: Mapped[uuid.UUID] = identifier()
    name: Mapped[str] = mapped_column(String(63), unique=True)


class GroupRole(Base):
    """What a group gives, in one application."""

    __tablename__ = "group_role"

    group_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("group.id", ondelete="CASCADE"), primary_key=True
    )
    client_id: Mapped[str] = mapped_column(String(63), primary_key=True)
    role: Mapped[str] = mapped_column(String(63), primary_key=True)


class Membership(Base):
    __tablename__ = "membership"

    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("account.id", ondelete="CASCADE"), primary_key=True
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("group.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class Consent(Base):
    __tablename__ = "consent"

    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("account.id", ondelete="CASCADE"), primary_key=True
    )
    client_id: Mapped[str] = mapped_column(String(63), primary_key=True)
    scopes: Mapped[list[str]]
    # The services that the page named: one more is asked again.
    audiences: Mapped[list[str]]
    given_at: Mapped[datetime]


class Grant(Base):
    """What one sign-in gave to one application. Its code and its tokens go away with it."""

    __tablename__ = "grant"

    id: Mapped[uuid.UUID] = identifier()
    sign_in_id: Mapped[uuid.UUID] = belongs_to("sign_in.id")
    client_id: Mapped[str] = mapped_column(String(63))
    scopes: Mapped[list[str]]
    # The services that the person accepted. One that is added later needs another sign-in.
    audiences: Mapped[list[str]]
    # How the person had signed in then ("auth_time", "amr"). A later proof is for what is
    # given later.
    authenticated_at: Mapped[datetime]
    methods: Mapped[list[str]]
    created_at: Mapped[datetime]


class ConsoleSession(Base):
    """A browser in the console. It ends with the sign-in that opened it, whatever ends that."""

    __tablename__ = "console_session"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    grant_id: Mapped[uuid.UUID] = belongs_to("grant.id")
    created_at: Mapped[datetime]
    seen_at: Mapped[datetime]


class Code(Base):
    """An authorization code. It stays once used, so that a second use is seen."""

    __tablename__ = "code"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    grant_id: Mapped[uuid.UUID] = belongs_to("grant.id")
    redirect_uri: Mapped[str]
    challenge: Mapped[str] = mapped_column(String(43))
    nonce: Mapped[str | None]
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class RefreshToken(Base):
    """It works once, and stays once used, so that a second use is seen."""

    __tablename__ = "refresh_token"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    grant_id: Mapped[uuid.UUID] = belongs_to("grant.id")
    created_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class DeviceRequest(Base):
    """A program that waits for somebody to accept it (RFC 8628)."""

    __tablename__ = "device_request"

    # Of the code that the program keeps.
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Of the code that the person types.
    code: Mapped[str] = mapped_column(String(64), unique=True)
    client_id: Mapped[str] = mapped_column(String(63))
    scopes: Mapped[list[str]]
    state: Mapped[str] = mapped_column(String(10))
    # Once it is accepted. When the session ends first, there is nothing to give any more.
    grant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("grant.id", ondelete="SET NULL"), index=True
    )
    address: Mapped[str] = mapped_column(String(45))
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime] = mapped_column(index=True)
    polled_at: Mapped[datetime | None]
    interval: Mapped[int]


class PersonalToken(Base):
    """What a person gave to a program of theirs. It belongs to no session."""

    __tablename__ = "personal_token"

    id: Mapped[uuid.UUID] = identifier()
    account_id: Mapped[uuid.UUID] = belongs_to("account.id")
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    # The service that accepts it, and no other one.
    audience: Mapped[str] = mapped_column(String(63))
    scopes: Mapped[list[str]]
    roles: Mapped[list[str]]
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime] = mapped_column(index=True)
    used_at: Mapped[datetime | None]


class SignedInto(Base):
    """An application that got tokens from a session. It stays when they are given back: the
    application may still know the person, and is told when the session ends."""

    __tablename__ = "signed_into"

    sign_in_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sign_in.id", ondelete="CASCADE"), primary_key=True
    )
    client_id: Mapped[str] = mapped_column(String(63), primary_key=True)


class LogoutNotice(Base):
    """An application that must be told that a session ended."""

    __tablename__ = "logout_notice"

    id: Mapped[uuid.UUID] = identifier()
    client_id: Mapped[str] = mapped_column(String(63))
    subject: Mapped[uuid.UUID]
    session: Mapped[uuid.UUID]
    tries: Mapped[int] = mapped_column(server_default="0")
    next_at: Mapped[datetime] = mapped_column(index=True)


class WaitingEmail(Base):
    """An email that has not left yet. It goes away once it is sent, or given up."""

    __tablename__ = "waiting_email"

    # Also its Message-ID, the same for each try.
    id: Mapped[uuid.UUID] = identifier()
    # Whose account it is about. Nothing when there is none, or when a stranger asked and
    # nobody looked yet.
    account_id: Mapped[uuid.UUID | None] = belongs_to("account.id", nullable=True)
    # Somebody who proved nothing asked for it: it leaves after the others.
    asked: Mapped[bool]
    # To whom, and what it says, encrypted: a link that still works may be in it.
    sealed: Mapped[bytes]
    written_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    tries: Mapped[int] = mapped_column(server_default="0")
    next_at: Mapped[datetime] = mapped_column(index=True)
    # The name of the last error.
    why: Mapped[str | None] = mapped_column(String(60))


class StoredKey(Base):
    """A key that signs the tokens, encrypted."""

    __tablename__ = "signing_key"

    id: Mapped[str] = mapped_column(String(43), primary_key=True)
    sealed: Mapped[bytes]
    # It is published before, for the applications that keep the keys for a while.
    starts_at: Mapped[datetime] = mapped_column(unique=True)


class Throttle(Base):
    """How many times something was tried. The key is a hash."""

    __tablename__ = "throttle"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    count: Mapped[int]
    ends_at: Mapped[datetime] = mapped_column(index=True)


class Event(Base):
    """The audit log. It has neither secret nor email address."""

    __tablename__ = "event"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(40))
    # No foreign key: it stays after the account, until it is too old.
    account_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    client_id: Mapped[str | None] = mapped_column(String(63))
    address: Mapped[str | None] = mapped_column(String(45))
    # The group, or the role, that was changed.
    detail: Mapped[str | None] = mapped_column(String(130))
    # Who did it, when it is not the account itself: an administrator, or a command, that has
    # no account. Nothing for what people do on their own account.
    source: Mapped[str | None] = mapped_column(String(10))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    # What was changed: its name, then the values before and after. Never a secret.
    changes: Mapped[dict[str, Any] | None]
