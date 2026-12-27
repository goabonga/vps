# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""A storage for the backups of a test: the buckets that infra/modules/bootstrap describes, with the same rights."""

import json
import os
import subprocess
import time
from pathlib import Path

import pytest
from served import eventually

ROOT = Path(__file__).resolve().parents[1]
KUBECTL = "/usr/local/bin/k3s kubectl"
# In the default range of the services of k3s: the settings of the components need it first.
ADDRESS = "10.43.200.200"
ENDPOINT = f"http://{ADDRESS}:7070"
SETTINGS = {"backup_bucket": "test", "backup_region": "gra", "backup_endpoint": ENDPOINT}
WRITERS = ("postgresql", "openbao")
# The container that makes the copy, in each namespace.
MAKERS = {"postgresql": "dump", "openbao": "snapshot"}
DAYS = {"recent": 3, "daily": 35}
ROOT_ACCESS = {"access_key_id": "root", "secret_access_key": "root-of-the-test"}
# Versity S3 Gateway, Apache-2.0: only the tests run it.
SERVER = f"""
apiVersion: v1
kind: Namespace
metadata: {{name: storage}}
---
apiVersion: v1
kind: Service
metadata: {{name: storage, namespace: storage}}
spec:
  clusterIP: {ADDRESS}
  selector: {{app.kubernetes.io/name: storage}}
  ports: [{{port: 7070}}]
---
apiVersion: apps/v1
kind: Deployment
metadata: {{name: storage, namespace: storage}}
spec:
  selector: {{matchLabels: {{app.kubernetes.io/name: storage}}}}
  template:
    metadata: {{labels: {{app.kubernetes.io/name: storage}}}}
    spec:
      containers:
        - name: storage
          image: ghcr.io/versity/versitygw:v1.12.0@sha256:6c597c8e9f7aa4ea25ebc1c414349949d1b385a08eac84705e1ec2a876bb8158
          command: [sh, -ec, "mkdir -p /data/iam /data/versions /data/buckets && exec versitygw --port :7070 --region gra
            --iam-dir /data/iam posix --versioning-dir /data/versions /data/buckets"]
          env:
            - {{name: ROOT_ACCESS_KEY, value: {ROOT_ACCESS["access_key_id"]}}}
            - {{name: ROOT_SECRET_KEY, value: {ROOT_ACCESS["secret_access_key"]}}}
          readinessProbe: {{tcpSocket: {{port: 7070}}, periodSeconds: 1}}
          volumeMounts: [{{name: data, mountPath: /data}}]
      volumes: [{{name: data, emptyDir: {{}}}}]
"""
# In production, a copy goes out of the cluster: this server is inside.
EGRESS = """
---
apiVersion: cilium.io/v2
kind: CiliumNetworkPolicy
metadata: {{name: test-storage, namespace: {name}}}
spec:
  endpointSelector: {{matchLabels: {{app.kubernetes.io/name: {name}-backup}}}}
  egress: [{{toEndpoints: [{{matchLabels: {{"k8s:io.kubernetes.pod.namespace": storage}}}}]}}]
"""


