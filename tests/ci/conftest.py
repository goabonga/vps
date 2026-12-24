# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""A key and repositories for the tests of the scripts of the pipelines. They need no host."""

import os
import subprocess
import tempfile
from types import SimpleNamespace

import pytest

SIGNER = "Test <test@example.com>"
PASSPHRASE = "a passphrase"


@pytest.fixture(autouse=True)
def without_git_environment(monkeypatch):
    """In a rebase or a hook, these variables name the repository of this project."""
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)


@pytest.fixture
def keyring(without_git_environment):
    """A new key, its passphrase, the environment that finds it and who it names."""
    # Short: the path of the socket of the agent has a maximum length.
    with tempfile.TemporaryDirectory(dir="/tmp") as directory:
        environment = {**os.environ, "GNUPGHOME": directory}

        def gpg(*arguments):
            command = ["gpg", "--batch", "--pinentry-mode=loopback", f"--passphrase={PASSPHRASE}", *arguments]
            return subprocess.run(command, env=environment, capture_output=True, text=True, check=True).stdout

        gpg("--quick-generate-key", SIGNER, "ed25519", "sign", "never")
        key = gpg("--armor", "--export-secret-keys")
        yield SimpleNamespace(environment=environment, key=key, passphrase=PASSPHRASE, signer=SIGNER)
        subprocess.run(["gpgconf", "--kill", "gpg-agent"], env=environment, check=True)


@pytest.fixture
def clone(tmp_path, without_git_environment):
    """Runs a command in a clone of an empty repository, whose branch is main."""
    empty = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
    author = {f"GIT_{who}_{what}": "someone" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}
    directory = tmp_path / "clone"

    def run(*command, check=True, **environment):
        variables = {**os.environ, **empty, **author, **environment}
        done = subprocess.run(command, cwd=directory, env=variables, capture_output=True, text=True, check=check)
        return done.stdout.strip() if check else done

    directory.mkdir()
    run("git", "init", "--quiet", "--bare", "--initial-branch=main", str(tmp_path / "origin"))
    run("git", "init", "--quiet", "--initial-branch=main")
    run("git", "remote", "add", "origin", str(tmp_path / "origin"))
    run.directory = directory
    return run
