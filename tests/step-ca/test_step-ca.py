# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the step-ca component, with an authority that scripts/step-ca.py makes here."""

import base64
import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import urllib.request
from pathlib import Path

import pytest
import yaml
from served import eventually

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "step-ca.py"
DEVICES = "vpn.dev.goabonga.com"
STEP = "https://github.com/smallstep/cli/releases/download/v0.31.0/step_linux_0.31.0_amd64.tar.gz"
STEP_DIGEST = "a7e13726efa8782f3d5459174dacf602ab3514b9431f2d42a6a75950b7685e5f"
REQUEST = "--csr --no-password --insecure --force"
RELEASE = ROOT / "kubernetes" / "components" / "step-ca" / "release.yaml"
IMAGE = re.search(r"&image (\S+)", RELEASE.read_text())[1]


def client(namespace, password=False):
    """A pod with the step command, and the password of the services when it is asked for."""
    volume = {"name": "password", "secret": {"secretName": "step-issuer-password"}}
    container = {
        "name": "client",
        "image": IMAGE,
        "command": ["sleep", "infinity"],
        "env": [{"name": "HOME", "value": "/tmp"}, {"name": "STEPPATH", "value": "/tmp/step"}],
        "volumeMounts": [
            {"name": "root", "mountPath": "/root-ca"},
            *([{"name": "password", "mountPath": "/password"}] if password else []),
        ],
    }
    root = {"name": "root", "configMap": {"name": "test-root"}}
    return {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {"name": "client", "namespace": namespace, "labels": {"app": "client"}},
        "spec": {"containers": [container], "volumes": [root, *([volume] if password else [])]},
    }


class Authority:
    def __init__(self, cluster, directory, command, shell):
        self.cluster = cluster
        self.directory = directory
        self.environment = {**os.environ, "STEP": command, "KUBECTL": f"{shell} /usr/local/bin/k3s kubectl"}

    def script(self, action, directory=None):
        password = self.directory / "password"
        password.write_text("only for this test")
        command = [SCRIPT, action, "development", "--directory", directory or self.directory / "root"]
        command += ["--root-password-file", password]
        return subprocess.run(command, env=self.environment, capture_output=True, text=True, check=False)

    def apply(self, *items):
        content = json.dumps({"apiVersion": "v1", "kind": "List", "items": items})
        self.cluster.host.check_output(f"/usr/local/bin/k3s kubectl apply -f - <<'JSON'\n{content}\nJSON")

    def secrets(self):
        """Every Secret of the cluster, decoded."""
        return {
            f"{item['metadata']['namespace']}/{item['metadata']['name']}": {
                key: base64.b64decode(value) for key, value in item.get("data", {}).items()
            }
            for item in self.cluster.get("-A secrets")
        }

    def run(self, command, namespace="cert-manager"):
        """A command in the client of a namespace."""
        return self.cluster.host.run(
            f"/usr/local/bin/k3s kubectl -n {namespace} exec client -- sh -c %s", f"cd /tmp && {command}"
        )

    def ask(self, *names, common=None, extra=""):
        """Asks for a certificate as step-issuer does: the common name, then the DNS names."""
        sans = " ".join(f"--san {name}" for name in names)
        return self.run(
            f"step ca certificate {common or names[0]} tls.crt tls.key {sans} {extra} --force --provisioner services"
            " --provisioner-password-file /password/password --ca-url https://step-ca.step-ca.svc --root /root-ca/ca.crt"
        )

    def certificate(self):
        return json.loads(self.run("step certificate inspect tls.crt --format json").stdout)

    def ready(self):
        """Waits for the pod that runs what the StatefulSet wants."""
        self.cluster.kubectl("-n step-ca rollout status statefulset/step-ca --timeout=120s")


@pytest.fixture(scope="module")
def authority(cluster, run_components, shell, tmp_path_factory):
    directory = tmp_path_factory.mktemp("authority")
    with urllib.request.urlopen(STEP, timeout=120) as answer:
        archive = answer.read()
    assert hashlib.sha256(archive).hexdigest() == STEP_DIGEST
    with tarfile.open(fileobj=io.BytesIO(archive)) as files:
        program = next(item for item in files if item.name.endswith("/bin/step"))
        (directory / "step").write_bytes(files.extractfile(program).read())
    (directory / "step").chmod(0o700)
    authority = Authority(cluster, directory, str(directory / "step"), shell)
    run = authority.script("init")
    assert run.returncode == 0, run.stderr
    authority.printed = run.stdout
    root = yaml.safe_load(run.stdout)["step_ca_root"]
    with run_components("step-ca", settings={"step-ca": {"step_ca_root": root, "step_ca_devices": DEVICES}}):
        for namespace in ("cert-manager", "default"):
            config = {
                "apiVersion": "v1",
                "kind": "ConfigMap",
                "metadata": {"name": "test-root", "namespace": namespace},
                "binaryData": {"ca.crt": root},
            }
            authority.apply(config, client(namespace, password=namespace == "cert-manager"))
        for namespace in ("cert-manager", "default"):
            cluster.kubectl(f"-n {namespace} wait pod/client --for=condition=Ready --timeout=120s")
        yield authority


