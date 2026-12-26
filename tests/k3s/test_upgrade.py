# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of an upgrade of k3s: from the release of upgrade.yml to the one of the role.

The cluster has the network of the cilium role, a volume with data and a workload. The time
that the upgrade takes is written in the file that UPGRADE_REPORT names, if any.
"""

import json
import os
import shlex
from pathlib import Path

import pytest
import yaml
from cluster import Cluster
from served import eventually

ROOT = Path(__file__).resolve().parents[2]
PREVIOUS = yaml.safe_load(Path(__file__).with_name("upgrade.yml").read_text())
TLS = "/var/lib/rancher/k3s/server/tls"
WATCH = "/root/goabonga-vps-upgrade-test"
IMAGE = (
    "registry.k8s.io/e2e-test-images/agnhost:2.53"
    "@sha256:99c6b4bb4a1e1df3f0b3752168c89358794d02258ebebc26bf21c29399011a85"
)

# Two programs that call each other through a service, one of which writes the date in a volume.
MANIFEST = f"""
apiVersion: v1
kind: PersistentVolumeClaim
metadata: {{name: upgradetest}}
spec: {{accessModes: [ReadWriteOnce], resources: {{requests: {{storage: 10Mi}}}}}}
---
apiVersion: v1
kind: Secret
metadata: {{name: upgradetest}}
stringData: {{key: written-before}}
---
apiVersion: apps/v1
kind: Deployment
metadata: {{name: upgradetest}}
spec:
  selector: {{matchLabels: {{app: upgradetest}}}}
  template:
    metadata: {{labels: {{app: upgradetest}}}}
    spec:
      volumes: [{{name: data, persistentVolumeClaim: {{claimName: upgradetest}}}}]
      containers:
        - {{name: web, image: "{IMAGE}", args: [netexec, --http-port=8080]}}
        - name: write
          image: "{IMAGE}"
          command: [/bin/sh, -c, "while true; do date +%s >> /data/dates; sleep 1; done"]
          volumeMounts: [{{name: data, mountPath: /data}}]
