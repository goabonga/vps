# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the list of the actions."""

from vps_run.greffier.actions import followed_actions


def test_the_list_is_sorted_and_has_each_action_once() -> None:
    actions = followed_actions()

    assert len(actions) > 200
    assert actions == sorted(actions, key=str.lower)
    assert len({name.lower() for name in actions}) == len(actions)
