# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The passkeys (WebAuthn, level 2). The checks of a credential are the ones of webauthn."""

import json
import uuid
from typing import Any
from urllib.parse import urlsplit

import webauthn
from sqlalchemy import select
from sqlalchemy.orm import Session
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from vps_auth.accounts import lock_account
from vps_auth.models import Account, Attempt, Passkey
from vps_auth.service import Service

MOST = 10


def relying_party(service: Service) -> tuple[str, str]:
    """The host and the origin that every credential is bound to."""
    issuer = service.settings.issuer
    return urlsplit(issuer).hostname or "", issuer


def descriptors(db: Session, account: uuid.UUID) -> list[PublicKeyCredentialDescriptor]:
    query = select(Passkey.credential).where(Passkey.account_id == account)
    return [PublicKeyCredentialDescriptor(id=item) for item in db.scalars(query)]


def creation_options(
    service: Service, db: Session, account: Account
) -> tuple[bytes, dict[str, Any]]:
    """The challenge, and what the browser is asked to make."""
    options = webauthn.generate_registration_options(
        rp_id=relying_party(service)[0],
        rp_name=service.settings.product_name,
        user_id=account.id.bytes,
        user_name=account.email,
        user_display_name=account.email,
        exclude_credentials=descriptors(db, account.id),
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
    )
    return options.challenge, json.loads(webauthn.options_to_json(options))


def create(
    service: Service,
    db: Session,
    account: Account,
    attempt: Attempt,
    credential: dict[str, Any],
    name: str,
) -> bool:
    """Keeps a new passkey, once its answer to the challenge is checked."""
    host, origin = relying_party(service)
    if attempt.challenge is None or attempt.account_id != account.id:
        return False
    if len(descriptors(db, account.id)) >= MOST:
        return False
    try:
        made = webauthn.verify_registration_response(
            credential=credential,
            expected_challenge=attempt.challenge,
            expected_rp_id=host,
            expected_origin=origin,
            require_user_verification=True,
        )
    except (WebAuthnException, ValueError, KeyError, TypeError):
        return False
    query = select(Passkey.id).where(Passkey.credential == made.credential_id)
    if db.scalar(query):
        return False
    db.add(
        Passkey(
            account_id=account.id,
            credential=made.credential_id,
            public_key=made.credential_public_key,
            sign_count=made.sign_count,
            name=name.strip()[:60] or "Passkey",
            created_at=service.now(),
        )
    )
    service.record(db, "passkey-added", account.id)
    return True


def request_options(
    service: Service, db: Session, account: uuid.UUID | None
) -> tuple[bytes, dict[str, Any]]:
    """For one account once its password is right, or for the one that the passkey names."""
    options = webauthn.generate_authentication_options(
        rp_id=relying_party(service)[0],
        allow_credentials=descriptors(db, account) if account else None,
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    return options.challenge, json.loads(webauthn.options_to_json(options))


def use(
    service: Service, db: Session, attempt: Attempt, credential: dict[str, Any]
) -> Account | None:
    """The account whose passkey answered the challenge.

    The device has checked its owner, by a code or a finger: it counts for two factors.
    """
    host, origin = relying_party(service)
    try:
        identifier = webauthn.base64url_to_bytes(credential["rawId"])
    except (ValueError, KeyError, TypeError):
        return None
    owner = select(Passkey.account_id).where(Passkey.credential == identifier)
    if (found := db.scalar(owner)) is None:
        return None
    # The account first, like everything that changes it: a recovery that removes this passkey
    # is either finished, or sees the session that it opens.
    account = lock_account(db, found)
    query = select(Passkey).where(Passkey.credential == identifier).with_for_update()
    passkey = db.scalar(query)
    if account is None or passkey is None or attempt.challenge is None:
        return None
    if attempt.account_id not in {None, passkey.account_id}:
        return None
    try:
        used = webauthn.verify_authentication_response(
            credential=credential,
            expected_challenge=attempt.challenge,
            expected_rp_id=host,
            expected_origin=origin,
            credential_public_key=passkey.public_key,
            credential_current_sign_count=passkey.sign_count,
            require_user_verification=True,
        )
    except (WebAuthnException, ValueError, KeyError, TypeError):
        return None
    if account.disabled_at is not None:
        return None
    passkey.sign_count, passkey.used_at = used.new_sign_count, service.now()
    return account
