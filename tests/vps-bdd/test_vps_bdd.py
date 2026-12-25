# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the migrations in the cluster: they run before the api, that a failure holds back."""

import json

import pytest
from served import WORK, eventually

KUBECTL = "/usr/local/bin/k3s kubectl"
COMPONENTS = f"{WORK}/repository/kubernetes/components"


class Migrations:
    def __init__(self, cluster, repository):
        self.cluster = cluster
        self.host = cluster.host
        self.repository = repository

    def query(self, sql):
        """Asks the database from inside of its pod."""
        command = f"-n postgresql exec postgresql-1 -c postgres -- psql vps -tAc \"{sql}\""
        return self.host.run(f"{KUBECTL} {command}").stdout.strip()

    def job(self):
        found = (job for job in self.cluster.get("-n vps jobs") if job["metadata"]["name"] == "vps-bdd")
        # Helm removes the one of the previous release before it makes the next one.
        return next(found, {"status": {}})

    def logs(self):
        return self.cluster.kubectl("-n vps logs job/vps-bdd")

    def api(self):
        """Changes when the api is deployed again, or restarted."""
        pods = self.cluster.get("-n vps pods -l app.kubernetes.io/name=vps-api")
        return sorted(
            (pod["metadata"]["uid"], status["name"], status["restartCount"], status["ready"])
            for pod in pods
            # A new pod has none until the node takes it.
            for status in pod["status"].get("containerStatuses", [])
        )

    def change(self, path, before, after):
        """Commits a change of a component, as a pull request does."""
        self.host.check_output(f"grep -q '{before}' {COMPONENTS}/{path}")
        self.host.check_output(f"sed -i 's|{before}|{after}|' {COMPONENTS}/{path}")

    def commit(self):
        self.repository.commit_all()
        now = '{"metadata": {"annotations": {"reconcile.fluxcd.io/requestedAt": "\'$(date +%s)\'"}}}'
        self.cluster.kubectl(f"-n flux-system patch gitrepository cluster --type=merge -p '{now}'")

    def ready(self):
        return set(self.cluster.states().values()) == {"ready"}


@pytest.fixture(scope="module")
def migrations(cluster, run_components):
    with run_components("vps-api", seconds=900) as repository:
        yield Migrations(cluster, repository)


def test_they_ran_once(migrations):
    job = migrations.job()
    assert job["status"]["succeeded"] == 1
    assert "failed" not in job["status"]
    assert "Running upgrade" in migrations.logs()
    assert migrations.query("SELECT count(*) FROM alembic_version") == "1"


def test_they_keep_within_their_limits(migrations):
    """The same command in the same pod, that says what it used."""
    template = migrations.job()["spec"]["template"]
    pod = template["spec"] | {"restartPolicy": "Never"}
    measure = (
        "import subprocess, sys; "
        "done = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head']).returncode; "
        "print(open('/sys/fs/cgroup/memory.peak').read()); sys.exit(done)"
    )
    pod["containers"][0] |= {"command": ["/usr/bin/python3", "-c", measure]}
    labels = {key: value for key, value in template["metadata"]["labels"].items() if key.startswith("app.")}
    metadata = {"name": "measure", "namespace": "vps", "labels": labels}
    content = json.dumps({"apiVersion": "v1", "kind": "Pod", "metadata": metadata, "spec": pod})
    migrations.host.check_output(f"{KUBECTL} apply -f - <<'JSON'\n{content}\nJSON")
    try:
        done = "-n vps wait pod/measure --for=jsonpath={.status.phase}=Succeeded --timeout=120s"
        migrations.cluster.kubectl(done)
        peak = int(migrations.cluster.kubectl("-n vps logs measure").split()[-1])
    finally:
        migrations.cluster.kubectl("-n vps delete pod measure")
    print(f"memory: {peak // 1024**2} MiB at most")
    assert peak < 192 * 1024**2


def test_a_failure_holds_the_api_back(migrations):
    """A release whose migrations fail, and that changes the api too."""
    before, revision = migrations.api(), migrations.query("SELECT version_num FROM alembic_version")
    assert before
    # PostgreSQL refuses this database.
    migrations.change("vps-bdd/release.yaml", "^  values:", "  values:\\n    database: {name: missing}")
    migrations.change("vps-api/release.yaml", "^  values:", "  values:\\n    podSecurityContext: {runAsGroup: 65531}")
    migrations.commit()

    def failed():
        states = migrations.cluster.states()
        return states["HelmRelease/vps-bdd"] != "ready" and "vps-bdd" in states["Kustomization/vps-api"]

    # The job is tried three times.
    assert eventually(lambda: failed() and migrations.job()["status"].get("failed") == 3, 300), (
        migrations.cluster.states(),
        migrations.job()["status"],
    )
    assert "FATAL" in migrations.logs()
    assert migrations.api() == before
    assert migrations.query("SELECT version_num FROM alembic_version") == revision

    # The next release repairs it: the api then gets its change.
    migrations.change("vps-bdd/release.yaml", "    database: {name: missing}", "    backoffLimit: 1")
    migrations.commit()
    assert eventually(lambda: migrations.api() != before, 600), migrations.cluster.states()
    assert eventually(migrations.ready, 300), migrations.cluster.states()
    assert migrations.job()["status"]["succeeded"] == 1
