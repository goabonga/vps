# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""What the collection needs comes from GitHub, at a fixed commit: Ansible Galaxy may be down."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_every_dependency_is_pinned_to_a_commit():
    needed = yaml.safe_load((ROOT / "galaxy.yml").read_text())["dependencies"]
    pinned = yaml.safe_load((ROOT / "requirements.yml").read_text())["collections"]
    names = {re.fullmatch(r"https://github\.com/ansible-collections/([a-z.]+)\.git", one["name"])[1] for one in pinned}
    assert names == needed.keys()
    assert all(one["type"] == "git" and re.fullmatch("[0-9a-f]{40}", one["version"]) for one in pinned)
