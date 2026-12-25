# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The api without its limits of requests, for ZAP only: they would stop most of the attack."""

from vps_api.main import app
from vps_api.sillage import routes
from vps_api.sillage.limits import Rate

ANY = Rate(1_000_000, 3600)
routes.NEW_SPACES = routes.ALL_NEW_SPACES = routes.BAD_SECRETS = ANY
routes.UPLOADS = routes.CHECKS = routes.WRITES = ANY

__all__ = ["app"]
