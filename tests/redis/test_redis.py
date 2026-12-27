# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the redis component: who may use the queue, and what keeps it."""

import base64
import json
import re
import time
from pathlib import Path

import pytest
from runbook import runbook
from served import eventually

ROOT = Path(__file__).resolve().parents[2]
RELEASE = ROOT / "kubernetes" / "components" / "redis" / "release.yaml"
IMAGE = re.search(r"image: (\S+)", RELEASE.read_text())[1]
KUBECTL = "/usr/local/bin/k3s kubectl"
WORK = "/root/goabonga-vps-redis-test"
WORKER = "run.vps.svc"
FILES = "--cacert /tls/ca.crt --cert /tls/tls.crt --key /tls/tls.key"


class Queue:
    def __init__(self, cluster):
        self.cluster = cluster
        self.host = cluster.host
        self.host.check_output(f"mkdir -p -m 700 {WORK}")

    def apply(self, *items):
        content = json.dumps({"apiVersion": "v1", "kind": "List", "items": items})
        self.host.check_output(f"{KUBECTL} apply -f - <<'JSON'\n{content}\nJSON")

    def certificate(self, name):
        """Asks for the certificate of a service of the application, as the README describes it."""
        spec = {
            "secretName": f"{name}-tls",
            "duration": "24h",
            "renewBefore": "8h",
            "commonName": f"{name}.vps.svc",
            "dnsNames": [f"{name}.vps.svc", f"{name}.vps.svc.cluster.local"],
            "usages": ["server auth", "client auth"],
            "privateKey": {"algorithm": "ECDSA", "size": 256, "rotationPolicy": "Always"},
            "issuerRef": {"group": "certmanager.step.sm", "kind": "StepClusterIssuer", "name": "internal"},
        }
        metadata = {"name": name, "namespace": "vps"}
        self.apply({"apiVersion": "cert-manager.io/v1", "kind": "Certificate", "metadata": metadata, "spec": spec})
        self.cluster.kubectl(f"-n vps wait certificate/{name} --for=condition=Ready --timeout=120s")

    def secret(self, name, namespace="vps"):
        content = json.loads(self.cluster.kubectl(f"-n {namespace} get secret {name} -o json"))["data"]
        return {key: base64.b64decode(value).decode() for key, value in content.items()}

    def stranger(self, name, root):
        """The name of the worker, signed by an authority that is not the one of the cluster."""
        key = "-newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -noenc"
        self.host.check_output(f"openssl req -x509 {key} -subj /CN={WORKER} -keyout {WORK}/key -out {WORK}/crt")
        files = {
            "tls.crt": self.host.file(f"{WORK}/crt").content_string,
            "tls.key": self.host.file(f"{WORK}/key").content_string,
            "ca.crt": root,
        }
        metadata = {"name": f"{name}-tls", "namespace": "vps"}
        self.apply({"apiVersion": "v1", "kind": "Secret", "metadata": metadata, "stringData": files})

    def client(self, name, secret, app="vps-run"):
        """A pod of the application, with the command of Redis."""
        pod = {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {"name": name, "namespace": "vps", "labels": {"app.kubernetes.io/name": app}},
            "spec": {
                "terminationGracePeriodSeconds": 0,
                "containers": [
                    {
                        "name": "client",
                        "image": IMAGE,
                        "command": ["sleep", "infinity"],
                        "volumeMounts": [{"name": "tls", "mountPath": "/tls"}],
                    }
                ],
                "volumes": [{"name": "tls", "secret": {"secretName": secret}}],
            },
        }
        self.apply(pod)
        self.cluster.kubectl(f"-n vps wait pod/{name} --for=condition=Ready --timeout=120s")

    def ask(self, command, client="worker", options=f"--tls {FILES}"):
        """What Redis answers, or why it does not."""
        run = self.host.run(
            f"{KUBECTL} -n vps exec {client} --"
            f" timeout 10 redis-cli -h redis.redis.svc {options} {command}"
        )
        return (run.stdout + run.stderr).strip()

    def pod(self):
        return self.cluster.get("-n redis pods")[0]

    def served(self):
        """The certificate that Redis answers with, nothing when it gives none."""
        for file, content in self.secret("run-tls").items():
            self.host.check_output(f"cat > {WORK}/{file} <<'PEM'\n{content}\nPEM")
        address = self.pod()["status"]["podIP"]
        files = f"-cert {WORK}/tls.crt -key {WORK}/tls.key -CAfile {WORK}/ca.crt"
        # openssl may end with an error once it has the certificate, if Redis closes first.
        output = self.host.run(f"openssl s_client -connect {address}:6379 {files} < /dev/null 2>/dev/null").stdout
        found = re.search(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", output, re.DOTALL)
        return found[0] if found else ""


@pytest.fixture(scope="module")
def queue(cluster, run_components):
    queue = Queue(cluster)

    def prepare():
        """The clients, and a task that waits before an upgrade."""
        cluster.kubectl("create namespace vps")
        for name in ("run", "ssr", "other"):
            queue.certificate(name)
        queue.stranger("stranger", queue.secret("run-tls")["ca.crt"])
        queue.client("worker", "run-tls")
        # On the network of the worker: this is about the user of Redis.
        queue.client("ssr", "ssr-tls")
        queue.client("other", "other-tls")
        queue.client("stranger", "stranger-tls")
        queue.client("elsewhere", "run-tls", app="other")
        assert queue.ask("RPUSH vps-run.before kept") == "1"
        # Synced every second.
        time.sleep(2)

    with run_components("redis", started=prepare):
        yield queue
        queue.host.check_output(f"rm -r {WORK}")


def test_has_the_tasks_that_waited_before_an_upgrade(queue):
    assert eventually(lambda: queue.ask("LRANGE vps-run.before 0 -1") == "kept")


def test_accepts_the_worker_by_its_certificate(queue):
    assert queue.ask("PING") == "PONG"
    assert queue.ask("ACL WHOAMI") == WORKER


@pytest.mark.parametrize(
    ("client", "options"),
    [
        ("worker", "--tls --cacert /tls/ca.crt"),
        ("worker", ""),
        ("stranger", f"--tls {FILES}"),
    ],
    ids=["no certificate", "no TLS", "another authority"],
)
def test_refuses_who_has_no_certificate_of_the_authority(queue, client, options):
    answer = queue.ask("PING", client, options)
    assert "PONG" not in answer
    # Redis closes the connection: this is not a name that is unknown, nor a wait.
    assert re.search(r"certificate required|unknown ca|closed|reset", answer, re.IGNORECASE), answer


def test_refuses_the_certificate_of_another_service(queue):
    assert queue.ask("PING", "other").startswith("NOAUTH")
    # There is no password to guess.
    assert queue.ask(f"AUTH {WORKER} anything", "other").startswith("WRONGPASS")


def test_the_network_only_lets_the_worker_in(queue):
    assert "PONG" not in queue.ask("PING", "elsewhere")


@pytest.mark.parametrize(
    "command",
    ["FLUSHALL", "FLUSHDB", "CONFIG GET dir", "SHUTDOWN", "REPLICAOF NO ONE", "KEYS '*'", "SCAN 0", "ACL LIST", "SAVE"],
)
def test_the_worker_cannot_empty_or_change_the_server(queue, command):
    assert queue.ask(command).startswith("NOPERM")


def test_the_worker_and_the_ssr_do_not_share_their_keys(queue):
    assert queue.ask("SET vps-ssr:session:test sealed EX 600", "ssr") == "OK"
    assert queue.ask("GET vps-ssr:session:test", "ssr") == "sealed"
    for command in ("GET", "DEL", "TYPE"):
        assert queue.ask(f"{command} vps-ssr:session:test").startswith("NOPERM")
    assert queue.ask("GET vps-run", "ssr").startswith("NOPERM")


@pytest.mark.parametrize("command", ["KEYS '*'", "SCAN 0", "FLUSHALL", "INFO", "LPUSH vps-ssr:queue x", "PUBLISH a b"])
def test_the_ssr_only_has_the_commands_of_its_sessions(queue, command):
    assert queue.ask(command, "ssr").startswith("NOPERM")


def test_never_drops_a_task_for_lack_of_memory(queue):
    memory = queue.ask("INFO memory")
    assert "maxmemory_policy:noeviction" in memory
    assert "maxmemory:0\r" not in memory
    limit = int(re.search(r"^maxmemory:(\d+)", memory, re.MULTILINE)[1])
    assert 0 < limit < 128 * 1024**2


def test_keeps_the_tasks_after_a_crash(queue):
    before = queue.pod()["metadata"]["uid"]
    assert queue.ask("RPUSH vps-run.tasks first second") == "2"
    # Synced every second.
    time.sleep(2)
    queue.cluster.kubectl("-n redis delete pod redis-0 --grace-period=0 --force")

    def back():
        pods = queue.cluster.get("-n redis pods")
        return pods and pods[0]["metadata"]["uid"] != before and queue.ask("PING") == "PONG"

    assert eventually(back, 120)
    assert queue.ask("LRANGE vps-run.tasks 0 -1").split() == ["first", "second"]


def test_serves_a_renewed_certificate_without_a_restart(queue):
    before, uid = queue.served(), queue.pod()["metadata"]["uid"]
    assert before
    # A worker that waits for a task keeps its connection.
    wait = f"redis-cli -h redis.redis.svc --tls {FILES} BRPOP vps-run.waited 280"
    queue.host.check_output(
        f"systemd-run --quiet --collect --unit=redis-test-wait --property=StandardOutput=file:{WORK}/waited"
        f" {KUBECTL} -n vps exec worker -- {wait}"
    )
    # As when cert-manager renews it.
    status = json.dumps({"status": {"conditions": [{"type": "Issuing", "status": "True", "reason": "Test"}]}})
    queue.cluster.kubectl(f"-n redis patch certificate redis --subresource=status --type=merge -p '{status}'")
    assert eventually(lambda: not queue.secret("redis-tls", "redis")["tls.crt"].startswith(before))
    # The kubelet writes the files in a minute or so, then the probe tells Redis.
    assert eventually(lambda: queue.served() not in ("", before), 240)
    renewed = queue.secret("redis-tls", "redis")["tls.crt"]
    assert eventually(lambda: queue.served() and renewed.startswith(queue.served()), 10)
    assert queue.ask("LPUSH vps-run.waited task") == "1"
    waited = queue.host.file(f"{WORK}/waited")
    assert eventually(lambda: "task" in waited.content_string, 10)
    pod = queue.pod()
    assert pod["metadata"]["uid"] == uid
    assert pod["status"]["containerStatuses"][0]["restartCount"] == 0


def test_the_diagnosis_reads_everything(queue, shell):
    run = runbook(shell, "diagnose")
    assert run.returncode == 0, run.stdout
    lines = [line.split()[1:4] for line in run.stdout.splitlines() if line.startswith("| ")]
    assert ["HelmRelease", "cilium", "True"] in lines
    assert ["redis", "redis", "True"] in lines
    assert ["redis", queue.pod()["metadata"]["name"], "Running"] in lines
    assert queue.cluster.get("nodes")[0]["status"]["addresses"][0]["address"] not in run.stdout


def test_the_runbook_restarts_it_and_waits(queue, shell):
    before = queue.pod()["metadata"]["uid"]
    asked = {"COMPONENT": "redis"}
    dry = runbook(shell, "restart", **asked)
    assert dry.returncode == 0, dry.stdout
    assert queue.pod()["metadata"]["uid"] == before
    done = runbook(shell, "restart", **asked, DRY_RUN="false")
    assert done.returncode == 0, done.stdout
    pod = queue.pod()
    assert pod["metadata"]["uid"] != before
    assert pod["status"]["containerStatuses"][0]["ready"]
