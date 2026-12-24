# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of scripts/pending-plans.sh, with the components of this repository."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "pending-plans.sh"
DEPLOYED = ("ansible/production", "kubernetes/production", "terragrunt/production")
ALL = ["ansible-plan", "kubernetes-plan", "terragrunt-plan"]


@pytest.fixture
def repository(clone):
    """Everything is deployed. Gives what plans after commits that change files."""
    listed = ["git", "ls-files", "--cached", "--others", "--exclude-standard", "*multicz*.toml"]
    for name in subprocess.run(listed, cwd=ROOT, stdout=subprocess.PIPE, text=True, check=True).stdout.splitlines():
        (clone.directory / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, clone.directory / name)

    def commit(message, *paths):
        for path in paths:
            (clone.directory / path).parent.mkdir(parents=True, exist_ok=True)
            with (clone.directory / path).open("a") as file:
                file.write("change\n")
        clone("git", "add", "--all")
        clone("git", "commit", "--quiet", "--message", message)

    def plans():
        return clone(str(SCRIPT)).splitlines()

    commit("chore: start", "README.md")
    clone("git", "push", "--quiet", "origin", *[f"HEAD:refs/heads/{branch}" for branch in DEPLOYED])
    clone("git", "fetch", "--quiet", "origin")
    clone.commit, clone.plans = commit, plans
    return clone


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        # What a deployment ships, and its own settings.
        ("roles/ssh/tasks/main.yml", ["ansible-plan"]),
        ("inventories/production/group_vars/all/main.yml", ["ansible-plan"]),
        ("kubernetes/components/redis/release.yaml", ["kubernetes-plan"]),
        ("infra/modules/vps/main.tf", ["terragrunt-plan"]),
        ("infra/ovh/root.hcl", ["terragrunt-plan"]),
        ("infra/configs/production/config.yaml", ["terragrunt-plan"]),
        # The images are deployed by the digest that kubernetes/ names.
        ("application/api/src/vps_api/main.py", []),
        # Documents: nothing runs them.
        ("isms/documents/ISMS-CTX.typ", []),
        ("isms/data/risks.yaml", []),
        ("isms/register.yaml", []),
        # Run by hand.
        ("infra/modules/bootstrap/main.tf", []),
        ("inventories/development/group_vars/all/main.yml", []),
        ("tests/ssh/test_ssh.py", []),
        (".github/workflows/ci.yml", []),
    ],
)
def test_plans_only_what_a_change_deploys(repository, path, expected):
    repository.commit("fix: change", path)
    assert repository.plans() == expected


def test_plans_until_it_is_deployed(repository):
    repository.commit("fix: change", "roles/ssh/tasks/main.yml", "kubernetes/README.md")
    repository.commit("docs: change", "README.md")
    assert repository.plans() == ["ansible-plan", "kubernetes-plan"]
    repository.commit("chore(release): bump ansible-production", "inventories/production/CHANGELOG.md")
    repository("git", "push", "--quiet", "origin", "HEAD:refs/heads/ansible/production")
    repository("git", "fetch", "--quiet", "origin")
    assert repository.plans() == ["kubernetes-plan"]


def test_an_environment_that_was_never_deployed_plans(repository):
    for branch in DEPLOYED:
        repository("git", "push", "--quiet", "origin", "--delete", branch)
    repository("git", "fetch", "--quiet", "--prune", "origin")
    assert repository.plans() == ALL
