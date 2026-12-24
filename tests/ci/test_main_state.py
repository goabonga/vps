# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of scripts/main-state.sh, with a repository, a key and a gh made for them."""

import os
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "main-state.sh"
# Answers as the comparison of two commits by GitHub does, from the signatures that git reads.
GH = """#!/usr/bin/env bash
range=${3##*/compare/}
git log --format='%H %G?' "${range%%\\?*}" | while read -r sha state; do
  if [ "$state" = "N" ]; then state=unsigned; else state=valid; fi
  printf '%s\\t%s\\n' "$sha" "$state"
done
"""


@pytest.fixture
def main(clone, keyring, tmp_path):
    """Main with a signed release, and what its pipeline does."""
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "gh").write_text(GH)
    (tmp_path / "bin" / "gh").chmod(0o755)
    # The agent then keeps the passphrase for git, as in the pipelines.
    unlock = ("--pinentry-mode=loopback", f"--passphrase={keyring.passphrase}", "--sign", "--output=/dev/null")
    clone("gpg", "--batch", "--yes", *unlock, "/dev/null", **keyring.environment)
    clone("git", "config", "user.signingkey", "test@example.com")

    def commit(message, sign=False):
        path = clone.directory / message.replace(" ", "-").replace("(", "").replace(")", "")
        path.write_text(message)
        clone("git", "add", path.name)
        clone("git", "commit", "--quiet", "--message", message, *["-S"] * sign, **keyring.environment)
        return clone("git", "rev-parse", "HEAD")

    def push():
        clone("git", "push", "--quiet", "--force", "--tags", "origin", "HEAD:refs/heads/main")

    def state(commit, *options, check=True):
        path = f"{tmp_path / 'bin'}:{os.environ['PATH']}"
        environment = {**keyring.environment, "PATH": path, "GITHUB_REPOSITORY": "owner/name"}
        return clone(str(SCRIPT), commit, *options, check=check, **environment)

    clone.commit, clone.push, clone.state, clone.keyring = commit, push, state, keyring
    commit("chore(release) bump collection", sign=True)
    clone("git", "tag", "collection-v1.0.0")
    push()
    return clone


def signatures(main):
    main("git", "fetch", "--quiet", "origin")
    log = main("git", "log", "--reverse", "--format=%G? %s", "collection-v1.0.0..origin/main", **main.keyring.environment)
    return [line.replace("U ", "G ", 1) for line in log.splitlines()]


def test_signed_commits_are_ready(main):
    head = main.commit("feat add", sign=True)
    main.push()
    assert main.state(head) == "ready"
    assert main.state(head, "--sign") == "ready"


def test_unsigned_commits_are_signed_and_start_the_pipeline_again(main):
    main.commit("feat first", sign=True)
    main.commit("feat second")
    head = main.commit("feat third")
    main.push()
    assert main.state(head) == "unsigned"
    assert signatures(main) == ["G feat first", "N feat second", "N feat third"]
    assert main.state(head, "--sign") == "unsigned"
    assert signatures(main) == ["G feat first", "G feat second", "G feat third"]
    assert main("git", "diff", head, "origin/main") == ""

    moved = main("git", "rev-parse", "origin/main")
    assert main.state(moved, "--sign") == "ready"
    # The run of the first push, if it is still there.
    assert main.state(head, "--sign") == "superseded"


def test_the_last_push_signs_the_commits_of_the_previous_ones(main):
    first = main.commit("feat first")
    last = main.commit("feat second")
    main.push()
    assert main.state(first, "--sign") == "superseded"
    assert main.state(last, "--sign") == "unsigned"
    assert signatures(main) == ["G feat first", "G feat second"]


def test_the_record_of_a_deployment_does_not_supersede_a_commit(main):
    head = main.commit("feat add", sign=True)
    main.commit("chore(release): bump ansible-production 1.0.0 -> 1.0.1", sign=True)
    main("git", "tag", "ansible-production-v1.0.1")
    main.push()
    assert main.state(head, "--sign") == "ready"


def test_a_recorded_deployment_is_not_rewritten(main):
    head = main.commit("feat add")
    main.commit("chore(release): bump ansible-production 1.0.0 -> 1.0.1", sign=True)
    main("git", "tag", "ansible-production-v1.0.1")
    main.push()
    before = main("git", "rev-parse", "HEAD")
    done = main.state(head, "--sign", check=False)
    assert done.returncode == 1
    assert "ansible-production-v1.0.1" in done.stderr
    main("git", "fetch", "--quiet", "origin")
    assert main("git", "rev-parse", "origin/main") == before


def test_a_push_during_the_signature_wins(main, tmp_path):
    head = main.commit("feat add")
    main.push()
    newer = main("git", "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "feat newer")
    main("git", "push", "--quiet", "origin", f"{newer}:refs/heads/newer")
    hook = tmp_path / "origin" / "hooks" / "pre-receive"
    # Refuses the push as a lease that is lost would, once main has moved.
    hook.write_text(f"#!/bin/sh\nunset GIT_QUARANTINE_PATH\ngit update-ref refs/heads/main {newer}\nexit 1\n")
    hook.chmod(0o755)
    assert main.state(head, "--sign") == "superseded"
    main("git", "fetch", "--quiet", "origin")
    assert main("git", "rev-parse", "origin/main") == newer