---
apiVersion: v1
kind: Service
metadata: {{name: upgradetest}}
spec: {{selector: {{app: upgradetest}}, ports: [{{port: 80, targetPort: 8080}}]}}
"""

# Writes whether the API answers, twice a second.
PROBE = f"""
while true; do
  code=$(curl --silent --max-time 2 --output /dev/null --write-out '%{{http_code}}' \
    --cacert {TLS}/server-ca.crt --cert {TLS}/client-admin.crt --key {TLS}/client-admin.key \
    https://127.0.0.1:6443/readyz)
  echo "$(date +%s) $code" >> {WATCH}
  sleep 0.5
done
"""


def pods(cluster):
    """The containers of the workload and of the network: which ones, and how often they started."""
    found = {}
    for item in cluster.get("pods -A"):
        name = item["metadata"]["name"]
        if name.startswith(("upgradetest", "cilium")):
            starts = {one["name"]: one["restartCount"] for one in item["status"].get("containerStatuses", [])}
            found[name] = (item["metadata"]["uid"], starts)
    return found


def serves(cluster):
    """Whether the workload answers by the name of its service: DNS, the service, the network."""
    call = "exec deploy/upgradetest -c write -- wget -q -T 3 -O - http://upgradetest/hostname"
    done = cluster.host.run(f"/usr/local/bin/k3s kubectl {call}")
    return done.rc == 0 and done.stdout.startswith("upgradetest")


def ready(cluster):
    """Whether the node runs the wanted release, and everything that the cluster holds runs."""
    done = cluster.host.run("/usr/local/bin/k3s kubectl get nodes,deployments -A -o json")
    if done.rc:
        return False
    items = json.loads(done.stdout)["items"]
    wanted = {"Node": "Ready", "Deployment": "Available"}
    return all(
        any(one["type"] == wanted[item["kind"]] and one["status"] == "True" for one in item["status"]["conditions"])
        for item in items
        if item["status"].get("conditions") is not None or item["kind"] == "Node"
    )


def dates(cluster):
    return [int(line) for line in cluster.kubectl("exec deploy/upgradetest -c write -- cat /data/dates").splitlines()]


def served(cluster):
    """What the files of kubernetes/ use, and that this cluster knows."""
    used = set()
    for path in (ROOT / "kubernetes").rglob("*.yaml"):
        for item in yaml.safe_load_all(path.read_text()):
            if isinstance(item, dict) and {"apiVersion", "kind"} <= item.keys():
                used.add((str(item["apiVersion"]), item["kind"]))
    found = set()
    for version in {version for version, _ in used}:
        address = f"/apis/{version}" if "/" in version else f"/api/{version}"
        done = cluster.host.run(f"/usr/local/bin/k3s kubectl get --raw {address}")
        if done.rc == 0:
            found |= {(version, one["kind"]) for one in json.loads(done.stdout)["resources"]}
    return used & found


@pytest.fixture(scope="module")
def upgraded(without_cluster, run_role, cilium_files):
    """The cluster after the upgrade, with what was seen before and meanwhile."""
    host = without_cluster
    cluster = Cluster(host)
    values = {**cilium_files["cilium_values"], "devices": [cluster.main]}
    assert not run_role("k3s", {"k3s_enabled": True, **PREVIOUS}).failed
    assert not run_role("cilium", {"cilium_enabled": True, **cilium_files, "cilium_values": values}).failed
    host.check_output(f"/usr/local/bin/k3s kubectl apply -f - <<'YAML'\n{MANIFEST}\nYAML")
    cluster.kubectl("rollout status deployment/upgradetest --timeout=240s")
    assert eventually(lambda: ready(cluster) and serves(cluster), 180)
    cluster.release = cluster.get("nodes")[0]["status"]["nodeInfo"]["kubeletVersion"]
    cluster.before, cluster.lines, cluster.served = pods(cluster), dates(cluster), served(cluster)

    host.check_output(f"systemd-run --quiet --collect --unit=upgradetest /bin/bash -c {shlex.quote(PROBE)}")
    try:
        assert eventually(lambda: " 200" in host.run(f"cat {WATCH}").stdout, 20)
        cluster.run = run_role("k3s", {"k3s_enabled": True})
        cluster.returned = eventually(lambda: ready(cluster) and serves(cluster), 300)
        answers = [line.split() for line in host.check_output(f"cat {WATCH}").splitlines()]
    finally:
        host.check_output(f"systemctl stop upgradetest.service; rm -f {WATCH}")
    # The longest time between two answers of an API that is ready.
    good = [int(date) for date, code in answers if code == "200"]
    cluster.silence = max(after - before for before, after in zip(good, good[1:], strict=False))
    print(f"the API did not answer for {cluster.silence} s")
    if report := os.environ.get("UPGRADE_REPORT"):
        Path(report).write_text(str(cluster.silence))
    return cluster


def test_starts_from_another_release(upgraded):
    """Else, nothing of this file is tested."""
    wanted = yaml.safe_load((ROOT / "roles" / "k3s" / "defaults" / "main.yml").read_text())["k3s_version"]
    assert upgraded.release == PREVIOUS["k3s_version"] != wanted
    assert not upgraded.run.failed
    assert upgraded.run.changed > 0
    assert upgraded.get("nodes")[0]["status"]["nodeInfo"]["kubeletVersion"] == wanted


def test_the_node_and_its_services_return(upgraded):
    assert upgraded.returned
    assert upgraded.silence < 120


def test_the_containers_were_not_restarted(upgraded):
    assert upgraded.before
    assert pods(upgraded) == upgraded.before


def test_the_data_remains(upgraded):
    now = dates(upgraded)
    assert now[: len(upgraded.lines)] == upgraded.lines
    # The program wrote during the upgrade.
    assert max(after - before for before, after in zip(now, now[1:], strict=False)) < 10
    secret = upgraded.get("secrets --field-selector=metadata.name=upgradetest")[0]
    assert secret["data"]["key"] == "d3JpdHRlbi1iZWZvcmU="


def test_a_new_pod_starts(upgraded):
    upgraded.kubectl("rollout restart deployment/upgradetest")
    upgraded.kubectl("rollout status deployment/upgradetest --timeout=180s")
    assert eventually(lambda: serves(upgraded), 60)


def test_what_the_files_of_kubernetes_use_is_still_served(upgraded):
    """A new minor removes old versions of the API. This only reads kubernetes/: the tests of the
    components say it for what their charts make."""
    assert {("v1", "Service"), ("apps/v1", "Deployment"), ("networking.k8s.io/v1", "NetworkPolicy")} <= upgraded.served
    assert served(upgraded) == upgraded.served


def test_changes_nothing_the_second_time(upgraded, run_role):
    run = run_role("k3s", {"k3s_enabled": True})
    assert not run.failed
    assert run.changed == 0
