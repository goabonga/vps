# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of OpenBao: who may call it, what each one reads, and what a restart leaves."""

import base64
import json
import os
import subprocess
import time
from pathlib import Path

import pytest
from served import WORK, eventually

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "openbao.py"
VALUE = "a value that only one application reads"

# Two clients in one pod, which only differ by their certificate: an application that the
# test gives secrets to, and a service that has none. "stranger" is in another namespace.
CLIENTS = """
apiVersion: v1
kind: Pod
metadata: {name: client, namespace: external-secrets}
spec:
  terminationGracePeriodSeconds: 0
  containers:
    - name: client
      image: IMAGE
      command: [sleep, infinity]
      env:
        - {name: HOME, value: /tmp}
        - {name: BAO_ADDR, value: "https://openbao.openbao.svc:8200"}
        - {name: BAO_CACERT, value: /app/ca.crt}
      volumeMounts:
        - {name: app, mountPath: /app}
        - {name: other, mountPath: /other}
  volumes:
    - {name: app, secret: {secretName: app-tls}}
    - {name: other, secret: {secretName: other-tls}}
---
apiVersion: v1
kind: Pod
metadata: {name: stranger, namespace: default}
spec:
  terminationGracePeriodSeconds: 0
  containers:
    - {name: client, image: IMAGE, command: [sleep, infinity]}
"""


def issue(cluster, namespace, service):
    """The certificate of a service, in the Secret <service>-tls."""
    name = f"{service}.{namespace}.svc"
    manifest = {
        "apiVersion": "cert-manager.io/v1",
        "kind": "Certificate",
        "metadata": {"name": service, "namespace": namespace},
        "spec": {
            "secretName": f"{service}-tls",
            "duration": "24h",
            "renewBefore": "8h",
            "privateKey": {"algorithm": "ECDSA", "size": 256},
            "commonName": name,
            "dnsNames": [name],
            "usages": ["server auth", "client auth"],
            "issuerRef": {"group": "certmanager.step.sm", "kind": "StepClusterIssuer", "name": "internal"},
        },
    }
    apply(cluster, json.dumps(manifest))
    cluster.kubectl(f"-n {namespace} wait certificate/{service} --for=condition=Ready --timeout=120s")


def renew(cluster):
    """Makes cert-manager renew the certificate of OpenBao now."""
    cluster.kubectl("-n openbao delete secret openbao-tls")


def apply(cluster, manifest):
    cluster.host.check_output(f"/usr/local/bin/k3s kubectl apply -f - <<'YAML'\n{manifest}\nYAML")


@pytest.fixture(scope="module")
def keys(tmp_path_factory):
    return tmp_path_factory.mktemp("openbao")


@pytest.fixture(scope="module")
def owner(shell):
    """Runs the script of the owner."""

    def run(*arguments, content=None):
        environment = {**os.environ, "KUBECTL": f"{shell} /usr/local/bin/k3s kubectl"}
        command = [SCRIPT, *map(str, arguments)]
        result = subprocess.run(command, env=environment, input=content, capture_output=True, text=True, check=False)
        print(result.stdout + result.stderr)
        return result

    return run


@pytest.fixture(scope="module")
def openbao(cluster, run_components, owner, keys):
    assert owner("init", "development", "--directory", keys).returncode == 0
    assert not (keys / "recovery.key").exists()

    def prepare():
        """The last key, and a secret written before an upgrade."""
        assert owner("init", "development", "--directory", keys).returncode == 0
        assert owner("put", "external-secrets/app", "before", content=VALUE).returncode == 0

    with run_components("openbao", started=prepare) as repository:
        image = cluster.get("-n openbao pods")[0]["spec"]["containers"][0]["image"]
        cluster.kubectl("create namespace external-secrets")
        for service in ("app", "other"):
            issue(cluster, "external-secrets", service)
        apply(cluster, CLIENTS.replace("IMAGE", image))
        cluster.kubectl("-n external-secrets wait pod/client --for=condition=Ready --timeout=120s")
        cluster.kubectl("wait pod/stranger --for=condition=Ready --timeout=120s")
        cluster.repository = repository
        yield cluster