def test_gives_a_service_its_certificate(authority):
    names = ["api.vps.svc", "api.vps.svc.cluster.local"]
    run = authority.ask(*names)
    assert run.rc == 0, run.stderr
    found = authority.certificate()
    assert found["extensions"]["subject_alt_name"]["dns_names"] == names
    assert found["validity"]["length"] <= 24 * 3600 + 60
    assert found["extensions"]["extended_key_usage"] == {"server_auth": True, "client_auth": True}
    assert found["subject"] == {"common_name": [names[0]]}
    assert authority.run("step certificate verify tls.crt --roots /root-ca/ca.crt").rc == 0


@pytest.mark.parametrize(
    "name",
    ["www.example.com", "goabonga.com", "api.kube-system.svc", "a.b.vps.svc", "'*.vps.svc'", "10.42.0.1", f"pc.{DEVICES}", "streaming_replica"],
)
def test_refuses_a_name_that_no_service_has(authority, name):
    run = authority.ask(name)
    assert run.rc != 0
    assert "not allowed" in run.stderr or "is allowed" in run.stderr or "forbidden" in run.stderr.lower(), run.stderr


@pytest.mark.parametrize("common", ["grafana.monitoring.svc", "openbao.openbao.svc", "www.example.com", "streaming_replica"])
def test_refuses_a_common_name_that_is_not_a_dns_name(authority, common):
    """Redis and PostgreSQL know who calls them by it, and streaming_replica may copy a database."""
    run = authority.ask("api.vps.svc", common=common)
    assert run.rc != 0, "a service got the identity of another one"


def test_refuses_a_request_whose_common_name_is_not_the_one_of_its_token(authority):
    """Sent without the step command, which checks it too."""

    def sign(common):
        remote = "--ca-url https://step-ca.step-ca.svc --root /root-ca/ca.crt"
        password = "--provisioner services --provisioner-password-file /password/password"
        token = authority.run(f"step ca token api.vps.svc --san api.vps.svc {password} {remote}").stdout.strip()
        assert authority.run(f"step certificate create {common} r.csr r.key {REQUEST} --san api.vps.svc").rc == 0
        body = json.dumps({"csr": authority.run("cat r.csr").stdout, "ott": token})
        return authority.run(
            "curl -s -o /dev/null -w '%{http_code}' --cacert /root-ca/ca.crt"
            f" -H 'Content-Type: application/json' -d '{body}' https://step-ca.step-ca.svc/1.0/sign"
        ).stdout

    assert sign("api.vps.svc") == "201"
    assert sign("grafana.monitoring.svc") == "403"


def test_refuses_a_longer_certificate(authority):
    assert authority.ask("api.vps.svc", extra="--not-after 48h").rc != 0


def test_only_cert_manager_reaches_it(authority):
    health = "curl -s --max-time 5 --cacert /root-ca/ca.crt https://step-ca.step-ca.svc/health"
    assert "ok" in authority.run(health).stdout
    assert authority.run(health, namespace="default").rc != 0


def test_the_root_key_is_not_in_the_cluster(authority):
    key = (authority.directory / "root" / "root.key").read_bytes()
    body = b"".join(key.splitlines()[1:-1])
    secrets = authority.secrets()
    assert {name for name in secrets if name.startswith("step-ca/")} == {
        "step-ca/step-ca-intermediate",
        "step-ca/step-ca-provisioner",
    }
    for content in secrets.values():
        for value in content.values():
            assert body not in value.replace(b"\n", b"")
    # Nor under another form: the key of the intermediate is the one of its certificate.
    intermediate = secrets["step-ca/step-ca-intermediate"]
    (authority.directory / "password-of-key").write_bytes(intermediate["password"])
    (authority.directory / "key").write_bytes(intermediate["tls.key"])
    (authority.directory / "certificate").write_bytes(intermediate["tls.crt"])
    step = authority.environment["STEP"]
    public = [step, "crypto", "key", "public", authority.directory / "key"]
    public += ["--password-file", authority.directory / "password-of-key"]
    of_key = subprocess.run(public, capture_output=True, check=True).stdout
    of_certificate = [step, "certificate", "key", authority.directory / "certificate"]
    assert subprocess.run(of_certificate, capture_output=True, check=True).stdout == of_key
    of_root = [step, "certificate", "key", authority.directory / "root" / "root.crt"]
    assert subprocess.run(of_root, capture_output=True, check=True).stdout != of_key


def test_the_script_never_prints_a_secret(authority):
    run = authority.script("init")
    shown = authority.printed + run.stdout + run.stderr
    for name, content in authority.secrets().items():
        if name.startswith(("step-ca/", "cert-manager/step")):
            assert not [key for key, value in content.items() if key not in ("tls.crt", "key") and value.decode() in shown]


