# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of External Secrets: applications get their secrets of OpenBao, and only theirs."""

import base64
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path

import pytest
from served import WORK, eventually

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "openbao.py"
CONTROLLER = "deployment/external-secrets"
# Two applications of a namespace, and one of another. step-ca only signs for the namespaces
# that its configuration lists: these two are.
APPLICATIONS = ("vps/one", "vps/two", "redis/one")

# What an application has in its namespace: its certificate and its store.
APPLICATION = """
apiVersion: cert-manager.io/v1
kind: Certificate
metadata: {name: SERVICE, namespace: NAMESPACE}
spec:
  secretName: SERVICE-tls
  commonName: SERVICE.NAMESPACE.svc
  dnsNames: [SERVICE.NAMESPACE.svc]
  duration: 24h
  renewBefore: 8h
  privateKey: {algorithm: ECDSA, size: 256, rotationPolicy: Always}
  usages: [digital signature, server auth, client auth]
  issuerRef: {group: certmanager.step.sm, kind: StepClusterIssuer, name: internal}
---
apiVersion: external-secrets.io/v1
kind: SecretStore
metadata: {name: SERVICE, namespace: NAMESPACE}
spec:
  provider:
    vault:
      server: https://openbao.openbao.svc:8200
      path: kv
      version: v2
      caProvider: {type: ConfigMap, name: internal-ca, key: ca.crt}
      auth:
        cert:
          vaultRole: SERVICE.NAMESPACE
          clientCert: {name: SERVICE-tls, key: tls.crt}
          secretRef: {name: SERVICE-tls, key: tls.key}
"""

WANTED = """
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata: {name: NAME, namespace: NAMESPACE}
spec:
  refreshInterval: 5s
  secretStoreRef: {kind: SecretStore, name: SERVICE}
  target: {name: NAME}
  data:
    - secretKey: password
      remoteRef: {key: KEY, property: value}
"""


class Secrets:
    def __init__(self, cluster, shell):
        self.cluster = cluster
        self.shell = shell

    def owner(self, *arguments, content=None):
        """Runs the script of the owner."""
        environment = {**os.environ, "KUBECTL": f"{self.shell} /usr/local/bin/k3s kubectl"}
        run = subprocess.run([SCRIPT, *map(str, arguments)], env=environment, input=content, text=True, check=True)
        return run.returncode

    def known(self):
        """Whether OpenBao, which restarts with its new list, knows the applications."""
        run = "BAO_TOKEN=$(bao login -method=cert -token-only name=admin) bao list auth/cert/certs"
        listed = self.cluster.host.run(
            f"/usr/local/bin/k3s kubectl -n openbao exec openbao-0 --container=configure -- sh -ec '{run}'"
        ).stdout.split()
        return all(".".join(reversed(application.split("/"))) in listed for application in APPLICATIONS)

    def write(self, application, name, value):
        self.owner("put", application, name, content=value)

    def apply(self, content):
        return self.cluster.host.run(f"/usr/local/bin/k3s kubectl apply -f - <<'YAML'\n{content}\nYAML")

    def ask(self, application, name, key):
        """Asks for a secret in the Secret `name`, through the store of the application."""
        namespace, service = application.split("/")
        content = WANTED.replace("NAMESPACE", namespace).replace("SERVICE", service)
        run = self.apply(content.replace("NAME", name).replace("KEY", key))
        assert run.rc == 0, run.stderr

    def value(self, namespace, name):
        get = f"-n {namespace} get secret {name} --ignore-not-found -o jsonpath={{.data.password}}"
        return base64.b64decode(self.cluster.kubectl(get)).decode()

    def ready(self, namespace, name, kind="externalsecret"):
        read = json.loads(self.cluster.kubectl(f"-n {namespace} get {kind} {name} -o json"))
        conditions = read.get("status", {}).get("conditions", [])
        return next((c["status"] for c in conditions if c["type"] == "Ready"), "")

    def errors(self, name):
        """What the controller says of a secret that it could not read."""
        lines = self.cluster.kubectl(f"-n external-secrets logs {CONTROLLER}").splitlines()
        return [line for line in lines if name in line and '"error"' in line]


