# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the settings: what is off by default, and what does not start."""

import pytest

from vps_api.chevetre.settings import Settings

# In two parts: the check of the secrets of this repository would find them too.
TEST_KEY = "sk" + "_test_0000"
LIVE_KEY = "sk" + "_live_0000"
WEBHOOK = "whsec" + "_0000"
STRIPE = {
    "STRIPE_SECRET_KEY": TEST_KEY,
    "STRIPE_WEBHOOK_SECRET": WEBHOOK,
    "STRIPE_PRICE_MONTH": "price_month",
    "STRIPE_PRICE_YEAR": "price_year",
}
SMTP = {"SMTP_HOST": "smtp.example", "MAIL_FROM": "Chevetre <no-reply@shop.example>"}


def read(*origins: str, **environment: str) -> Settings:
    return Settings.from_environment(environment, list(origins))


def test_everything_is_closed_by_default() -> None:
    settings = read()

    assert not settings.sends_mail
    assert not settings.sells
    assert settings.signer_keys == []


def test_selling_needs_stripe_terms_and_emails() -> None:
    ready = {**STRIPE, **SMTP, "TERMS_VERSION": "2026-12-24"}

    assert read(**ready).sells
    for missing in ("TERMS_VERSION", "SMTP_HOST"):
        assert not read(**{**ready, missing: ""}).sells
    assert not read(**SMTP, TERMS_VERSION="2026-12-24").sells


@pytest.mark.parametrize("missing", STRIPE)
def test_the_settings_of_stripe_go_together(missing: str) -> None:
    with pytest.raises(ValueError, match=missing):
        read(**{**STRIPE, missing: ""})


def test_a_live_key_must_be_allowed() -> None:
    live = {**STRIPE, "STRIPE_SECRET_KEY": LIVE_KEY}

    with pytest.raises(ValueError, match="STRIPE_LIVE") as error:
        read(**live)
    assert LIVE_KEY not in str(error.value)

    stripe = read(**live, STRIPE_LIVE="true").stripe
    assert stripe and stripe.live


def test_a_live_key_never_goes_to_a_double() -> None:
    live = {**STRIPE, "STRIPE_SECRET_KEY": LIVE_KEY, "STRIPE_LIVE": "true"}

    with pytest.raises(ValueError, match="STRIPE_API_URL"):
        read(**live, STRIPE_API_URL="http://127.0.0.1:8300")


def test_the_secrets_are_not_shown() -> None:
    smtp = {**SMTP, "SMTP_USER": "chevetre", "SMTP_PASSWORD": "hunter2"}
    shown = repr(read(**STRIPE, **smtp))

    for secret in (TEST_KEY, WEBHOOK, "hunter2"):
        assert secret not in shown


def test_the_page_is_the_origin_that_the_api_accepts() -> None:
    settings = read("https://shop.example")

    assert settings.page_url == "https://shop.example"
    assert settings.allowed_origins == {"https://shop.example"}


@pytest.mark.parametrize(
    ("environment", "message"),
    [
        ({"PAGE_URL": "shop.example"}, "PAGE_URL"),
        ({"PRICE_MONTH": "19.00"}, "PRICE_MONTH"),
        ({"PRICE_MONTH": "0"}, "PRICE_MONTH"),
        ({"PRICE_MONTH": "1000", "PRICE_YEAR": "12000"}, "PRICE_YEAR"),
        ({"PRICE_CURRENCY": "euros"}, "PRICE_CURRENCY"),
        ({"CATALOGUE_SIGNERS": "ssh-rsa AAAA"}, "ssh-ed25519"),
        ({"SMTP_HOST": "smtp.example"}, "MAIL_FROM"),
        ({**SMTP, "SMTP_SECURITY": "ssl"}, "SMTP_SECURITY"),
        ({**SMTP, "SMTP_SECURITY": "none", "SMTP_USER": "a"}, "in clear"),
        ({**SMTP, "MAIL_DIRECTORY": "mail"}, "exclude"),
        ({**STRIPE, "STRIPE_SECRET_KEY": "pk_test_0000"}, "STRIPE_SECRET_KEY"),
        ({**STRIPE, "STRIPE_WEBHOOK_SECRET": "secret"}, "STRIPE_WEBHOOK_SECRET"),
    ],
)
def test_a_wrong_setting_does_not_start(
    environment: dict[str, str], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        read(**environment)


def test_any_origin_is_refused() -> None:
    """The accounts are opened by a cookie."""
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        read("*")
