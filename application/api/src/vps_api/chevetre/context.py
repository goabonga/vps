# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the routes share, and what they find in the state of the api."""

from dataclasses import dataclass, field
from typing import Annotated, cast

from fastapi import Depends, FastAPI, Request

from vps_api.chevetre.catalogue import Directory, Store
from vps_api.chevetre.gateway import Gateway
from vps_api.chevetre.limits import Limiter
from vps_api.chevetre.mail import Mailer, mailer_of
from vps_api.chevetre.settings import Settings


@dataclass(frozen=True)
class Context:
    settings: Settings
    store: Store
    mailer: Mailer
    # None while nothing can be bought.
    gateway: Gateway | None = None
    limiter: Limiter = field(default_factory=Limiter)


def context_of(settings: Settings) -> Context:
    return Context(
        settings=settings,
        store=Directory(settings.catalogue),
        mailer=mailer_of(settings),
        gateway=Gateway(settings.stripe) if settings.stripe else None,
    )


def context(request: Request) -> Context:
    return cast(Context, cast(FastAPI, request.app).state.chevetre)


Shared = Annotated[Context, Depends(context)]
