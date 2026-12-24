# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The sessions of the tasks on the database.

    with sessions.begin() as session:

Celery imports this module before it starts the processes that do the tasks. Nothing is
connected yet: each process opens its own connections.
"""

import os

from vps_bdd.engine import create_engine, create_sessions

sessions = create_sessions(create_engine(os.environ))
