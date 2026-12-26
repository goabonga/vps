# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of cert-manager, approver-policy and trust-manager, with an authority made here."""

import json

import pytest
from served import eventually

IMAGE = (
    "registry.k8s.io/e2e-test-images/agnhost:2.53"
    "@sha256:99c6b4bb4a1e1df3f0b3752168c89358794d02258ebebc26bf21c29399011a85"
)
KUBECTL = "/usr/local/bin/k3s kubectl"
AUTHORITY = """
apiVersion: v1
kind: Namespace
metadata: {name: certtest}
---
apiVersion: policy.cert-manager.io/v1alpha1
kind: CertificateRequestPolicy
metadata: {name: certtest-root}
spec:
  allowed: {isCA: true, commonName: {value: certtest}}
  selector: {issuerRef: {kind: Issuer, name: root}, namespace: {matchNames: [certtest]}}
---
apiVersion: policy.cert-manager.io/v1alpha1
kind: CertificateRequestPolicy
metadata: {name: certtest}
spec:
  allowed: {dnsNames: {values: [web.certtest.svc]}, usages: [server auth, client auth]}
  selector: {issuerRef: {kind: Issuer, name: certtest}, namespace: {matchNames: [certtest]}}
---
apiVersion: cert-manager.io/v1
kind: Issuer
metadata: {name: root, namespace: certtest}
spec: {selfSigned: {}}
---
apiVersion: cert-manager.io/v1
kind: Certificate
metadata: {name: certtest, namespace: certtest}
spec:
  isCA: true
  commonName: certtest
  secretName: certtest
  privateKey: {algorithm: ECDSA}
  issuerRef: {name: root}
---
apiVersion: cert-manager.io/v1
kind: Issuer
metadata: {name: certtest, namespace: certtest}
spec: {ca: {secretName: certtest}}
---
apiVersion: trust.cert-manager.io/v1alpha1
kind: Bundle
metadata: {name: certtest}
spec:
  sources: [{configMap: {name: certtest-root, key: ca.crt}}]
  target: {configMap: {key: ca.crt}}
---
apiVersion: cert-manager.io/v1
kind: Certificate
metadata: {name: web, namespace: certtest}
spec:
  secretName: web-tls
  dnsNames: [web.certtest.svc]
  usages: [server auth, client auth]
  privateKey: {algorithm: ECDSA, rotationPolicy: Always}
  issuerRef: {name: certtest}
"""


@pytest.fixture(scope="module")
def running(cluster, run_components):
    with run_components("cert-manager"):
        cluster.host.check_output(f"{KUBECTL} apply -f - <<'YAML'\n{AUTHORITY}\nYAML")
        yield cluster


@pytest.fixture(scope="module")
def certificate(running):
    """Reads the certificate and the key that a workload gets, once there are some."""

    def read():
        found = running.kubectl("-n certtest get secret web-tls --ignore-not-found -o json")
        return json.loads(found).get("data", {}) if found else {}

    assert eventually(lambda: "tls.crt" in read())
    return read


def test_the_pods_have_only_what_they_need(running):
    pods = running.get("-n cert-manager pods")
    names = {pod["metadata"]["labels"]["app.kubernetes.io/name"] for pod in pods}
    assert names == {
        "cert-manager",
        "webhook",
        "cainjector",
        "cert-manager-approver-policy",
        "trust-manager",
    }
    for container in (container for pod in pods for container in pod["spec"]["containers"]):
        assert "@sha256:" in container["image"]
        assert container["resources"]["limits"]["memory"]


def test_a_workload_gets_a_certificate_of_the_authority(running, certificate):
    host = running.host
    for name in ("ca.crt", "tls.crt"):
        host.check_output(f"echo {certificate()[name]} | base64 -d > /tmp/certtest-{name}")
    try:
        host.check_output("openssl verify -CAfile /tmp/certtest-ca.crt /tmp/certtest-tls.crt")
        shown = host.check_output("openssl x509 -in /tmp/certtest-tls.crt -noout -ext subjectAltName,extendedKeyUsage")
    finally:
        host.check_output("rm /tmp/certtest-*")
    assert "DNS:web.certtest.svc" in shown
    assert "TLS Web Server Authentication, TLS Web Client Authentication" in shown


def test_a_renewed_certificate_has_a_new_key(running, certificate):
    before = certificate()
    running.kubectl("-n certtest delete secret web-tls")
    assert eventually(lambda: "tls.crt" in certificate())
    after = certificate()
    assert after["tls.key"] != before["tls.key"]
    assert after["ca.crt"] == before["ca.crt"]


def test_a_new_namespace_gets_the_authority(running, certificate):
    """The root is given by a ConfigMap of the namespace cert-manager, as it holds no key."""
    root = running.host.check_output(f"echo {certificate()['ca.crt']} | base64 -d")
    running.kubectl(f"-n cert-manager create configmap certtest-root --from-literal=ca.crt='{root}'")
    running.kubectl("create namespace certtest-new")
    read = "-n certtest-new get configmap certtest --ignore-not-found -o jsonpath='{.data.ca\\.crt}'"
    assert eventually(lambda: root.strip() in running.kubectl(read)), running.kubectl("describe bundle certtest")


def test_a_wrong_certificate_is_refused(running):
    wrong = AUTHORITY.split("---")[-1].replace("dnsNames: [web.certtest.svc]", "duration: 1s")
    result = running.host.run(f"{KUBECTL} apply -f - <<'YAML'\n{wrong}\nYAML")
    assert result.rc != 0
    assert "webhook.cert-manager.io" in result.stderr


def test_only_what_a_policy_allows_is_signed(running, certificate):
    """The default approver is off: a request without a policy waits, and is never signed."""
    wanted = AUTHORITY.split("---")[-1]
    other = wanted.replace("web", "other")
    free = wanted.replace("web", "free").replace("issuerRef: {name: certtest}", "issuerRef: {name: free}")
    issuer = "apiVersion: cert-manager.io/v1\nkind: Issuer\nmetadata: {name: free, namespace: certtest}\nspec: {selfSigned: {}}"
    running.host.check_output(f"{KUBECTL} apply -f - <<'YAML'\n{issuer}\n---\n{free}\n---\n{other}\nYAML")

    def conditions(name):
        key = "cert-manager.io/certificate-name"
        requests = running.get("-n certtest certificaterequests")
        of_name = [r for r in requests if r["metadata"]["annotations"][key] == name]
        return {c["type"]: c["status"] for r in of_name for c in r.get("status", {}).get("conditions", [])}

    assert eventually(lambda: conditions("other").get("Denied") == "True"), conditions("other")
    assert not {"Approved", "Denied"} & conditions("free").keys()
    assert not running.kubectl("-n certtest get secret other-tls free-tls --ignore-not-found -o name")


@pytest.mark.parametrize(
    "service",
    [
        "cert-manager-webhook:443",
        "cert-manager-approver-policy:443",
        "trust-manager:443",
        "cert-manager:9402",
    ],
)
def test_the_other_pods_cannot_call_it(running, service):
    host, port = service.split(":")
    command = f"connect {host}.cert-manager.svc.cluster.local:{port} --timeout=3s"
    result = running.host.run(
        f"{KUBECTL} -n certtest run caller-{host} --image={IMAGE} --restart=Never --rm -i --quiet -- {command}"
    )
    assert "TIMEOUT" in result.stdout + result.stderr