@pytest.fixture(scope="module")
def secrets(cluster, shell, run_components, tmp_path_factory):
    keys = tmp_path_factory.mktemp("openbao")
    secrets = Secrets(cluster, shell)
    secrets.owner("init", "development", "--directory", keys)
    with run_components("openbao", "external-secrets", seconds=600) as repository:
        # Gives secrets to the applications, as a commit does.
        path = f"{WORK}/repository/kubernetes/components/openbao/config/applications"
        for application in APPLICATIONS:
            cluster.host.check_output(f"echo {application} >> {path}")
        repository.commit_all()
        now = time.time_ns()
        for kind, name in (("gitrepository", "cluster"), ("kustomization", "openbao")):
            cluster.kubectl(f"-n flux-system annotate {kind} {name} reconcile.fluxcd.io/requestedAt={now} --overwrite")
        assert eventually(secrets.known, 420)
        for namespace in ("vps", "redis"):
            cluster.kubectl(f"create namespace {namespace}")
        for application in APPLICATIONS:
            namespace, service = application.split("/")
            run = secrets.apply(APPLICATION.replace("NAMESPACE", namespace).replace("SERVICE", service))
            assert run.rc == 0, run.stderr
            cluster.kubectl(f"-n {namespace} wait certificate/{service} --for=condition=Ready --timeout=120s")
        yield secrets


@pytest.fixture(scope="module")
def copied(secrets):
    """The secret "database" of the application vps/one."""
    secrets.write("vps/one", "database", "the-first-value")
    secrets.ask("vps/one", "database", "vps/one/database")
    assert eventually(lambda: secrets.value("vps", "database") == "the-first-value"), secrets.errors("database")[-3:]


def test_a_secret_arrives_in_its_namespace(copied, secrets):
    assert eventually(lambda: secrets.ready("vps", "one", "secretstore") == "True")
    assert secrets.ready("vps", "database") == "True"


def test_a_changed_value_is_copied_again(copied, secrets):
    secrets.write("vps/one", "database", "the-second-value")
    assert eventually(lambda: secrets.value("vps", "database") == "the-second-value")


@pytest.mark.parametrize("application", ["redis/one", "vps/two"], ids=["another namespace", "same namespace"])
def test_an_application_cannot_read_the_secrets_of_another(copied, secrets, application):
    namespace, service = application.split("/")
    secrets.write(application, "own", "the-own-value")
    secrets.ask(application, f"own-{service}", f"{application}/own")
    assert eventually(lambda: secrets.value(namespace, f"own-{service}") == "the-own-value"), secrets.errors("own")[-3:]
    secrets.ask(application, f"stolen-{service}", "vps/one/database")
    assert eventually(lambda: secrets.ready(namespace, f"stolen-{service}") == "False")
    errors = secrets.errors(f"stolen-{service}")
    assert any("permission denied" in line for line in errors), errors
    assert secrets.value(namespace, f"stolen-{service}") == ""


def test_the_controller_cannot_act_as_another_program(cluster, copied):
    who = "--as=system:serviceaccount:external-secrets:external-secrets"
    ask = f"auth can-i create serviceaccounts/default --subresource=token -n vps {who}"
    assert cluster.host.run(f"/usr/local/bin/k3s kubectl {ask}").stdout.strip() == "no"


def refuses_a_wrong_secret(secrets):
    """The API server trusts the certificate that cert-manager made for the webhook."""
    wrong = WANTED.replace("NAMESPACE", "vps").replace("NAME", "wrong").replace("SERVICE", "one")
    run = secrets.apply(wrong[: wrong.index("  data:")])
    assert run.rc != 0
    assert "validate.externalsecret.external-secrets.io" in run.stderr
    assert "denied the request" in run.stderr


