# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""A cluster where Flux applies components of kubernetes/, as the development environment does."""

import json
from contextlib import contextmanager
from pathlib import Path

import yaml
from served import PORT, WORK, eventually, serve

DIRECTORY = Path(__file__).resolve().parents[1] / "kubernetes"
ENVIRONMENT = "environments/development"
# No component runs without them.
BASE = ("flux", "gateway-api", "cilium")


def with_needs(*names):
    """The components, and all those they wait for."""
    found = set()
    left = {*BASE, *names}
    while left:
        name = left.pop()
        found.add(name)
        wanted = yaml.safe_load((DIRECTORY / ENVIRONMENT / f"{name}.yaml").read_text())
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


@contextmanager
def follow(cluster, run_role, flux_files, authority, *names, settings=None, seconds=420):
    """Makes Flux apply the given components and what they need, until everything is ready.

    `settings` replaces some of the variables of a component: {"cilium": {"name": "value"}}.
    `authority` makes the internal authority, when a component needs step-ca.
    """
    names = with_needs(*names)
    made = authority.settings() if "step-ca" in names else {}
    settings = {"cilium": {"cilium_devices": json.dumps([cluster.main])}, **made, **(settings or {})}
    host = cluster.host
    with serve(host) as repository:
        for path in sorted(path for path in DIRECTORY.rglob("*") if path.is_file()):
            content = path.read_text()
            if path.parent == DIRECTORY / ENVIRONMENT and path.stem in settings:
                environment = yaml.safe_load(content)
                environment["spec"].setdefault("postBuild", {}).setdefault("substitute", {}).update(settings[path.stem])
                content = yaml.safe_dump(environment)
            if path == DIRECTORY / ENVIRONMENT / "kustomization.yaml":
                listed = yaml.safe_load(content)
                listed["resources"] = [f"{name}.yaml" for name in names]
                content = yaml.safe_dump(listed)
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
        yield repository