@pytest.fixture(scope="module")
def client(openbao):
    """Runs a command with the certificate of a service, or with none."""

    def run(command, service=None):
        files = f"BAO_CLIENT_CERT=/{service}/tls.crt BAO_CLIENT_KEY=/{service}/tls.key" if service else ""
        return openbao.host.run(
            f"/usr/local/bin/k3s kubectl -n external-secrets exec client -- env {files} sh -ec '{command}'"
        )

    return run


LOGIN = "bao login -method=cert -token-only name=app.external-secrets"


def read(client, path):
    return client(f"export BAO_TOKEN=$({LOGIN}); bao kv get -field=value kv/{path}", "app")


@pytest.fixture(scope="module")
def application(openbao, client):
    """Gives secrets to an application, as a commit does. Flux first checks what OpenBao needs."""
    assert client(LOGIN, "app").rc != 0
    path = f"{WORK}/repository/kubernetes/components/openbao/config/applications"
    openbao.host.check_output(f"echo external-secrets/app >> {path}")
    openbao.repository.commit_all()
    now = time.time_ns()
    for kind, name in (("gitrepository", "cluster"), ("kustomization", "openbao")):
        openbao.kubectl(f"-n flux-system annotate {kind} {name} reconcile.fluxcd.io/requestedAt={now} --overwrite")
    assert eventually(lambda: client(LOGIN, "app").rc == 0, 420)


@pytest.fixture(scope="module")
def written(application, owner):
    """A secret of the application, and one of another."""
    for owned in ("external-secrets/app", "vps/api"):
        run = owner("put", owned, "test", content=VALUE)
        assert run.returncode == 0
        assert VALUE not in run.stdout + run.stderr


def test_refuses_who_has_no_certificate(openbao, client):
    assert client("bao status", "other").rc == 0
    assert client("bao status").rc != 0
    # A client that writes at once may lose the reason with the connection: this one waits.
    address = openbao.kubectl("-n openbao get service openbao -o jsonpath={.spec.clusterIP}")
    run = openbao.host.run(f"sleep 2 | openssl s_client -connect {address}:8200 -servername openbao.openbao.svc")
    assert "certificate required" in run.stderr


def test_refuses_a_certificate_with_another_name(client, application):
    for role in ("app.external-secrets", "admin"):
        run = client(f"bao login -method=cert -token-only name={role}", "other")
        assert run.rc != 0
        assert "no chain matching all constraints" in run.stderr


def test_is_out_of_reach_from_another_namespace(openbao):
    call = "exec client -- nc -z -w 5 openbao.openbao.svc 8200"
    assert openbao.host.run(f"/usr/local/bin/k3s kubectl -n external-secrets {call}").rc == 0
    assert openbao.host.run(f"/usr/local/bin/k3s kubectl {call.replace('client', 'stranger')}").rc != 0


def test_an_application_reads_its_secrets_only(openbao, client, written):
    assert read(client, "external-secrets/app/test").stdout == VALUE
    run = read(client, "vps/api/test")
    assert run.rc != 0
    assert "permission denied" in run.stderr
    logs = openbao.kubectl("-n openbao logs openbao-0 --container=openbao")
    assert "kv/data/vps/api/test" in logs
    assert VALUE not in logs


def test_makes_a_key_once_that_nobody_sees(client, application, owner):
    first = owner("make", "external-secrets/app", "made")
    assert first.returncode == 0 and "is written" in first.stdout
    key = read(client, "external-secrets/app/made").stdout
    assert len(base64.b64decode(key, validate=True)) == 32
    again = owner("make", "external-secrets/app", "made")
    assert again.returncode == 0 and "it is kept" in again.stdout
    assert read(client, "external-secrets/app/made").stdout == key
    for run in (first, again):
        assert key not in run.stdout + run.stderr


