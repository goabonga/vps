# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

import pytest
import tools


def test_an_archive_with_another_checksum_is_refused():
    with pytest.raises(SystemExit, match="nothing was installed"):
        tools.extract(b"something else", "0" * 64)
