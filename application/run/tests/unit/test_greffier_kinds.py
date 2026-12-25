# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the kinds of tags."""

import pytest

from vps_run.greffier.kinds import kind_of


@pytest.mark.parametrize(
    ("tag", "kind"),
    [
        *(("v4", "floating"), ("4", "floating"), ("latest", "floating")),
        *(("v4.2", "floating"), ("v4.3", "exact"), ("v4.2.1", "exact")),
        *(
            ("0.28.0", "exact"),
            ("V1.2.3", "exact"),
            ("v2.0.0-beta.1", "exact"),
            ("v1-rc", "exact"),
        ),
        *(("cli/v1.2.3", "exact"), ("release-2", "floating")),
        *(("codeql-bundle", "other"), ("café", "other")),
    ],
)
def test_the_kind_of_a_tag_is_read_in_its_name(tag: str, kind: str) -> None:
    assert kind_of(tag, ["v4", "v4.2", "v4.2.1", "v4.3"]) == kind
