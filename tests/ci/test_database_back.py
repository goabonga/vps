# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of scripts/database-back.py, in a repository of their own. They need no host."""

import sys
from pathlib import Path

import pytest
import yaml

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "database-back.py"
RELEASE = "kubernetes/components/vps-bdd/release.yaml"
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
        write(f"application/bdd/src/vps_bdd/migrations/versions/{revision}.py", text)

    def release(version, able=True):
        for name in ("bdd", "api", "run"):
            write(f"application/{name}/charts/vps-{name}/Chart.yaml", f'version: {version}\nappVersion: "{version}"\n')
            write(f"kubernetes/components/vps-{name}/source.yaml", yaml.safe_dump({"spec": {"ref": {"tag": version}}}))
        write("application/bdd/charts/vps-bdd/values.yaml", "image: {}\n" + ("goBack:\n  revision: ''\n" if able else ""))
        write(RELEASE, "spec:\n  values:\n    mtls:\n      enabled: true\n")
        clone("git", "add", "--all")
        clone("git", "commit", "--quiet", "-m", version)
        for name in ("bdd", "api", "run"):
            clone("git", "tag", f"{name}-v{version}")
            clone("git", "tag", f"chart-{name}-v{version}")
        clone("git", "tag", f"kubernetes-v{version}")

    def deployed(version):
        """What production runs."""
        clone("git", "update-ref", "refs/remotes/origin/kubernetes/production", f"kubernetes-v{version}")

    def run(tag="kubernetes-v0.1.0", dry="false", lose="false"):
        done = clone(sys.executable, str(SCRIPT), "production", tag, check=False, DRY_RUN=dry, LOSE_DATA=lose)
        done.changed = clone("git", "status", "--porcelain")
        return done

    migration("aaa", None)
    release("0.1.0")
    deployed("0.1.0")
    run.migration, run.release, run.deployed = migration, release, deployed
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
