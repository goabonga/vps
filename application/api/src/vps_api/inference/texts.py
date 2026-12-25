# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The emails that only the inference sends."""

from datetime import datetime

from vps_api.chevetre.emails import Email, render
from vps_api.chevetre.settings import Settings
from vps_api.chevetre.texts import minute

BECAUSE = {
    "minors": "about minors",
    "sexual_content": "for sexual content",
}
MODERATION = "python -m vps_api.inference.moderation list"
BUDGET = "inference.compute.budget, in the values of the chart of the api"


def suspended(settings: Settings, reason: str, since: datetime) -> Email:
    return render(
        "suspended",
        product=settings.wording.brand,
        because=BECAUSE[reason],
        since=minute(since),
        link=f"{settings.page_url}/#/uses",
    )


def account_to_review(settings: Settings, reason: str) -> Email:
    """For the owner. Nothing of what was asked is in it: it is not kept."""
    detail = f"An account is suspended: it asked several times {BECAUSE[reason]}."
    return to_review(settings, "a suspended account", detail, MODERATION)


def report_to_review(settings: Settings) -> Email:
    """For the owner. What a stranger wrote stays in the database."""
    detail = "Somebody reported an abuse. The next hour, no other email says so."
    return to_review(settings, "a report", detail, MODERATION)


def out_of_budget(settings: Settings, model: str) -> Email:
    """For the owner."""
    detail = f"{model} is closed: a limit of the spending is reached."
    return to_review(settings, "a budget is used up", detail, BUDGET)


def to_review(settings: Settings, what: str, detail: str, where: str) -> Email:
    return render(
        "to_review",
        product=settings.wording.brand,
        what=what,
        detail=detail,
        where=where,
    )
