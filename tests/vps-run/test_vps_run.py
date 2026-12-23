# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the worker in the cluster: it takes its tasks from Redis, and reaches nothing else."""

import base64
import json
import shlex
import time

import pytest
from served import eventually

IMAGE = (
    "registry.k8s.io/e2e-test-images/agnhost:2.53"
    "@sha256:99c6b4bb4a1e1df3f0b3752168c89358794d02258ebebc26bf21c29399011a85"
)
KUBECTL = "/usr/local/bin/k3s kubectl"
PYTHON = "/usr/bin/python3"
SEND = "from vps_run.app import app; import json; print(json.dumps(app.send_task('vps-run.version').get(timeout=20)))"
# Says "open" when the address given as host:port accepts a connection.
CONNECT = """
import socket, sys
host, port = sys.argv[1].rsplit(":", 1)
try:
    socket.create_connection((host, int(port)), 5).close()
    print("open")
except OSError as error:
    print(type(error).__name__)
"""
# In the place of Redis: prints the serial number of each certificate it is called with.
RECORDER = """
import socket, ssl
context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH, cafile="/tls/ca.crt")
context.verify_mode = ssl.CERT_REQUIRED
context.load_cert_chain("/tls/tls.crt", "/tls/tls.key")
server = socket.create_server(("", 6379))
while True:
    connection, _ = server.accept()
    try:
        connection.settimeout(5)
        with context.wrap_socket(connection, server_side=True) as client:
            print(client.getpeercert()["serialNumber"], flush=True)
    except OSError as error:
        print("refused:", error, flush=True)
"""
RESTRICTED = {
    "allowPrivilegeEscalation": False,
    "capabilities": {"drop": ["ALL"]},
    "runAsNonRoot": True,
    "runAsUser": 65532,
    "seccompProfile": {"type": "RuntimeDefault"},
}


def pod(name, namespace, labels, container, **spec):
    return {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {"name": name, "namespace": namespace, "labels": labels},
        "spec": {
            "terminationGracePeriodSeconds": 0,
            "automountServiceAccountToken": False,
            "containers": [{"name": "main", "securityContext": RESTRICTED, **container}],
            **spec,
        },
    }


def opened(namespace, label):
    """Every connection to and from the pods with this label."""
    return {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {"name": label, "namespace": namespace},
        "spec": {
            "podSelector": {"matchLabels": {"app": label}},
            "policyTypes": ["Ingress", "Egress"],
            "ingress": [{}],
            "egress": [{}],
        },
    }


class Worker:
    def __init__(self, cluster):
        self.cluster = cluster
        self.host = cluster.host

    def apply(self, *items):
        content = json.dumps({"apiVersion": "v1", "kind": "List", "items": items})
        self.host.check_output(f"{KUBECTL} apply -f - <<'JSON'\n{content}\nJSON")

    def pod(self):
        pods = self.cluster.get("-n vps pods -l app.kubernetes.io/name=vps-run,pod-template-hash")
        return next(pod for pod in pods if "deletionTimestamp" not in pod["metadata"])

    def container(self):
        return self.pod()["status"]["containerStatuses"][0]

    def life(self):
        """Changes when the pod is replaced, or its container restarted."""
        return self.pod()["metadata"]["uid"], self.container()["restartCount"]

    def python(self, code, *arguments, name=None):
        """What a program prints in the pod of the worker, or in another one."""
        words = [PYTHON, "-c", code, *arguments]
        return self.host.run(f"{KUBECTL} -n vps exec {name or self.pod()['metadata']['name']} -- {shlex.join(words)}")

    def client(self):
        """A pod like the one of the worker, that only waits: it sends the tasks."""
        found = self.pod()
        image = found["spec"]["containers"][0]
        labels = {key: value for key, value in found["metadata"]["labels"].items() if key != "pod-template-hash"}
        container = {
            "image": image["image"],
            "command": [PYTHON, "-c", "import time; time.sleep(1e6)"],
            **{key: image[key] for key in ("env", "securityContext")},
            "volumeMounts": [mount for mount in image["volumeMounts"] if mount["name"] in ("tls", "tmp")],
        }
        volumes = [volume for volume in found["spec"]["volumes"] if volume["name"] in ("tls", "tmp")]
        self.apply(pod("client", "vps", labels, container, volumes=volumes, securityContext=found["spec"]["securityContext"]))
        self.cluster.kubectl("-n vps wait pod/client --for=condition=Ready --timeout=120s")

    def send(self):
        """The answer to a task, or why there is none."""
        run = self.python(SEND, name="client")
        return json.loads(run.stdout) if run.rc == 0 else run.stderr

    def answers(self):
        return isinstance(self.send(), dict)

    def redis(self, replicas):
        """Stops or starts Redis, that Flux would start again."""
        for name in ("cluster", "redis"):
            patch = json.dumps({"spec": {"suspend": not replicas}})
            self.cluster.kubectl(f"-n flux-system patch kustomization {name} --type=merge -p '{patch}'")
        self.cluster.kubectl(f"-n redis scale statefulset redis --replicas={replicas}")
        if replicas:
            self.cluster.kubectl("-n redis rollout status statefulset redis --timeout=180s")
        else:
            self.cluster.kubectl("-n redis wait pod/redis-0 --for=delete --timeout=60s")

    def serial(self):
        """The serial number of the certificate that cert-manager holds for the worker."""
        content = json.loads(self.cluster.kubectl("-n vps get secret run-tls -o json"))["data"]["tls.crt"]
        certificate = base64.b64decode(content).decode()
        found = self.host.check_output(f"openssl x509 -noout -serial <<'PEM'\n{certificate}\nPEM")
        return found.removeprefix("serial=").strip()


