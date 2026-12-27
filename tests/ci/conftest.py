# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""A key and repositories for the tests of the scripts of the pipelines. They need no host."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

# Some scripts are modules that others import.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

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
        # By default the agent makes each use of the key take a tenth of a second, against who guesses.
        Path(directory, "gpg-agent.conf").write_text("s2k-count 65536\n")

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


# Keeps issues and pull requests in a file, as GitHub does.
GH = """#!/usr/bin/env python3
import json, os, pathlib, sys
path = pathlib.Path(os.environ["GH_STATE"])
state = json.loads(path.read_text())
what, action, *arguments = sys.argv[1:]
options = dict(one[2:].partition("=")[::2] for one in arguments if one.startswith("--"))
number = next((int(one) for one in arguments if one.isdigit()), None)
found = next((one for one in state[what] if one["number"] == number), None)
body = sys.stdin.read() if "body-file" in options else None
if action == "list":
    print(json.dumps([one for one in reversed(state[what]) if one.get("head") == options.get("head")]))
    sys.exit()
state["calls"].append([what, action])
if action == "create":
    number = 1 + len(state["issue"]) + len(state["pr"])
    new = {"number": number, "title": options["title"], "body": body, "state": "OPEN"}
    if what == "pr":
        new |= {"head": options["head"], "isDraft": "draft" in options, "isCrossRepository": False}
    else:
        new |= {"stateReason": ""}
    state[what].append(new)
    print(f"https://github.com/owner/name/{what}/{number}")
elif action == "edit":
    found |= {"body": body, "title": options.get("title", found["title"])}
elif action == "ready":
    found["isDraft"] = "undo" in options
elif action == "close":
    found |= {"state": "CLOSED"} | ({"stateReason": "COMPLETED"} if what == "issue" else {})
elif action == "comment":
    state["comments"].append(body)
path.write_text(json.dumps(state))
"""


@pytest.fixture
def github(clone, keyring, tmp_path, monkeypatch):
    """The clone, a key that signs, and a gh that keeps what it is asked to write."""
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "gh").write_text(GH)
    (tmp_path / "bin" / "gh").chmod(0o755)
    file = tmp_path / "github.json"
    file.write_text(json.dumps({"issue": [], "pr": [], "comments": [], "calls": []}))
    # The agent then keeps the passphrase for git, as in the pipelines.
    unlock = ("--pinentry-mode=loopback", f"--passphrase={keyring.passphrase}", "--sign", "--output=/dev/null")
    clone("gpg", "--batch", "--yes", *unlock, "/dev/null", **keyring.environment)
    for name, value in {"signingkey": "test@example.com", "name": "Test", "email": "test@example.com"}.items():
        clone("git", "config", f"user.{name}", value)
    environment = {
        "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}",
        "GH_STATE": str(file),
        "GNUPGHOME": keyring.environment["GNUPGHOME"],
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
    }
    for name, value in environment.items():
        monkeypatch.setenv(name, value)

    def state(**changes):
        """What GitHub holds, once the last issue or pull request was changed by somebody."""
        now = json.loads(file.read_text())
        for what, change in changes.items():
            now[what][-1] |= change
        file.write_text(json.dumps(now))
        return SimpleNamespace(**now)

    return SimpleNamespace(clone=clone, root=clone.directory, state=state)