class Storage:
    def __init__(self, cluster, shell, directory, terminal):
        self.terminal = terminal
        self.cluster = cluster
        self.host = cluster.host
        self.directory = directory
        self.environment = {**os.environ, "KUBECTL": f"{shell} {KUBECTL}"}
        self.accesses = {name: {"access_key_id": name, "secret_access_key": f"{name}-of-the-test"} for name in (*WRITERS, "restore")}

    def measure(self, what, seconds):
        """Shows a duration in the log of the ci, also when the test passes."""
        self.terminal.write_line(f"\nMEASURED {what}: {seconds:.1f} seconds")

    def apply(self, content):
        self.host.check_output(f"{KUBECTL} apply -f - <<'YAML'\n{content}\nYAML")

    def call(self, method, path, *options, access=ROOT_ACCESS):
        user = f"{access['access_key_id']}:{access['secret_access_key']}"
        command = ["curl", "--silent", "--fail-with-body", "--aws-sigv4", "aws:amz:gra:s3", "--user", user, "--request", method]
        run = subprocess.run([*command, *options, f"{ENDPOINT}/{path}"], capture_output=True, text=True, check=False)
        assert run.returncode == 0, run.stdout + run.stderr
        return run.stdout

    def answers(self):
        """Whether something serves the address. An access is not needed to know it."""
        return subprocess.run(["curl", "--silent", "--output", "/dev/null", "--max-time", "5", ENDPOINT], check=False).returncode == 0

    def start(self):
        """Starts the server, and makes the buckets with the rights that OVHcloud must give."""
        self.apply(SERVER)
        self.cluster.kubectl("-n storage rollout status deployment/storage --timeout=180s")
        # The pod is ready before the network of the host knows the address of its service.
        assert eventually(self.answers, 60), "the storage does not answer"
        root = f"-a root -s {ROOT_ACCESS['secret_access_key']} -r gra --er http://127.0.0.1:7070"
        for access in self.accesses.values():
            create = f"create-user -a {access['access_key_id']} -s {access['secret_access_key']} -r user"
            self.cluster.kubectl(f"-n storage exec deployment/storage -- versitygw admin {root} {create}")
        place = "<CreateBucketConfiguration><LocationConstraint>gra</LocationConstraint></CreateBucketConfiguration>"
        for name, days in DAYS.items():
            bucket = f"test-{name}"
            self.call("PUT", bucket, "--header", "x-amz-bucket-object-lock-enabled: true", "--data", place)
            lock = self.directory / "lock.xml"
            lock.write_text(
                "<ObjectLockConfiguration><ObjectLockEnabled>Enabled</ObjectLockEnabled><Rule><DefaultRetention>"
                f"<Mode>GOVERNANCE</Mode><Days>{days}</Days></DefaultRetention></Rule></ObjectLockConfiguration>"
            )
            digest = subprocess.run(f"openssl md5 -binary {lock} | base64", shell=True, capture_output=True, text=True, check=True)  # noqa: S602
            self.call("PUT", f"{bucket}?object-lock=", "--header", f"Content-MD5: {digest.stdout.strip()}", "--data-binary", f"@{lock}")
            rights = [(name, ["s3:PutObject", "s3:AbortMultipartUpload"], f"{bucket}/{name}/*") for name in WRITERS]
            rights += [("restore", ["s3:GetObject", "s3:GetObjectVersion"], f"{bucket}/*")]
            rights += [("restore", ["s3:ListBucket", "s3:ListBucketVersions"], bucket)]
            statements = [
                {"Effect": "Allow", "Principal": {"AWS": [who]}, "Action": actions, "Resource": [f"arn:aws:s3:::{what}"]}
                for who, actions, what in rights
            ]
            self.call("PUT", f"{bucket}?policy=", "--data", json.dumps({"Version": "2012-10-17", "Statement": statements}))

    def reach(self, name):
        self.apply(EGRESS.format(name=name))

    def output(self, **accesses):
        """What the output "backup" of the bootstrap holds."""
        buckets = {name: f"test-{name}" for name in DAYS}
        return json.dumps(
            {"endpoint": ENDPOINT, "region": "gra", "buckets": buckets, "accesses": {**self.accesses, **accesses}}
        )

    def script(self, name, *arguments, content=None):
        """Runs a script of the owner."""
        command = [ROOT / "scripts" / name, *map(str, arguments)]
        run = subprocess.run(command, env=self.environment, input=content, capture_output=True, text=True, check=False)
        print(run.stdout + run.stderr)
        return run

    def backup(self, action, *arguments, content=None):
        options = ("--directory", self.directory / "keys", "--show-errors")
        begin = time.monotonic()
        run = self.script("backup.py", action, "development", *arguments, *options, content=content)
        self.measure(f"backup.py {action} {' '.join(map(str, arguments))}", time.monotonic() - begin)
        return run

    def give_access(self, namespace):
        """What the owner does, then what External Secrets does by itself within 5 minutes."""
        run = self.backup("init", content=self.output())
        assert run.returncode == 0, run.stderr
        for access in self.accesses.values():
            assert access["secret_access_key"] not in run.stdout + run.stderr
        self.synchronize(namespace, "backup-storage")

    def synchronize(self, namespace, name):
        self.cluster.kubectl(f"-n {namespace} annotate externalsecret {name} force-sync={time.time_ns()} --overwrite")
        self.cluster.kubectl(f"-n {namespace} wait externalsecret/{name} --for=condition=Ready --timeout=120s")

    def start_copy(self, namespace):
        job = f"test-{time.time_ns()}"
        self.cluster.kubectl(f"-n {namespace} create job {job} --from=cronjob/{namespace}-backup")
        return job

    def end_copy(self, namespace, job):
        """What the copy says, once it is sent."""

        def ended():
            conditions = json.loads(self.cluster.kubectl(f"-n {namespace} get job {job} -o json"))["status"].get("conditions", [])
            return [c["type"] for c in conditions if c["type"] in ("Complete", "Failed") and c["status"] == "True"]

        assert eventually(ended, 300)
        # Not all the containers at once: kubectl gives up at the one that never started.
        logs = f"{KUBECTL} -n {namespace} logs --selector=job-name={job} --tail=-1 --container"
        said = "".join(self.host.run(f"{logs}={container} 2>&1").stdout for container in (MAKERS[namespace], "send"))
        print(said)
        assert ended() == ["Complete"], said + self.states(namespace, job)
        return said

    def states(self, namespace, job):
        """Why a copy failed, when its programs had no time to say it: too much memory, too long..."""
        conditions = json.loads(self.cluster.kubectl(f"-n {namespace} get job {job} -o json"))["status"].get("conditions")
        pods = [pod["status"] for pod in self.cluster.get(f"-n {namespace} pods --selector=job-name={job}")]
        return json.dumps({"job": conditions, "pods": pods}, indent=2)

    def copy(self, namespace):
        begin = time.monotonic()
        said = self.end_copy(namespace, self.start_copy(namespace))
        self.measure(f"copy of {namespace}, with its pod", time.monotonic() - begin)
        return said

    def names(self, what):
        return [line.split()[0] for line in self.backup("list", what).stdout.splitlines()]

    def reconcile(self, name):
        """Makes Flux put back at once what a component describes."""
        self.cluster.kubectl(
            f"-n flux-system annotate kustomization {name} reconcile.fluxcd.io/requestedAt={time.time_ns()} --overwrite"
        )


def only_on_a_runner(target):
    if target != "runner":
        pytest.skip("the script of the owner must reach a service of the cluster")
