# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of scripts/database-back.py, in a repository of their own. They need no host."""

import sys
from pathlib import Path

import pytest
import yaml

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "database-back.py"
RELEASE = "kubernetes/components/vps-bdd/release.yaml"
ACCOUNTS = "kubernetes/components/vps-auth/release.yaml"
MIGRATION = """revision: str = "{revision}"
down_revision: str | None = {before!r}
breaks: dict[str, str] = {breaks!r}
loses: list[str] = {loses!r}
irreversible: str = {irreversible!r}
raise SystemExit("a migration is read, never run")
"""


@pytest.fixture
def repository(clone):
    """Two releases of kubernetes/ and of the images that they install. The second one has two more migrations."""

    def write(name, text):
        (clone.directory / name).parent.mkdir(parents=True, exist_ok=True)
        (clone.directory / name).write_text(text)

    def migration(revision, before, breaks=(), loses=(), irreversible=""):
        text = MIGRATION.format(
            revision=revision, before=before, breaks=dict(breaks), loses=list(loses), irreversible=irreversible
        )
        for name in ("bdd", "auth"):
            write(f"application/{name}/src/vps_{name}/migrations/versions/{revision}.py", text)

    def release(version, able=True):
        for name in ("bdd", "api", "run", "auth"):
            write(f"application/{name}/charts/vps-{name}/Chart.yaml", f'version: {version}\nappVersion: "{version}"\n')
            write(f"kubernetes/components/vps-{name}/source.yaml", yaml.safe_dump({"spec": {"ref": {"tag": version}}}))
        write("application/bdd/charts/vps-bdd/values.yaml", "image: {}\n" + ("goBack:\n  revision: ''\n" if able else ""))
        write(ACCOUNTS, "spec:\n  postRenderers:\n    - kustomize:\n        patches:\n          - patch: another\n  values:\n    issuer: one\n")
        write(RELEASE, "spec:\n  values:\n    mtls:\n      enabled: true\n")
        clone("git", "add", "--all")
        clone("git", "commit", "--quiet", "-m", version)
        for name in ("bdd", "api", "run", "auth"):
            clone("git", "tag", f"{name}-v{version}")
            clone("git", "tag", f"chart-{name}-v{version}")
        clone("git", "tag", f"kubernetes-v{version}")

    def deployed(version):
        """What production runs."""
        clone("git", "update-ref", "refs/remotes/origin/kubernetes/production", f"kubernetes-v{version}")

    def run(tag="kubernetes-v0.1.0", dry="false", lose="false", database="bdd"):
        done = clone(sys.executable, str(SCRIPT), database, "production", tag, check=False, DRY_RUN=dry, LOSE_DATA=lose)
        done.changed = clone("git", "status", "--porcelain")
        return done

    migration("aaa", None)
    release("0.1.0")
    deployed("0.1.0")
    run.migration, run.release, run.deployed = migration, release, deployed

    def accounts(version):
        """The services go back: main runs the earlier image again."""
        clone("git", "checkout", "--quiet", f"kubernetes-v{version}", "--", "kubernetes/components/vps-auth")
        clone("git", "commit", "--quiet", "-m", "back")

    run.accounts = accounts
    run.patches = lambda: yaml.safe_load((clone.directory / ACCOUNTS).read_text())["spec"]["postRenderers"][0]["kustomize"]["patches"]
    run.values = lambda: yaml.safe_load((clone.directory / RELEASE).read_text())["spec"]["values"]
    return run


def test_names_the_revision_of_the_release_and_the_chart_that_goes_there(repository):
    repository.migration("bbb", "aaa")
    repository.migration("ccc", "bbb")
    repository.release("0.2.0")
    done = repository()
    assert done.returncode == 0, done.stderr
    assert done.stdout.index("ccc.py") < done.stdout.index("bbb.py") and "aaa.py" not in done.stdout
    assert repository.values() == {"goBack": {"revision": "aaa", "from": "0.2.0"}, "mtls": {"enabled": True}}
    again = repository()
    assert again.returncode == 1 and "already goes back" in again.stderr


def test_data_are_only_lost_once_somebody_accepts_it(repository):
    repository.migration("bbb", "aaa", breaks={"remove column link.title": "not read"}, loses=["column link.note"])
    repository.release("0.2.0")
    shown = repository(dry="true")
    assert shown.returncode == 0 and not shown.changed
    assert "EMPTY" in shown.stdout and "column link.title" in shown.stdout
    assert "LOST" in shown.stdout and "column link.note" in shown.stdout
    for lose in ("false", "", "True"):
        done = repository(lose=lose)
        assert done.returncode == 1 and "lose_data" in done.stderr and not done.changed
    assert repository(lose="true").returncode == 0
    assert repository.values()["goBack"]["revision"] == "aaa"


def test_a_migration_that_cannot_be_undone_stops_it(repository):
    repository.migration("bbb", "aaa", irreversible="the hashes cannot be read")
    repository.release("0.2.0")
    done = repository(lose="true")
    assert done.returncode == 1 and "the hashes cannot be read" in done.stderr and not done.changed


def test_the_services_go_back_first(repository):
    repository.migration("bbb", "aaa")
    repository.release("0.2.0")
    repository.deployed("0.2.0")
    done = repository()
    assert done.returncode == 1 and "vps-api still runs with the newer tables" in done.stderr and not done.changed


def test_the_same_tables_are_not_the_cause(repository):
    repository.release("0.2.0")
    done = repository()
    assert done.returncode == 1 and "did not change" in done.stderr


def test_a_chart_that_cannot_go_back_is_refused(repository):
    repository.migration("bbb", "aaa")
    repository.release("0.2.0", able=False)
    done = repository()
    assert done.returncode == 1 and "0.2.0 of the chart cannot go back" in done.stderr and not done.changed


def test_the_tables_of_the_accounts_go_back_before_the_earlier_image_starts(repository):
    repository.migration("bbb", "aaa", loses=["table waiting_email"])
    repository.release("0.2.0")
    repository.accounts("0.1.0")
    assert "lose_data" in repository(database="auth").stderr
    done = repository(database="auth", lose="true")
    assert done.returncode == 0, done.stderr
    assert "bbb.py" in done.stdout and "table waiting_email" in done.stdout
    other, written = repository.patches()
    assert other == {"patch": "another"}
    test, *steps = yaml.safe_load(written["patch"])
    # Another image than the one of today refuses it.
    assert (test["op"], test["value"]) == ("test", "ghcr.io/goabonga/vps-auth:0.1.0")
    assert "ghcr.io/goabonga/vps-auth:0.2.0" in [step.get("value") for step in steps]
    assert 'main(["downgrade", "aaa"])' in steps[-1]["value"][0]
    again = repository(database="auth", lose="true")
    assert again.returncode == 1 and "already goes back" in again.stderr


def test_the_accounts_go_back_before_their_tables(repository):
    repository.migration("bbb", "aaa")
    repository.release("0.2.0")
    # In main, then in production.
    assert "does not run the vps-auth of this release" in repository(database="auth").stderr
    repository.accounts("0.1.0")
    repository.deployed("0.2.0")
    done = repository(database="auth")
    assert "vps-auth still runs with the newer tables" in done.stderr and not done.changed
