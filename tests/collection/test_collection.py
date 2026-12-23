# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the archive of the collection. They change nothing on the host."""

import subprocess
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WRITTEN = {"FILES.json", "MANIFEST.json"}  # by ansible-galaxy


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    """The files of the archive built from the working tree."""
    output = tmp_path_factory.mktemp("collection")
    command = ["ansible-galaxy", "collection", "build", "--output-path", output]
    subprocess.run(command, cwd=ROOT, check=True)
    with tarfile.open(next(output.glob("*.tar.gz"))) as archive:
        return {member.name for member in archive if member.isfile()}


def test_it_holds_only_what_the_collection_is_made_of(files):
    top = {name.split("/")[0] for name in files} - WRITTEN
    assert top == {"CHANGELOG.md", "LICENSE", "README.md", "meta", "playbooks", "roles"}


def test_it_holds_every_file_of_the_roles_and_the_playbooks(files):
    command = ["git", "ls-files", "roles", "playbooks", "meta"]
    tracked = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    assert set(tracked) <= files
