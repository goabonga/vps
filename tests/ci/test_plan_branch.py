# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of scripts/plan-branch.sh, with a repository and a key made for them."""

from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "plan-branch.sh"


@pytest.fixture
def repository(clone):
    """Runs git in a clone whose main is two commits ahead of the branch "deployed"."""
    for number in range(3):
        (clone.directory / "file").write_text(str(number))
        clone("git", "add", "file")
        clone("git", "commit", "--quiet", "--message", f"change {number}")
    clone("git", "push", "--quiet", "origin", "main~2:refs/heads/deployed")
    return clone


def test_the_branch_is_one_signed_commit_on_what_is_deployed(repository, keyring):
    for _ in range(2):  # The branch does not exist, then it does.
        command = [str(SCRIPT), "deployed", "plan", "main", "deploy it"]
        repository(*command, GPG_PRIVATE_KEY=keyring.key, GPG_PASSPHRASE=keyring.passphrase)
        repository("git", "fetch", "--quiet", "origin")
        assert repository("git", "log", "--format=%s", "origin/deployed..origin/plan") == "deploy it"
        assert repository("git", "diff", "main", "origin/plan") == ""
        shown = repository("git", "log", "-1", "--format=%G? %cn <%ce>", "origin/plan", **keyring.environment)
        assert shown in (f"G {keyring.signer}", f"U {keyring.signer}")


def test_a_key_is_not_required(repository):
    repository(str(SCRIPT), "deployed", "plan", "main", "deploy it")
    assert repository("git", "ls-remote", "origin", "refs/heads/plan")
