# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The emails that are sent, each with what its templates need."""

from vps_api.chevetre.emails import Email, render
from vps_api.chevetre.settings import Settings


def sign_in(settings: Settings, link: str) -> Email:
    return render("sign_in", product=settings.wording.brand, link=link)