def test_two_applications_share_a_secret_that_nobody_sees(openbao, client, application, owner):
    """The second one is of an application that reads nothing here: only its version shows."""

    def versions(path):
        login = "export BAO_TOKEN=$(bao login -method=cert -token-only name=admin)"
        asked = f"{login}; bao kv metadata get -format=json kv/{path}/shared"
        return json.loads(openbao.kubectl(f"-n openbao exec openbao-0 -c configure -- sh -c '{asked}'"))["data"]["current_version"]

    seen = []
    for version in (1, 2):
        run = owner("share", "external-secrets/app", "vps/api", "shared")
        assert run.returncode == 0
        seen.append(read(client, "external-secrets/app/shared").stdout)
        assert len(seen[-1]) == 64 and seen[-1] not in run.stdout + run.stderr
        assert versions("external-secrets/app") == versions("vps/api") == version
    assert seen[0] != seen[1]


def test_has_the_secrets_written_before_an_upgrade(client, application):
    assert read(client, "external-secrets/app/before").stdout == VALUE


def test_gives_its_metrics_to_a_certificate(openbao):
    """As alloy asks for them: with this header, and no token."""
    address = openbao.kubectl("-n openbao get service openbao -o jsonpath={.spec.clusterIP}")
    secret = openbao.kubectl("-n external-secrets get secret other-tls -o json")
    files = {name: base64.b64decode(value).decode() for name, value in json.loads(secret)["data"].items()}
    directory = openbao.host.check_output("mktemp -d")
    try:
        for name, content in files.items():
            openbao.host.check_output(f"cat > {directory}/{name} <<'PEM'\n{content}\nPEM")
        answer = openbao.host.check_output(
            f"cd {directory} && curl -sS --fail --cacert ca.crt --cert tls.crt --key tls.key"
            f" --resolve openbao.openbao.svc:8200:{address} -H 'Accept: application/openmetrics-text;version=1.0.0'"
            " https://openbao.openbao.svc:8200/v1/sys/metrics"
        )
    finally:
        openbao.host.check_output(f"rm -r {directory}")
    unlocked = [line for line in answer.splitlines() if line.startswith("vault_core_unsealed{")]
    assert {line.split()[-1] for line in unlocked} == {"1"}


def test_the_keys_are_made_once(openbao, owner, keys, tmp_path):
    before = {path.name: path.read_bytes() for path in keys.iterdir()}
    assert before.keys() == {"seal.key", "recovery.key"}
    assert {path.stat().st_mode & 0o777 for path in keys.iterdir()} == {0o600}
    assert owner("init", "development", "--directory", keys).returncode == 0
    assert {path.name: path.read_bytes() for path in keys.iterdir()} == before
    # From another computer, it must not replace what this one made.
    run = owner("init", "development", "--directory", tmp_path)
    assert run.returncode != 0
    assert list(tmp_path.iterdir()) == []


def test_unlocks_by_itself_and_keeps_its_data(openbao, client, written):
    def pod():
        return openbao.get("-n openbao pods --selector app.kubernetes.io/name=openbao")[0]["metadata"]["uid"]

    before = pod()
    openbao.kubectl("-n openbao delete pod openbao-0")
    openbao.kubectl("-n openbao rollout status statefulset/openbao --timeout=180s")
    assert pod() != before
    assert eventually(lambda: read(client, "external-secrets/app/test").stdout == VALUE)


def test_uses_a_renewed_certificate_without_a_restart(openbao, client):
    address = openbao.kubectl("-n openbao get service openbao -o jsonpath={.spec.clusterIP}")

    def served():
        call = f"openssl s_client -connect {address}:8200 -servername openbao.openbao.svc < /dev/null 2>/dev/null"
        return openbao.host.run(f"{call} | openssl x509 -noout -serial").stdout

    def restarts():
        pod = openbao.get("-n openbao pods --selector app.kubernetes.io/name=openbao")[0]
        return pod["metadata"]["uid"], [c["restartCount"] for c in pod["status"]["containerStatuses"]]

    before, pod = served(), restarts()
    assert before
    renew(openbao)
    assert eventually(lambda: served() not in ("", before), 240)
    assert client("bao status", "app").rc == 0
    assert restarts() == pod
