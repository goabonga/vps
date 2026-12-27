# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of what the worker does for the register."""

from vps_run.app import create_app


def test_the_worker_only_reads_the_tags_when_it_is_asked() -> None:
    off, on = create_app({}), create_app({"GREFFIER_ENABLED": "true"})

    assert off.conf.include == ["vps_run.tasks"]
    assert "vps_run.greffier.tasks" in on.conf.include
    assert len(on.steps["consumer"]) - len(off.steps["consumer"]) == 1