def test_the_webhook_refuses_a_wrong_secret(copied, secrets):
    refuses_a_wrong_secret(secrets)


def test_a_renewed_certificate_is_used_without_a_restart(cluster, copied, secrets):
    pods = "-n external-secrets get pods -o jsonpath='{.items[*].metadata.uid}'"
    certificate = "-n vps get secret one-tls --ignore-not-found -o jsonpath='{.data.tls\\.crt}'"
    before, old = cluster.kubectl(pods), cluster.kubectl(certificate)
    cluster.kubectl("-n vps delete secret one-tls")
    assert eventually(lambda: len(cluster.kubectl(certificate)) > 100)
    assert cluster.kubectl(certificate) != old
    secrets.write("vps/one", "database", "the-third-value")
    assert eventually(lambda: secrets.value("vps", "database") == "the-third-value")
    assert cluster.kubectl(pods) == before


def test_no_value_is_in_the_logs(cluster, copied):
    chosen = "-l app.kubernetes.io/instance=external-secrets"
    logs = cluster.kubectl(f"-n external-secrets logs --all-containers --tail=-1 {chosen}")
    assert "database" in logs
    for value in ("the-first-value", "the-second-value", "the-third-value", "the-own-value"):
        assert value not in logs
        assert base64.b64encode(value.encode()).decode() not in logs


def test_only_what_is_used_is_installed(cluster, copied):
    names = cluster.kubectl("get crd -o name").splitlines()
    found = {name.split("/")[1] for name in names if name.endswith("external-secrets.io")}
    assert found == {
        "externalsecrets.external-secrets.io",
        "secretstores.external-secrets.io",
        # Not used, but the controller does not run without it.
        "generatorstates.generators.external-secrets.io",
    }
    assert cluster.get("generatorstates -A") == []
    print(cluster.host.run("/usr/local/bin/k3s kubectl top pods -A").stdout)


def test_the_webhook_serves_a_renewed_certificate(cluster, copied, secrets):
    address = cluster.kubectl("-n external-secrets get service external-secrets-webhook -o jsonpath={.spec.clusterIP}")

    def served():
        call = f"openssl s_client -connect {address}:443 < /dev/null 2>/dev/null"
        return cluster.host.run(f"{call} | openssl x509 -noout -serial").stdout

    before = served()
    assert before
    cluster.kubectl("-n external-secrets delete secret external-secrets-webhook")
    assert eventually(lambda: served() not in ("", before), 240)
    refuses_a_wrong_secret(secrets)


# The last test: the time of the others counts, and the webhook has its renewed certificate.
@pytest.mark.parametrize("name", ["external-secrets", "external-secrets-webhook"])
def test_nothing_restarts(cluster, copied, name):
    def restarts():
        pod = cluster.get(f"-n external-secrets pods -l app.kubernetes.io/name={name}")[0]
        return pod["status"]["containerStatuses"][0]["restartCount"]

    def logs(options=""):
        return cluster.kubectl(f"-n external-secrets logs deployment/{name} --tail=-1 {options}")

    def age():
        """How long the program has run, in seconds."""
        pod = cluster.get(f"-n external-secrets pods -l app.kubernetes.io/name={name}")[0]
        running = pod["status"]["containerStatuses"][0]["state"].get("running")
        now = int(cluster.host.check_output("date +%s"))
        return now - datetime.fromisoformat(running["startedAt"]).timestamp() if running else 0

    checks = logs().count('"certs are valid"')

    def proved():
        if name == "external-secrets-webhook":
            return logs().count('"certs are valid"') > checks
        # It waits 2 minutes for what it watches, then stops.
        return age() > 150

    eventually(lambda: restarts() or proved(), 240)
    said = logs() + (logs("--previous") if restarts() else "")
    assert "should be installed before calling Start" not in said
    assert "certs are not valid" not in said
    assert restarts() == 0
    assert proved()
