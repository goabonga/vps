# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the kubernetes/ directory: Flux applies it to a new cluster, as in production."""

import json
import os
import subprocess
import urllib.request
from pathlib import Path

import pytest
import yaml
from served import GIT, PORT, WORK, eventually, serve

ROOT = Path(__file__).resolve().parents[2]
DIRECTORY = ROOT / "kubernetes"
ENVIRONMENTS = sorted(path.name for path in (DIRECTORY / "environments").iterdir())
MANIFEST = "application/vnd.oci.image.manifest.v1+json"


def spec(path):
    return yaml.safe_load((DIRECTORY / path).read_text())["spec"]


def test_every_environment_applies_all_its_files():
    for environment in ENVIRONMENTS:
        directory = DIRECTORY / "environments" / environment
        listed = yaml.safe_load((directory / "kustomization.yaml").read_text())["resources"]
        assert sorted(listed) == sorted(path.name for path in directory.glob("*.yaml") if path.name != "kustomization.yaml")


@pytest.mark.parametrize("name", ["cilium", "flux"])
def test_the_digest_is_the_one_of_the_tag(name):
    """Only the digest is installed: a tag changed alone would change nothing."""
    source = spec(f"components/{name}/source.yaml")
    ref = source["ref"]
    registry, repository = source["url"].removeprefix("oci://").split("/", 1)
    headers = {"Accept": MANIFEST}
    if name == "flux":
        url = f"https://{registry}/token?scope=repository:{repository}:pull"
        with urllib.request.urlopen(url, timeout=30) as answer:
            headers["Authorization"] = f"Bearer {json.load(answer)['token']}"
    request = urllib.request.Request(f"https://{registry}/v2/{repository}/manifests/{ref['tag']}", headers=headers)
    with urllib.request.urlopen(request, timeout=30) as answer:
        assert answer.headers["Docker-Content-Digest"] == ref["digest"]


def test_the_commit_is_the_one_of_the_tag():
    source = spec("components/gateway-api/source.yaml")
    tag = f"refs/tags/{source['ref']['tag']}"
    command = ["git", "ls-remote", source["url"], tag, f"{tag}^{{}}"]
    found = subprocess.run(command, capture_output=True, text=True, check=True, timeout=60).stdout
    # The last line is the commit, also when the tag is an object of its own.
    assert found.splitlines()[-1].split()[0] == source["ref"]["commit"]


class Cluster:
    def __init__(self, host):
        self.host = host

    def kubectl(self, command):
        return self.host.check_output(f"/usr/local/bin/k3s kubectl {command}")

    def get(self, what):
        return json.loads(self.kubectl(f"get {what} -o json"))["items"]

    def states(self):
        """What Flux says of each object it applies."""
        found = {}
        for item in self.get("-n flux-system kustomizations,helmreleases"):
            conditions = item.get("status", {}).get("conditions", [])
            ready = next((c for c in conditions if c["type"] == "Ready"), {"status": "Unknown", "message": ""})
            name = f"{item['kind']}/{item['metadata']['name']}"
            found[name] = "ready" if ready["status"] == "True" else ready["message"] or "not started"
        return found


@pytest.fixture(scope="module")
def cluster(run_role, without_cluster, cilium_files, flux_files):
    """What the roles install, before Flux follows anything."""
    host = without_cluster
    main = host.check_output("ip -4 route show default | awk '{print $5; exit}'")
    values = {**cilium_files["cilium_values"], "devices": [main]}
    assert not run_role("k3s", {"k3s_enabled": True}).failed
    assert not run_role("cilium", {"cilium_enabled": True, **cilium_files, "cilium_values": values}).failed
    assert not run_role("flux", {"flux_enabled": True, **flux_files}).failed
    cluster = Cluster(host)
    cluster.main = main
    cluster.kubectl("-n kube-system rollout status deployment/coredns --timeout=180s")
    return cluster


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
def applied(cluster, network, run_role, flux_files):
    """The cluster once Flux applied the development environment, with the interface of this host."""
    host = cluster.host
    with serve(host) as repository:
        for path in sorted(path for path in DIRECTORY.rglob("*") if path.is_file()):
            content = path.read_text()
            if path.match("environments/*/cilium.yaml"):
                environment = yaml.safe_load(content)
                environment["spec"]["postBuild"]["substitute"]["cilium_devices"] = json.dumps([cluster.main])
                content = yaml.safe_dump(environment)
            target = f"{WORK}/repository/kubernetes/{path.relative_to(DIRECTORY)}"
            host.check_output(f"mkdir -p {Path(target).parent} && cat > {target} <<'FILE'\n{content}\nFILE")
        key = repository.key("trusted")
        repository.commit_all()
        jsonpath = "jsonpath='{.items[0].status.addresses[?(@.type==\"InternalIP\")].address}'"
        address = cluster.kubectl(f"get nodes -o {jsonpath}").strip("'")
        run = run_role(
            "flux",
            {
                "flux_enabled": True,
                **flux_files,
                "flux_repository": f"http://{address}:{PORT}/repository/.git",
                "flux_path": "kubernetes/environments/development",
                "flux_public_keys": [key],
            },
        )
        assert not run.failed
        # Flux, the Gateway API and Cilium, each with what it applies in turn.
        eventually(lambda: len(cluster.states()) == 7 and set(cluster.states().values()) == {"ready"}, 420)
        assert cluster.states() == dict.fromkeys(cluster.states(), "ready")
        assert len(cluster.states()) == 7
        yield cluster


def test_flux_applies_everything(applied):
    assert "HelmRelease/cilium" in applied.states()


def test_flux_takes_cilium_over_without_a_restart(applied, network):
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
