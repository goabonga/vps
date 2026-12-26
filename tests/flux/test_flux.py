# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the flux role, in a real cluster that the k3s and cilium roles run.

Flux follows a repository that the host serves, with commits signed by keys made here.
"""

import json
import time

import pytest
from served import PORT, eventually, serve

NAMESPACE = "-n flux-system"


class Cluster:
    def __init__(self, host):
        self.host = host

    def run(self, command):
        return self.host.run(f"/usr/local/bin/k3s kubectl {command}")

    def kubectl(self, command):
        return self.host.check_output(f"/usr/local/bin/k3s kubectl {command}")

    def get(self, what):
        return json.loads(self.kubectl(f"get {what} -o json"))

    def value(self):
        """What the cluster has from the repository, nothing when it has nothing."""
        found = self.kubectl("-n default get configmap fluxtest --ignore-not-found -o jsonpath='{.data.value}'")
        return found.strip("'")

    def reason(self):
        """Why the repository is refused, nothing when it is accepted."""
        conditions = self.get(f"{NAMESPACE} gitrepository cluster").get("status", {}).get("conditions", [])
        return next((c["message"] for c in conditions if c["type"] == "Ready" and c["status"] == "False"), "")

    def refresh(self):
        """Looks at the repository now instead of at the next interval."""
        now = time.time_ns()
        for kind in ("gitrepository", "kustomization"):
            self.kubectl(f"{NAMESPACE} annotate {kind} cluster reconcile.fluxcd.io/requestedAt={now} --overwrite")


@pytest.fixture(scope="module")
def flux(run_role, without_cluster, flux_files):
    def run(check=False, **options):
        return run_role("flux", {"flux_enabled": True, **flux_files, **options}, check=check)

    return run


@pytest.fixture(scope="module")
def cluster(run_role, without_cluster, cilium_files, flux):
    assert not run_role("k3s", {"k3s_enabled": True}).failed
    assert not run_role("cilium", {"cilium_enabled": True, **cilium_files}).failed
    run = flux()
    assert not run.failed
    assert run.changed == 1
    return Cluster(without_cluster)


@pytest.fixture(scope="module")
def repository(cluster):
    with serve(cluster.host) as repository:
        yield repository


@pytest.fixture(scope="module")
def followed(cluster, repository, flux):
    """The options that make Flux follow the repository, once it does."""
    keys = [repository.key("trusted")]
    repository.key("stranger")
    repository.commit("first")
    repository.commit("elsewhere", directory="other")
    jsonpath = "jsonpath='{.items[0].status.addresses[?(@.type==\"InternalIP\")].address}'"
    address = cluster.kubectl(f"get nodes -o {jsonpath}").strip("'")
    options = {
        "flux_repository": f"http://{address}:{PORT}/repository/.git",
        "flux_path": "wanted",
        "flux_public_keys": keys,
    }
    run = flux(**options)
    assert not run.failed
    assert run.changed == 1
    assert eventually(lambda: cluster.value() == "first"), cluster.reason()
    return options


# The tests that need a host without a cluster come first.


def test_does_nothing_unless_enabled(flux):
    run = flux(flux_enabled=False)
    assert not run.failed
    assert run.changed == 0


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"flux_url": "https://ghcr.io/fluxcd"}, "flux_url must be the address"),
        ({"flux_digest": "latest"}, "flux_digest must be the digest"),
        ({"flux_repository": "https://user:password@example.com/a"}, "without credentials"),
        ({"flux_repository": "https://example.com/a", "flux_path": "../a"}, "flux_path a directory"),
        ({"flux_repository": "https://example.com/a", "flux_path": "a"}, "must hold the public PGP keys"),
        (
            {
                "flux_repository": "https://example.com/a",
                "flux_path": "a",
                "flux_public_keys": ["-----BEGIN PGP PRIVATE KEY BLOCK-----"],
            },
            "must hold the public PGP keys",
        ),
    ],
    ids=["address", "digest", "credentials", "path", "no key", "private key"],
)
def test_refuses_an_invalid_variable(flux, options, message):
    run = flux(**options)
    assert run.failed
    assert run.changed == 0
    assert run.says(message)


def test_check_mode_works_before_the_cluster_exists(flux):
    options = {
        "flux_repository": "https://example.com/a",
        "flux_path": "a",
        "flux_public_keys": ["-----BEGIN PGP PUBLIC KEY BLOCK-----"],
    }
    run = flux(check=True, **options)
    assert not run.failed
    # Flux, and what it follows.
    assert run.changed == 2


def test_runs_only_what_is_needed(cluster, flux):
    deployments = cluster.get(f"{NAMESPACE} deployments")["items"]
    names = {item["metadata"]["name"] for item in deployments}
    assert names == {"source-controller", "kustomize-controller", "helm-controller"}
    # Each event sent to a controller that is not there would cost 15 seconds.
    assert "notification-controller" not in json.dumps([item["spec"]["template"] for item in deployments])
    run = flux()
    assert not run.failed
    assert run.changed == 0
    assert cluster.host.run("ls -d /tmp/*.flux /root/.ansible/tmp/*.flux").stdout == ""


def test_installs_what_is_missing(cluster, flux):
    cluster.kubectl(f"{NAMESPACE} delete deployment helm-controller")
    assert flux(check=True).changed == 1
    assert not flux().failed
    assert cluster.run(f"{NAMESPACE} get deployment helm-controller").rc == 0


def test_leaves_the_installed_release_alone_unless_asked_to_repair(cluster, flux):
    """Flux upgrades itself: the role must not put an older release back."""
    image = "jsonpath='{.spec.template.spec.containers[0].image}'"
    read = f"{NAMESPACE} get deployment helm-controller -o {image}"
    wanted = cluster.kubectl(read)
    broken = "example.invalid/flux:none"
    cluster.kubectl(f"{NAMESPACE} set image deployment/helm-controller manager={broken}")
    run = flux()
    assert not run.failed
    assert run.changed == 0
    assert broken in cluster.kubectl(read)
    assert flux(check=True, flux_repair=True).changed == 1
    assert not flux(flux_repair=True).failed
    assert cluster.kubectl(read) == wanted


def test_applies_the_directory_and_follows_its_changes(cluster, repository, followed):
    repository.commit("second")
    cluster.refresh()
    assert eventually(lambda: cluster.value() == "second"), cluster.reason()
    # What nobody asked for in the cluster is undone.
    cluster.kubectl('-n default patch configmap fluxtest -p \'{"data":{"value":"by-hand"}}\'')
    cluster.refresh()
    assert eventually(lambda: cluster.value() == "second")
    repository.commit(None)
    cluster.refresh()
    assert eventually(lambda: cluster.value() == "")


@pytest.mark.parametrize("signer", [None, "stranger"], ids=["not signed", "another key"])
def test_refuses_a_commit_that_no_given_key_signed(cluster, repository, followed, signer):
    repository.commit("trusted")
    cluster.refresh()
    assert eventually(lambda: cluster.value() == "trusted")
    repository.commit("refused", signer=signer)
    cluster.refresh()
    assert eventually(lambda: cluster.reason() != "")
    assert "signature" in cluster.reason()
    assert cluster.value() == "trusted"
    repository.commit("trusted-again")
    cluster.refresh()
    assert eventually(lambda: cluster.value() == "trusted-again")


def test_stays_at_the_given_tag(cluster, repository, followed, flux):
    repository.commit("version-1")
    repository.tag("test-v1")
    repository.commit("version-2")
    repository.tag("test-v2")
    try:
        for version in ("1", "2", "1"):
            assert flux(**followed, flux_tag=f"test-v{version}").changed == 1
            cluster.refresh()
            assert eventually(lambda version=version: cluster.value() == f"version-{version}"), cluster.reason()
    finally:
        assert not flux(**followed).failed


def test_puts_back_what_somebody_changed(cluster, followed, flux):
    run = flux(**followed)
    assert not run.failed
    assert run.changed == 0
    cluster.kubectl(
        f'{NAMESPACE} patch gitrepository cluster --type=json -p \'[{{"op":"remove","path":"/spec/verify"}}]\''
    )
    assert flux(check=True, **followed).changed == 1
    assert flux(**followed).changed == 1
    assert cluster.get(f"{NAMESPACE} gitrepository cluster")["spec"]["verify"]["mode"] == "HEAD"
