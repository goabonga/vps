# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""The tests wait for a state that may last a moment only: having seen it once is enough."""

from served import eventually


def test_the_first_success_is_the_answer():
    answers = iter([True, False])
    assert eventually(lambda: next(answers), 0)


def test_a_check_that_never_succeeds_fails():
    assert not eventually(lambda: False, 0)
