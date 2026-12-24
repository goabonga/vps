# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The settings of the inference: a wrong one stops the api, and money is closed by default."""

import json
from typing import Any

import pytest

from vps_api.inference.settings import Settings

TOKENS = {"HF_ADMIN_TOKEN": "hf_admin", "HF_CALL_TOKEN": "hf_call"}
PHOTO = {"name": "photo", "repository": "example/my_photo.v2"}


def settings(*hosts: dict[str, Any], **environment: str) -> Settings:
    return Settings.from_environment(
        {"INFERENCE_SPACES": json.dumps(hosts), **TOKENS, **environment}
    )


def test_nothing_is_open_and_nothing_can_be_spent_by_default() -> None:
    empty = Settings.from_environment({})
    assert empty.hosts == ()
    assert not empty.sold("sky")
    paid = settings({**PHOTO, "hardware": "cpu-upgrade"})
    assert paid.budget.day == paid.budget.month == 0
    assert paid.budget.customer_day == paid.budget.customer_month == 0


def test_the_tokens_are_not_shown() -> None:
    shown = repr(settings({**PHOTO, "hardware": "cpu-upgrade"}))
    assert "hf_admin" not in shown
    assert "hf_call" not in shown


def test_the_address_of_a_space_comes_from_its_repository() -> None:
    host = settings({**PHOTO, "hardware": "cpu-upgrade"}).host("photo")
    assert host is not None
    assert host.url == "https://example-my-photo-v2.hf.space"


def test_free_hardware_waits_for_an_agreement() -> None:
    free = {**PHOTO, "hardware": "cpu-basic"}
    assert not settings(free).sold("sky")
    assert settings(free, INFERENCE_HF_AGREEMENT="letter of 2 January").sold("sky")
    assert settings({**PHOTO, "hardware": "cpu-upgrade"}).sold("sky")
    assert settings({"name": "photo", "url": "http://own.test"}).sold("sky")


def test_a_model_with_a_risk_waits_for_the_owner() -> None:
    paid = {**PHOTO, "hardware": "cpu-upgrade"}
    assert not settings(paid).sold("background")
    accepted = settings(paid, INFERENCE_ACCEPTED_RISKS="background")
    assert accepted.sold("background")


def test_the_budgets_are_cents() -> None:
    read = settings(
        INFERENCE_BUDGET_DAY="50",
        INFERENCE_BUDGET_MONTH="500",
        INFERENCE_BUDGET_CUSTOMER_DAY="0",
    ).budget
    assert (read.day, read.month) == (500_000, 5_000_000)
    # A zero is a limit. Without a limit of its own, a customer has the one of everybody.
    assert (read.customer_day, read.customer_month) == (0, 5_000_000)


@pytest.mark.parametrize(
    "host",
    [
        {"name": "unknown", "url": "http://own.test"},
        {"name": "photo"},
        {"name": "photo", "url": "ftp://own.test"},
        {**PHOTO, "repository": "../photo", "hardware": "cpu-basic"},
        {**PHOTO, "hardware": "zero-a10g"},
        {**PHOTO, "hardware": "cpu-basic", "url": "https://elsewhere.test"},
        {**PHOTO, "hardware": "cpu-basic", "idle": 0},
        {**PHOTO, "hardware": "cpu-basic", "idle": True},
        {**PHOTO, "hardware": "cpu-basic", "surprise": 1},
    ],
)
def test_a_wrong_space_is_refused(host: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="INFERENCE_SPACES is wrong"):
        settings(host)


@pytest.mark.parametrize(
    "environment",
    [
        {"HF_CALL_TOKEN": ""},
        {"HF_CALL_TOKEN": "hf_admin"},
        {"INFERENCE_BUDGET_DAY": "1.5"},
        {"INFERENCE_BUDGET_MONTH": "-1"},
        {"INFERENCE_WAIT_SECONDS": "0"},
        {"INFERENCE_ACCEPTED_RISKS": "everything"},
    ],
)
def test_a_wrong_setting_is_refused(environment: dict[str, str]) -> None:
    with pytest.raises(ValueError, match=r"HF_|INFERENCE_|whole number"):
        settings({**PHOTO, "hardware": "cpu-upgrade"}, **environment)


def test_a_space_comes_once() -> None:
    own = {"name": "photo", "url": "http://own.test"}
    with pytest.raises(ValueError, match="twice"):
        settings(own, own)
