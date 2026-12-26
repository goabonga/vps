# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of Loki: who may call it, what it keeps and what it deletes."""

import json
import time

import pytest
from served import WORK, eventually

CERTIFICATES = "/root/goabonga-vps-loki-test"
SERVER = "loki.monitoring.svc"
DAY = 24 * 3600 * 10**9
FILES = "/var/lib/rancher/k3s/storage/*_monitoring_data-loki-0"
KUBECTL = "/usr/local/bin/k3s kubectl -n monitoring"
POD = "get pod loki-0 -o jsonpath={.metadata.uid}"


class Loki:
    def __init__(self, cluster):
        self.host = cluster.host
        self.address = self.kubectl("get service loki -o jsonpath={.spec.clusterIP}").stdout

    def kubectl(self, command):
        return self.host.run(f"{KUBECTL} {command}")

    def curl(self, client, path, *options):
        """Calls Loki from the host with the certificate of a client, or without any."""
        certificate = f"--cert {CERTIFICATES}/{client}.crt --key {CERTIFICATES}/{client}.key" if client else ""
        return self.host.run(
            f"curl -sS --fail --max-time 10 --cacert {CERTIFICATES}/ca.crt {certificate} "
            f"--resolve {SERVER}:3100:{self.address} {' '.join(options)} 'https://{SERVER}:3100{path}'"
        )

    def push(self, job, line, at):
        body = json.dumps({"streams": [{"stream": {"job": job}, "values": [[str(at), line]]}]})
        run = self.curl("alloy", "/loki/api/v1/push", "-H 'Content-Type: application/json'", f"-d '{body}'")
        assert run.rc == 0, run.stderr

    def lines(self, job, at):
        """The lines around a time, None when Loki does not answer."""
        path = f"/loki/api/v1/query_range?query=%7Bjob%3D%22{job}%22%7D&start={at - 10**9}&end={at + 10**9}"
        run = self.curl("grafana", path)
        if run.rc != 0:
            return None
        return [line for stream in json.loads(run.stdout)["data"]["result"] for _, line in stream["values"]]

    def serial(self):
        """Which certificate it serves, nothing when it serves none."""
        client = f"-cert {CERTIFICATES}/alloy.crt -key {CERTIFICATES}/alloy.key"
        return self.host.run(
            f"openssl s_client -connect {self.address}:3100 {client} </dev/null 2>/dev/null"
            " | openssl x509 -noout -serial"
        ).stdout


def certificate(name):
    """What a component of the monitoring asks for."""
    spec = {
        "secretName": f"{name}-tls",
        "duration": "24h",
        "renewBefore": "8h",
        "commonName": f"{name}.monitoring.svc",
        "dnsNames": [f"{name}.monitoring.svc"],
        "usages": ["client auth"],
        "privateKey": {"algorithm": "ECDSA", "size": 256, "rotationPolicy": "Always"},
        "issuerRef": {"group": "certmanager.step.sm", "kind": "StepClusterIssuer", "name": "internal"},
    }
    return {"apiVersion": "cert-manager.io/v1", "kind": "Certificate", "metadata": {"name": name}, "spec": spec}


@pytest.fixture(scope="module")
def kept():
    """When a line was sent before an upgrade."""
    return time.time_ns() - 60 * 10**9


@pytest.fixture(scope="module")
def repository(cluster, run_components, internal_authority, kept):
    host = cluster.host
    host.check_output(f"mkdir -m 700 {CERTIFICATES}")

    def prepare():
        """The clients, and a line sent before an upgrade."""
        root = (internal_authority.directory / "root" / "root.crt").read_text()
        host.check_output(f"cat > {CERTIFICATES}/ca.crt <<'PEM'\n{root}\nPEM")
        for name in ("alloy", "grafana", "prometheus"):
            host.check_output(f"echo '{json.dumps(certificate(name))}' | {KUBECTL} apply -f -")
        for name in ("alloy", "grafana", "prometheus"):
            host.check_output(f"{KUBECTL} wait certificate/{name} --for=condition=Ready --timeout=60s")
            for kind in ("crt", "key"):
                read = f"{KUBECTL} get secret {name}-tls -o jsonpath='{{.data.tls\\.{kind}}}'"
                host.check_output(f"{read} | base64 -d > {CERTIFICATES}/{name}.{kind}")
        Loki(cluster).push("recent", "before", kept)

    try:
        with run_components("loki", seconds=600, started=prepare) as repository:
            yield repository
    finally:
        # Shown by pytest when a test fails.
        for command in (
            "describe pods,certificates,certificaterequests",
            "logs loki-0 -c loki --tail=40",
            "logs loki-0 -c mtls --tail=40",
        ):
            print(host.run(f"{KUBECTL} {command}").stdout)
        host.check_output(f"rm -r {CERTIFICATES}")


@pytest.fixture(scope="module")
def loki(cluster, repository):
    return Loki(cluster)


