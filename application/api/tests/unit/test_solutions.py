# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The solutions of this repository: they make a package, and they are the free ones."""

import re
from pathlib import Path

import pytest

from vps_api.chevetre.package import build, read

SOLUTIONS = Path(__file__).parents[3] / "solutions"


@pytest.mark.parametrize(
    "directory", sorted(SOLUTIONS.iterdir()), ids=lambda path: path.name
)
def test_a_solution_of_this_repository_is_free_and_complete(
    directory: Path, tmp_path: Path
) -> None:
    with build(directory, tmp_path).open("rb") as file:
        package = read(file)

    # This repository is public: what is sold can never be in it.
    assert package.description.free
    assert package.description.slug == directory.name
    names = {page.slug for page in package.docs}
    for page in package.docs:
        for link in re.findall(r"\]\(([\w-]+)\.md\)", page.text):
            assert link in names
