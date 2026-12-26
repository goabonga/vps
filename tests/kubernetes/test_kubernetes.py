# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the kubernetes/ directory: Flux applies it to a new cluster, as in production."""

import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest
import yaml
from served import GIT, WORK

ROOT = Path(__file__).resolve().parents[2]
DIRECTORY = ROOT / "kubernetes"
ENVIRONMENTS = sorted(path.name for path in (DIRECTORY / "environments").iterdir())
MANIFESTS = "application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json"
SOURCES = [
    source
    for path in sorted(DIRECTORY.glob("components/*/source.yaml"))
    for source in yaml.safe_load_all(path.read_text())
]


def test_every_environment_applies_all_its_files():
    for environment in ENVIRONMENTS:
        directory = DIRECTORY / "environments" / environment
        listed = yaml.safe_load((directory / "kustomization.yaml").read_text())["resources"]
        assert sorted(listed) == sorted(path.name for path in directory.glob("*.yaml") if path.name != "kustomization.yaml")


def digest(url, tag):
    """The digest that a registry has for a tag, asked without an account."""
    registry, repository = url.removeprefix("oci://").split("/", 1)
    registry = {"docker.io": "registry-1.docker.io"}.get(registry, registry)
    address = f"https://{registry}/v2/{repository}/manifests/{tag}"
    headers = {"Accept": MANIFESTS}
    try:
        answer = urllib.request.urlopen(urllib.request.Request(address, headers=headers), timeout=30)
    except urllib.error.HTTPError as error:
        if error.code != 401:
            raise
        asked = dict(re.findall(r'(\w+)="([^"]*)"', error.headers["WWW-Authenticate"]))
        query = urllib.parse.urlencode({"service": asked.get("service", ""), "scope": f"repository:{repository}:pull"})
        with urllib.request.urlopen(f"{asked['realm']}?{query}", timeout=30) as token:
            headers["Authorization"] = f"Bearer {json.load(token)['token']}"
        answer = urllib.request.urlopen(urllib.request.Request(address, headers=headers), timeout=30)
    with answer:
        return answer.headers["Docker-Content-Digest"]


@pytest.mark.parametrize("source", SOURCES, ids=lambda source: source["metadata"]["name"])
def test_what_is_installed_is_what_the_tag_says(source):
    """Only the digest, or the commit, is installed: a tag changed alone would change nothing."""
    url, ref = source["spec"]["url"], source["spec"]["ref"]
    if source["kind"] == "OCIRepository":
        assert digest(url, ref["tag"]) == ref["digest"]
        return
    assert source["kind"] == "GitRepository", "a source of this kind has no digest"
    tag = f"refs/tags/{ref['tag']}"
    command = ["git", "ls-remote", url, tag, f"{tag}^{{}}"]
    found = subprocess.run(command, capture_output=True, text=True, check=True, timeout=60).stdout
    # The last line is the commit, also when the tag is an object of its own.
    assert found.splitlines()[-1].split()[0] == ref["commit"]


@pytest.fixture(scope="module")
def network(cluster):
    """The containers of Cilium before Flux takes it over."""
    selector = "-l 'app.kubernetes.io/part-of=cilium' -n kube-system"

    def read():
        pods = cluster.get(f"{selector} pods")
        return {pod["metadata"]["uid"]: [c["restartCount"] for c in pod["status"]["containerStatuses"]] for pod in pods}

    before = read()
    assert len(before) == 3  # the agent, its proxy and the operator
    return before, read


@pytest.fixture(scope="module")
def applied(cluster, network, run_components):
    """The cluster once Flux applied what every environment needs."""
    with run_components():
        yield cluster


def test_flux_applies_everything(applied):
    assert "HelmRelease/cilium" in applied.states()


def test_flux_takes_cilium_over_without_a_restart(applied, network, upgrade_from):
    if upgrade_from:
        pytest.skip("an upgrade of Cilium restarts it")
    before, read = network
    assert read() == before
    releases = applied.get("-n kube-system secrets -l owner=helm,name=cilium")
    assert max(int(item["metadata"]["labels"]["version"]) for item in releases) > 1


def test_flux_runs_only_what_is_needed(applied):
    deployments = applied.get("-n flux-system deployments")
    names = {item["metadata"]["name"] for item in deployments}
    assert names == {"source-controller", "kustomize-controller", "helm-controller"}
    assert "notification-controller" not in json.dumps([item["spec"]["template"] for item in deployments])


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_the_cluster_accepts_every_environment(applied, environment):
    directory = f"{WORK}/repository/kubernetes/environments/{environment}"
    applied.kubectl(f"apply --dry-run=server --validate=strict --kustomize {directory}")


@pytest.fixture
def wait(shell):
    """Runs what the pipeline runs to know whether the cluster runs a commit."""

    def run(commit, seconds):
        command = [ROOT / "scripts" / "kubernetes-wait.py", commit, str(seconds)]
        environment = {**os.environ, "KUBECTL": f"{shell} /usr/local/bin/k3s kubectl"}
        return subprocess.run(command, env=environment, capture_output=True, text=True, check=False)

    return run


def test_the_wait_ends_once_the_change_runs(applied, wait):
    """Flux is ready before it sees a commit: the wait must not stop at that."""
    host = applied.host
    release = f"{WORK}/repository/kubernetes/components/cilium/release.yaml"
    host.check_output(f"sed -i 's/^    operator:$/&\\n      annotations: {{waited: \"yes\"}}/' {release}")
    host.check_output(f"{GIT} commit -qa -Strusted@example.com -m 'a test'")
    run = wait(host.check_output(f"{GIT} rev-parse HEAD"), 300)
    assert run.returncode == 0, run.stdout + run.stderr
    operator = "deployment/cilium-operator -o jsonpath={.metadata.annotations.waited}"
    assert applied.kubectl(f"-n kube-system get {operator}") == "yes"


def test_the_wait_fails_when_flux_refuses_the_commit(applied, wait):
    """As the commits that GitHub makes when it merges a pull request."""
    applied.host.check_output(f"{GIT} commit -q --allow-empty --no-gpg-sign -m 'a test'")
    refused = applied.host.check_output(f"{GIT} rev-parse HEAD")
    run = wait(refused, 15)
    assert run.returncode == 1
    assert "GitRepository/cluster" in run.stdout
    assert refused not in applied.kubectl("-n flux-system get kustomization/cluster -o json")