@pytest.fixture(scope="module")
def sent(loki):
    """When a line was sent."""
    now = time.time_ns()
    loki.push("recent", "hello", now)
    return now


def test_has_the_lines_sent_before_an_upgrade(loki, kept):
    assert eventually(lambda: loki.lines("recent", kept) == ["before"], 30)


def test_a_line_sent_is_found(loki, sent):
    assert eventually(lambda: loki.lines("recent", sent) == ["hello"], 30)


def test_refuses_a_caller_without_a_certificate(loki):
    run = loki.curl(None, "/ready")
    assert run.rc != 0
    assert "certificate" in run.stderr


def test_refuses_a_caller_that_is_not_expected(loki):
    """Its certificate is good, but Loki is not for it."""
    assert loki.curl("prometheus", "/ready").rc != 0
    assert loki.curl("grafana", "/ready").rc == 0


def test_alloy_reads_its_measures(loki):
    """At the address that the annotations of the service give."""
    read = "get service loki -o jsonpath='{.metadata.annotations.prometheus\\.io/scheme}'"
    assert loki.kubectl(read).stdout == "https"
    assert "loki_build_info" in loki.curl("alloy", "/metrics").stdout


@pytest.mark.parametrize(("name", "reached"), [("alloy", True), ("other", False)])
def test_the_network_only_lets_the_clients_in(loki, name, reached):
    labels = {"app.kubernetes.io/name": name}
    policy = {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {"name": f"test-{name}"},
        "spec": {"podSelector": {"matchLabels": labels}, "policyTypes": ["Egress"], "egress": [{}]},
    }
    container = {
        "name": "test",
        "image": "docker.io/library/busybox:1.37",
        "command": ["sleep", "600"],
        "securityContext": {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}},
    }
    user = {"runAsNonRoot": True, "runAsUser": 1000, "seccompProfile": {"type": "RuntimeDefault"}}
    pod = {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {"name": f"test-{name}", "labels": labels},
        "spec": {"terminationGracePeriodSeconds": 0, "securityContext": user, "containers": [container]},
    }
    for item in (policy, pod):
        loki.host.check_output(f"echo '{json.dumps(item)}' | {KUBECTL} apply -f -")
    assert loki.kubectl(f"wait pod/test-{name} --for=condition=Ready --timeout=90s").rc == 0

    def reaches():
        return loki.kubectl(f"exec test-{name} -- nc -z -w 3 {loki.address} 3100").rc == 0

    assert eventually(reaches, 20) if reached else not reaches()


def test_a_renewed_certificate_is_served_without_a_cut(loki, sent):
    before = loki.serial()
    pod = loki.kubectl(POD).stdout
    # What cert-manager does by itself after 16 hours.
    renew = {"type": "Issuing", "status": "True", "reason": "Test", "message": "a test"}
    patch = json.dumps({"status": {"conditions": [renew]}})
    assert loki.kubectl(f"patch certificate loki --subresource=status --type=merge -p '{patch}'").rc == 0
    answers = []

    def renewed():
        answers.append(loki.lines("recent", sent))
        return loki.serial() not in ("", before)

    assert eventually(renewed, 240)
    answers.append(loki.lines("recent", sent))
    assert answers == [["hello"]] * len(answers)
    assert loki.kubectl(POD).stdout == pod


def test_keeps_what_is_recent_and_deletes_the_rest(loki, repository, sent):
    """With shorter delays than the real ones, which restarts Loki too."""

    def files():
        """Which streams have logs on the disk: a directory each, whatever the number of files."""
        return set(loki.host.run(f"find {FILES}/chunks/fake -type f -printf '%h\\n'").stdout.split())

    config = f"{WORK}/repository/kubernetes/components/loki/loki.yaml"
    before = loki.kubectl(POD).stdout
    loki.host.check_output(
        f"sed -i -e 's/^limits_config:/&\\n  reject_old_samples: false/'"
        f" -e 's/compaction_interval: .*/compaction_interval: 5s/'"
        f" -e 's/retention_delete_delay: .*/retention_delete_delay: 1s/' {config}"
    )
    repository.commit_all()
    # Flux looks for the commit, then the pod of before has a minute to end.
    assert eventually(lambda: loki.kubectl(POD).stdout not in ("", before), 300)
    assert eventually(lambda: loki.lines("recent", sent) == ["hello"], 120)

    loki.push("expired", "goodbye", sent - 20 * DAY)
    assert loki.curl("alloy", "/flush", "-X POST").rc == 0
    assert eventually(lambda: len(files()) == 2, 30), files()
    # Loki writes its index when it stops, and the compactor then finds what expired.
    assert loki.kubectl("delete pod loki-0").rc == 0
    assert eventually(lambda: len(files()) == 1, 240), files()
    assert eventually(lambda: loki.lines("recent", sent) == ["hello"], 120)