def test_the_script_changes_nothing_that_exists(authority, tmp_path):
    before = authority.secrets()
    run = authority.script("init")
    assert run.returncode == 0, run.stderr
    assert run.stdout == authority.printed
    assert authority.secrets() == before
    # Another root, as on another computer.
    run = authority.script("init", directory=tmp_path / "another")
    assert run.returncode != 0
    assert "does not hold the root" in run.stderr
    assert authority.secrets() == before


@pytest.fixture
def device(authority):
    """A device of the VPN as step-ca sees it: here, the client, once it may be called."""
    address = authority.cluster.get("-n cert-manager pods -l app=client")[0]["status"]["podIP"]
    policy = {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {"name": "test-device", "namespace": "step-ca"},
        "spec": {
            "podSelector": {},
            "policyTypes": ["Egress"],
            "egress": [{"to": [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "cert-manager"}}}]}],
        },
    }
    authority.apply(policy)
    names = [f"pc.{DEVICES}", "api.vps.svc"]
    patch = {"spec": {"template": {"spec": {"hostAliases": [{"ip": address, "hostnames": names}]}}}}
    authority.cluster.kubectl(f"-n step-ca patch statefulset step-ca -p '{json.dumps(patch)}'")
    authority.ready()

    def ask(name, common=None):
        assert authority.run(f"step certificate create {common or name} r.csr r.key {REQUEST} --san {name}").rc == 0
        return authority.run(
            "step ca sign r.csr tls.crt --force --provisioner devices --standalone"
            " --ca-url https://step-ca.step-ca.svc --root /root-ca/ca.crt"
        )

    yield ask
    authority.cluster.kubectl("-n step-ca delete networkpolicy test-device")


def test_a_device_only_gets_its_own_name(authority, device):
    """It proves that it has the name, which is not enough for the one of a service."""
    run = device(f"pc.{DEVICES}")
    assert run.rc == 0, run.stderr
    assert authority.certificate()["extensions"]["extended_key_usage"] == {"server_auth": True}
    assert authority.certificate()["subject"] == {"common_name": [f"pc.{DEVICES}"]}
    refused = device("api.vps.svc")
    assert refused.rc != 0
    logs = authority.cluster.kubectl("-n step-ca logs step-ca-0 -c step-ca")
    assert "only the name of a device is allowed" in logs
    for common in ("api.vps.svc", "www.example.com", "streaming_replica"):
        assert device(f"pc.{DEVICES}", common=common).rc != 0, "a device got the identity of a service"


def test_a_token_is_used_once(authority):
    remote = "--ca-url https://step-ca.step-ca.svc --root /root-ca/ca.crt"
    password = "--provisioner services --provisioner-password-file /password/password"
    assert authority.run(f"step ca token api.vps.svc {password} {remote} > token").rc == 0
    use = f"step ca certificate api.vps.svc tls.crt tls.key --force --token $(cat token) {remote}"
    assert authority.run(use).rc == 0
    assert authority.run(use).rc != 0
    assert "token already used" in authority.cluster.kubectl("-n step-ca logs step-ca-0 -c step-ca")


def test_survives_a_restart(authority):
    def pod():
        return authority.cluster.get("-n step-ca pods")[0]["metadata"]["uid"]

    def database():
        """Made once, when the database is empty."""
        return authority.cluster.kubectl("-n step-ca exec step-ca-0 -c step-ca -- stat -c %i:%Y /data/db/KEYREGISTRY")

    before = pod(), database()
    authority.cluster.kubectl("-n step-ca delete pod step-ca-0")
    authority.ready()
    assert pod() != before[0]
    assert database() == before[1]
    assert authority.ask("api.vps.svc").rc == 0


def test_renews_the_intermediate(authority):
    assert authority.ask("api.vps.svc").rc == 0
    authority.run("cp tls.crt previous.crt")
    before = authority.secrets()
    run = authority.script("renew")
    assert run.returncode == 0, run.stderr
    authority.ready()
    after = authority.secrets()
    assert {name for name in after if after[name] != before.get(name)} == {"step-ca/step-ca-intermediate"}
    assert eventually(lambda: authority.ask("api.vps.svc").rc == 0)
    for certificate in ("previous.crt", "tls.crt"):
        assert authority.run(f"step certificate verify {certificate} --roots /root-ca/ca.crt").rc == 0
    chains = [authority.run(f"tail -n 5 {name}").stdout for name in ("previous.crt", "tls.crt")]
    assert chains[0] != chains[1]


def test_uses_little_memory(authority):
    peak = authority.cluster.kubectl("-n step-ca exec step-ca-0 -c step-ca -- cat /sys/fs/cgroup/memory.peak")
    print(f"step-ca: {int(peak) // 2**20} MiB at most")
    assert int(peak) < 80 * 2**20
