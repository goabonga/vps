# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of scripts/go-back.sh, in a repository of their own. They need no host."""

import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "go-back.sh"
FILES = "kubernetes/components/vps-api"
GH = """#!/usr/bin/env python3
import json, os, sys
open(os.environ["GH_CALLS"], "a").write(json.dumps(sys.argv[1:]) + "\\n")
"""


@pytest.fixture
def repository(clone, keyring, tmp_path):
    """A release, then another one that changes, adds and removes files of a component."""
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "gh").write_text(GH)
    (tmp_path / "bin" / "gh").chmod(0o755)
    # The agent then keeps the passphrase for git, as in the pipelines.
    unlock = ("--pinentry-mode=loopback", f"--passphrase={keyring.passphrase}", "--sign", "--output=/dev/null")
    clone("gpg", "--batch", "--yes", *unlock, "/dev/null", **keyring.environment)
    clone("git", "config", "user.signingkey", "test@example.com")

    def release(tag, **files):
        directory = clone.directory / FILES
        directory.mkdir(parents=True, exist_ok=True)
        for path in directory.iterdir():
            path.unlink()
        for name, content in files.items():
            (directory / f"{name}.yaml").write_text(content)
        clone("git", "add", "--all")
        clone("git", "commit", "--quiet", "--allow-empty", "-m", tag)
        clone("git", "tag", tag)

    release("kubernetes-v0.1.0", release="one", removed="one")
    (clone.directory / "other").write_text("stays")
    release("kubernetes-v0.2.0", release="two", added="two")
    clone("git", "push", "--quiet", "origin", "main")

    def go_back(component="vps-api", tag="kubernetes-v0.1.0", dry="false"):
        calls = tmp_path / "calls"
        calls.write_text("")
        path = {**keyring.environment, "GH_CALLS": str(calls)}
        asked = {"ENVIRONMENT": "production", "LOSE_DATA": "true"}
        path["PATH"] = f"{tmp_path / 'bin'}:{path['PATH']}"
        done = clone(str(SCRIPT), component, tag, check=False, DRY_RUN=dry, **asked, **path)
        done.calls = [json.loads(line) for line in calls.read_text().splitlines()]
        return done

    go_back.git = lambda *arguments: clone("git", *arguments, **keyring.environment)
    go_back.root = clone.directory
    return go_back


def test_opens_a_signed_change_that_multicz_releases(repository):
    done = repository()
    assert done.returncode == 0, done.stdout + done.stderr
    subject = "revert(kubernetes): go back to the vps-api of kubernetes-v0.1.0"
    repository.git("fetch", "--quiet", "origin")
    assert repository.git("log", "-1", "--format=%s%b", "origin/go-back/vps-api") == subject
    assert repository.git("log", "-1", "--format=%G?", "origin/go-back/vps-api") in ("G", "U")
    assert not repository.git("diff", "kubernetes-v0.1.0", "origin/go-back/vps-api", "--", FILES)
    assert repository.git("diff", "--name-only", "main", "origin/go-back/vps-api").split() == [
        f"{FILES}/added.yaml",
        f"{FILES}/release.yaml",
        f"{FILES}/removed.yaml",
    ]
    ((*command, _body),) = done.calls
    assert command == ["pr", "create", "--base", "main", "--head", "go-back/vps-api", "--title", subject, "--body"]


def test_a_dry_run_opens_nothing(repository):
    for dry in ("true", ""):
        done = repository(dry=dry)
        assert done.returncode == 0
        assert "release.yaml" in done.stdout
        assert not done.calls and not repository.git("ls-remote", "origin", "refs/heads/go-back/*")


@pytest.mark.parametrize(
    ("asked", "message"),
    [
        ({"tag": "kubernetes-v9.9.9"}, "no such release"),
        ({"component": "grafana"}, "no such component"),
        ({"tag": "kubernetes-v0.2.0"}, "did not change"),
    ],
)
def test_refuses_what_it_cannot_do(repository, asked, message):
    done = repository(**asked)
    assert done.returncode == 1 and message in done.stdout
    assert not done.calls


def test_never_writes_over_a_branch(repository):
    repository.git("push", "--quiet", "origin", "main:refs/heads/go-back/vps-api")
    done = repository()
    assert done.returncode == 1 and "exists already" in done.stdout
    assert not done.calls


@pytest.mark.parametrize(("component", "database"), [("vps-bdd", "bdd"), ("vps-auth-tables", "auth")])
def test_the_tables_go_back_with_their_last_image(repository, component, database):
    """Its source stays: only what database-back.py wrote is in the pull request."""
    root = repository.root
    (root / "scripts").mkdir()
    (root / "scripts/database-back.py").write_text(
        "import os, pathlib, sys\nprint(*sys.argv[1:], os.environ['LOSE_DATA'])\n"
        "if os.environ['DRY_RUN'] == 'false':\n    pathlib.Path('kubernetes/components/vps-' + sys.argv[1] + '/release.yaml').write_text('back')\n"
    )
    for tag, content in (("kubernetes-v1.0.0", "one"), ("kubernetes-v1.1.0", "two")):
        (root / f"kubernetes/components/vps-{database}").mkdir(exist_ok=True)
        (root / f"kubernetes/components/vps-{database}/release.yaml").write_text(content)
        (root / f"kubernetes/components/vps-{database}/source.yaml").write_text(content)
        repository.git("add", "--all")
        repository.git("commit", "--quiet", "-m", tag)
        repository.git("tag", tag)
    done = repository(component, "kubernetes-v1.0.0", dry="true")
    assert done.returncode == 0 and f"{database} production kubernetes-v1.0.0 true" in done.stdout and not done.calls
    done = repository(component, "kubernetes-v1.0.0")
    assert done.returncode == 0, done.stdout + done.stderr
    changed = repository.git("diff", "--name-only", "main", f"go-back/{component}")
    assert changed == f"kubernetes/components/vps-{database}/release.yaml" and len(done.calls) == 1


def test_the_accounts_only_go_back_to_what_starts_on_newer_tables(repository):
    """The first release of the accounts does not."""
    root = repository.root
    (root / "kubernetes/components/vps-auth").mkdir()
    for tag, content in (("kubernetes-v1.0.0", "old"), ("kubernetes-v1.1.0", "newer than this image"), ("kubernetes-v1.2.0", "last")):
        (root / "kubernetes/components/vps-auth/release.yaml").write_text(content)
        repository.git("add", "--all")
        repository.git("commit", "--quiet", "-m", tag)
        repository.git("tag", tag)
    done = repository(tag="kubernetes-v1.0.0", component="vps-auth")
    assert done.returncode == 1 and "do not start on newer tables" in done.stdout
    done = repository(tag="kubernetes-v1.1.0", dry="true", component="vps-auth")
    assert done.returncode == 0, done.stdout + done.stderr
