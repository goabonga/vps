# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""A cluster where Flux applies components of kubernetes/, as the development environment does."""

import json
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path

import yaml
from served import GIT, PORT, WORK, eventually, serve

DIRECTORY = Path(__file__).resolve().parents[1] / "kubernetes"
WAIT = DIRECTORY.parent / "scripts" / "kubernetes-wait.py"
ENVIRONMENT = "environments/development"
# No component runs without them.
BASE = ("flux", "gateway-api", "cilium")


def with_needs(*names, directory=DIRECTORY):
    """The components, and all those they wait for."""
    found = set()
    left = {*BASE, *names}
    while left:
        name = left.pop()
        found.add(name)
        wanted = yaml.safe_load((directory / ENVIRONMENT / f"{name}.yaml").read_text())
        left |= {need["name"] for need in wanted["spec"].get("dependsOn", [])} - found
    return sorted(found)


class Cluster:
    def __init__(self, host):
        self.host = host
        self.main = host.check_output("ip -4 route show default | awk '{print $5; exit}'")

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


def install(host, run_role, cilium_files, flux_files):
    """What the roles install, before Flux follows anything."""
    cluster = Cluster(host)
    values = {**cilium_files["cilium_values"], "devices": [cluster.main]}
    assert not run_role("k3s", {"k3s_enabled": True}).failed
    assert not run_role("cilium", {"cilium_enabled": True, **cilium_files, "cilium_values": values}).failed
    assert not run_role("flux", {"flux_enabled": True, **flux_files}).failed
    cluster.kubectl("-n kube-system rollout status deployment/coredns --timeout=180s")
    return cluster


def write(host, directory, names, settings):
    """Puts the files of kubernetes/ in the repository, to run these components only."""
    host.check_output(f"rm -rf {WORK}/repository/kubernetes")
    for path in sorted(path for path in directory.rglob("*") if path.is_file()):
        content = path.read_text()
        if path.parent == directory / ENVIRONMENT and path.stem in settings:
            environment = yaml.safe_load(content)
            environment["spec"].setdefault("postBuild", {}).setdefault("substitute", {}).update(settings[path.stem])
            content = yaml.safe_dump(environment)
        if path == directory / ENVIRONMENT / "kustomization.yaml":
            listed = yaml.safe_load(content)
            listed["resources"] = [f"{name}.yaml" for name in names]
            content = yaml.safe_dump(listed)
        target = f"{WORK}/repository/kubernetes/{path.relative_to(directory)}"
        host.check_output(f"mkdir -p {Path(target).parent} && cat > {target} <<'FILE'\n{content}\nFILE")


def missing(directory, made):
    """The settings of the authority that Flux does not read in the cluster, as in an older kubernetes/."""
    return {} if "substituteFrom" in (directory / ENVIRONMENT / "step-ca.yaml").read_text() else made


@contextmanager
def follow(
    cluster, run_role, flux_files, authority, *names, settings=None, seconds=420, started=None, shell="", upgrade_from=None
):
    """Makes Flux apply the given components and what they need, until everything is ready.

    `settings` replaces some of the variables of a component: {"cilium": {"name": "value"}}.
    `authority` makes the internal authority, when a component needs step-ca.
    `started` is called once everything is ready for the first time.
    `upgrade_from` is an older kubernetes/: it runs first, and Flux then upgrades it as in
    production, by a commit in the repository that it follows.
    """
    asked, directory = names, upgrade_from or DIRECTORY
    names = with_needs(*asked, directory=directory)
    made = authority.settings() if "step-ca" in names else {}
    settings = {"cilium": {"cilium_devices": json.dumps([cluster.main])}, **(settings or {})}
    host = cluster.host
    with serve(host) as repository:
        write(host, directory, names, {**missing(directory, made), **settings})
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
                "flux_path": f"kubernetes/{ENVIRONMENT}",
                "flux_public_keys": [key],
            },
        )
        assert not run.failed
        # A component is ready once everything it applies is.
        wanted = {f"Kustomization/{name}" for name in ("cluster", *names)}

        def ready():
            states = cluster.states()
            return wanted <= states.keys() and set(states.values()) == {"ready"}

        assert eventually(ready, seconds), cluster.states()
        if started:
            started()
        if upgrade_from:
            write(host, DIRECTORY, with_needs(*asked), {**missing(DIRECTORY, made), **settings})
            repository.commit_all()
            # What the pipeline runs: ready is not enough, it must be with the new files.
            command = [WAIT, host.check_output(f"{GIT} rev-parse HEAD"), str(seconds)]
            environment = {**os.environ, "KUBECTL": f"{shell} /usr/local/bin/k3s kubectl"}
            run = subprocess.run(command, env=environment, capture_output=True, text=True, check=False)
            # Shown by pytest when a test fails.
            print(run.stdout + run.stderr)
            assert run.returncode == 0, cluster.states()
        yield repository
