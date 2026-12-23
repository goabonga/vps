# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of scripts/plan-branch.sh, with a repository and a key made for them."""

import os
import subprocess
import tempfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "plan-branch.sh"
SIGNER = "Test <test@example.com>"
PASSPHRASE = "a passphrase"


@pytest.fixture
def keyring():
    # Short: the path of the socket of the agent has a maximum length.
    with tempfile.TemporaryDirectory(dir="/tmp") as directory:
        environment = {**os.environ, "GNUPGHOME": directory}

        def gpg(*arguments):
            command = ["gpg", "--batch", "--pinentry-mode=loopback", f"--passphrase={PASSPHRASE}", *arguments]
            return subprocess.run(command, env=environment, capture_output=True, text=True, check=True).stdout

        gpg("--quick-generate-key", SIGNER, "ed25519", "sign", "never")
        yield environment, gpg("--armor", "--export-secret-keys")
        subprocess.run(["gpgconf", "--kill", "gpg-agent"], env=environment, check=True)


@pytest.fixture
def repository(tmp_path):
    """Runs git in a clone whose main is two commits ahead of the branch "deployed"."""
    empty = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
    author = {f"GIT_{who}_{what}": "someone" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}
    clone = tmp_path / "clone"

    def run(*command, **environment):
        variables = {**os.environ, **empty, **author, **environment}
        done = subprocess.run(command, cwd=clone, env=variables, capture_output=True, text=True, check=True)
        return done.stdout.strip()

    clone.mkdir()
    run("git", "init", "--quiet", "--bare", str(tmp_path / "origin"))
    run("git", "init", "--quiet", "--initial-branch=main")
    run("git", "remote", "add", "origin", str(tmp_path / "origin"))
    for number in range(3):
        (clone / "file").write_text(str(number))
        run("git", "add", "file")
        run("git", "commit", "--quiet", "--message", f"change {number}")
    run("git", "push", "--quiet", "origin", "main~2:refs/heads/deployed")
    return run


def test_the_branch_is_one_signed_commit_on_what_is_deployed(repository, keyring):
    environment, key = keyring
    for _ in range(2):  # The branch does not exist, then it does.
        command = [str(SCRIPT), "deployed", "plan", "main", "deploy it"]
        repository(*command, GPG_PRIVATE_KEY=key, GPG_PASSPHRASE=PASSPHRASE)
        repository("git", "fetch", "--quiet", "origin")
        assert repository("git", "log", "--format=%s", "origin/deployed..origin/plan") == "deploy it"
        assert repository("git", "diff", "main", "origin/plan") == ""
        shown = repository("git", "log", "-1", "--format=%G? %cn <%ce>", "origin/plan", **environment)
        assert shown in (f"G {SIGNER}", f"U {SIGNER}")


def test_a_key_is_not_required(repository):
    repository(str(SCRIPT), "deployed", "plan", "main", "deploy it")
    assert repository("git", "ls-remote", "origin", "refs/heads/plan")