@pytest.fixture(scope="module")
def worker(cluster, run_components):
    with run_components("vps-run", seconds=600):
        worker = Worker(cluster)
        worker.client()
        yield worker


@pytest.fixture
def without_redis(worker):
    worker.redis(0)
    yield
    worker.redis(1)


def test_a_task_gets_its_answer(worker):
    version = worker.pod()["metadata"]["labels"]["app.kubernetes.io/version"]
    assert worker.send() == {"name": "vps-run", "version": version}


def test_it_only_reaches_redis(worker):
    """The other services are open to all here: only the policy of the worker can stop it."""
    cluster = worker.cluster
    cluster.kubectl("create namespace postgresql")
    services = {("vps", "api"): 8000, ("postgresql", "postgresql"): 5432}
    for (namespace, name), port in services.items():
        container = {"image": IMAGE, "args": ["netexec", f"--http-port={port}", "--udp-port=-1"]}
        service = {
            "apiVersion": "v1",
            "kind": "Service",
            "metadata": {"name": name, "namespace": namespace},
            "spec": {"selector": {"app": name}, "ports": [{"port": port}]},
        }
        worker.apply(pod(name, namespace, {"app": name}, container), service, opened(namespace, name))
    image = worker.pod()["spec"]["containers"][0]["image"]
    waits = {"image": image, "command": [PYTHON, "-c", "import time; time.sleep(1e6)"]}
    worker.apply(pod("caller", "vps", {"app": "caller"}, waits), opened("vps", "caller"))
    for namespace, name in [*services, ("vps", "caller")]:
        cluster.kubectl(f"-n {namespace} wait pod/{name} --for=condition=Ready --timeout=120s")

    targets = [f"{name}.{namespace}.svc:{port}" for (namespace, name), port in services.items()]
    targets += ["kubernetes.default.svc:443", "1.1.1.1:443"]

    def reached(name=None):
        return {target: worker.python(CONNECT, target, name=name).stdout.strip() for target in targets}

    # Another pod reaches them all.
    assert eventually(lambda: set(reached("caller").values()) == {"open"}, 60), reached("caller")
    assert reached() == dict.fromkeys(targets, "TimeoutError")
    assert worker.python(CONNECT, "redis.redis.svc:6379").stdout.strip() == "open"


def test_it_waits_for_redis_without_a_restart(worker):
    before = worker.life()
    worker.redis(0)
    try:
        gone = time.monotonic()
        assert eventually(lambda: not worker.container()["ready"], 90)
        # Longer than what the liveness probe takes to restart a container: 3 times 30 s.
        time.sleep(max(0, 120 - (time.monotonic() - gone)))
        assert not worker.container()["ready"]
        assert worker.life() == before
    finally:
        worker.redis(1)
    assert eventually(lambda: worker.container()["ready"], 120)
    assert eventually(worker.answers, 60), worker.send()
    assert worker.life() == before


def test_a_renewed_certificate_is_used_at_the_next_connection(worker, without_redis):
    """Another server, with the certificate of Redis, tells which one the worker shows."""
    before, first = worker.life(), worker.serial()
    selector = json.loads(worker.cluster.kubectl("-n redis get service redis -o json"))["spec"]["selector"]
    container = {
        "image": worker.pod()["spec"]["containers"][0]["image"],
        "command": [PYTHON, "-c", RECORDER],
        "ports": [{"name": "tls", "containerPort": 6379}],
        "volumeMounts": [{"name": "tls", "mountPath": "/tls"}],
    }
    volumes = [{"name": "tls", "secret": {"secretName": "redis-tls", "defaultMode": 0o440}}]
    group = {"fsGroup": 65532}
    worker.apply(pod("recorder", "redis", selector, container, volumes=volumes, securityContext=group))
    try:
        worker.cluster.kubectl("-n redis wait pod/recorder --for=condition=Ready --timeout=120s")

        def shown():
            return worker.cluster.kubectl("-n redis logs recorder").splitlines()

        assert eventually(lambda: first in shown(), 120), shown()
        # As when cert-manager renews it.
        status = json.dumps({"status": {"conditions": [{"type": "Issuing", "status": "True", "reason": "Test"}]}})
        worker.cluster.kubectl(f"-n vps patch certificate run --subresource=status --type=merge -p '{status}'")
        assert eventually(lambda: worker.serial() != first)
        # The kubelet writes the new files within two minutes.
        assert eventually(lambda: shown()[-1] == worker.serial(), 240), shown()
    finally:
        worker.cluster.kubectl("-n redis delete pod recorder --ignore-not-found")
    worker.redis(1)
    assert eventually(worker.answers, 120), worker.send()
    assert worker.life() == before


def test_it_keeps_within_its_limits(worker):
    """Run last: the worker has done all of the above."""
    namespace = json.loads(worker.cluster.kubectl("get namespace vps -o json"))
    assert namespace["metadata"]["labels"]["pod-security.kubernetes.io/enforce"] == "restricted"
    for _ in range(5):
        assert worker.answers()
    read = "import sys; print(open('/sys/fs/cgroup/' + sys.argv[1]).read())"
    limit = int(worker.python(read, "memory.max").stdout)
    used = dict(line.split() for line in worker.python(read, "memory.stat").stdout.splitlines() if line)
    events = dict(line.split() for line in worker.python(read, "memory.events").stdout.splitlines() if line)
    print(f"memory: {int(used['anon']) // 1024**2} MiB of {limit // 1024**2}")
    assert limit == 256 * 1024**2
    assert events["oom_kill"] == "0"
    assert int(used["anon"]) < limit * 0.75
