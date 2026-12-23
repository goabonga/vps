# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the public gateway, and of the certificate that it gets as in production.

Let's Encrypt cannot reach this host: Pebble, its test server, does the same thing in the
cluster. It starts after the gateway, as when the public names do not point here yet.
"""

import base64
import json

import pytest
from served import eventually

IMAGE = (
    "registry.k8s.io/e2e-test-images/agnhost:2.53"
    "@sha256:99c6b4bb4a1e1df3f0b3752168c89358794d02258ebebc26bf21c29399011a85"
)
PEBBLE = "ghcr.io/letsencrypt/pebble:2.10.3@sha256:0c81f05db371f436c97fb894bd6d2ab8fc9c8e2ce40f8bef8a8e15941bcd75ef"
KUBECTL = "/usr/local/bin/k3s kubectl"
NAME = "vps.test"
SERVER = "https://pebble.acmetest.svc.cluster.local:14000/dir"
FILES = "/root/goabonga-vps-acme-test"
SETTINGS = {
    "gateway": {"gateway_issuer": "letsencrypt-production", "gateway_names": json.dumps([NAME])},
    "letsencrypt": {"letsencrypt_staging_server": SERVER, "letsencrypt_production_server": SERVER},
}
CONFIGURATION = {
    "pebble": {
        "listenAddress": "0.0.0.0:14000",
        "managementListenAddress": "0.0.0.0:15000",
        "certificate": "/files/tls.crt",
        "privateKey": "/files/tls.key",
        "httpPort": 80,
        "tlsPort": 443,
    }
}
AUTHORITY = f"""
apiVersion: apps/v1
kind: Deployment
metadata: {{name: pebble, namespace: acmetest}}
spec:
  selector: {{matchLabels: {{app: pebble}}}}
  template:
    metadata: {{labels: {{app: pebble}}}}
    spec:
      containers:
        - name: pebble
          image: {PEBBLE}
          args: [-config, /files/config.json]
          env: [{{name: PEBBLE_VA_NOSLEEP, value: "1"}}, {{name: PEBBLE_WFE_NONCEREJECT, value: "0"}}]
          volumeMounts: [{{name: files, mountPath: /files}}]
      volumes: [{{name: files, secret: {{secretName: pebble}}}}]
---
apiVersion: v1
kind: Service
metadata: {{name: pebble, namespace: acmetest}}
spec: {{selector: {{app: pebble}}, ports: [{{port: 14000}}]}}
---
# What production allows for Let's Encrypt.
apiVersion: cilium.io/v2
kind: CiliumNetworkPolicy
metadata: {{name: acmetest, namespace: cert-manager}}
spec:
  endpointSelector: {{matchLabels: {{app.kubernetes.io/name: cert-manager}}}}
  egress: [{{toEndpoints: [{{matchLabels: {{"k8s:io.kubernetes.pod.namespace": acmetest}}}}]}}]
"""
SERVICE = """
apiVersion: v1
kind: Namespace
metadata: {{name: {name}, labels: {{{labels}}}}}
---
apiVersion: v1
kind: Pod
metadata: {{name: web, namespace: {name}, labels: {{app: web}}}}
spec: {{containers: [{{name: web, image: "{image}", args: [netexec, --http-port=8080]}}]}}
---
apiVersion: v1
kind: Service
metadata: {{name: web, namespace: {name}}}
spec: {{selector: {{app: web}}, ports: [{{port: 8080}}]}}
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata: {{name: web, namespace: {name}}}
spec:
  parentRefs: [{{name: public, namespace: gateway}}]
  hostnames: [{host}]
  rules: [{{backendRefs: [{{name: web, port: 8080}}]}}]
"""


class Gateway:
    def __init__(self, cluster):
        self.cluster = cluster
        self.host = cluster.host
        jsonpath = "jsonpath='{.items[0].status.addresses[?(@.type==\"InternalIP\")].address}'"
        self.address = cluster.kubectl(f"get nodes -o {jsonpath}").strip("'")

    def apply(self, objects):
        return self.host.check_output(f"{KUBECTL} apply -f - <<'YAML'\n{objects}\nYAML")

    def call(self, url, options=""):
        """The page, then the status and the redirection."""
        found = [f"--resolve {name}:{port}:{self.address}" for name in (NAME, f"no.{NAME}") for port in (80, 443)]
        command = f"curl -s --max-time 5 {' '.join(found)} {options} -w '\\n%{{http_code}} %{{redirect_url}}' {url}"
        return self.host.run(command).stdout.strip()

    def certificate(self):
        """What cert-manager says of the certificate of the gateway."""
        found = json.loads(self.cluster.kubectl("-n gateway get certificate public -o json"))
        return {c["type"]: c["status"] for c in found.get("status", {}).get("conditions", [])}


@pytest.fixture(scope="module")
def gateway(cluster, run_components):
    """The gateway before anything answers for its name, and its certificate."""
    with run_components("letsencrypt", settings=SETTINGS):
        yield Gateway(cluster)


@pytest.fixture(scope="module")
def certified(gateway):
    """The gateway once its name points at it, and the authority runs."""
    host = gateway.host
    name = "pebble.acmetest.svc.cluster.local"
    host.check_output(
        f"mkdir -m 700 {FILES} && cd {FILES} && openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 "
        f"-noenc -keyout tls.key -out tls.crt -days 2 -subj /CN={name} -addext subjectAltName=DNS:{name} 2>&1"
    )
    host.check_output(f"cat > {FILES}/config.json <<'JSON'\n{json.dumps(CONFIGURATION)}\nJSON")
    gateway.cluster.kubectl("create namespace acmetest")
    gateway.cluster.kubectl(f"-n acmetest create secret generic pebble --from-file={FILES}")
    trusted = base64.b64encode(host.check_output(f"cat {FILES}/tls.crt").encode()).decode()
    host.check_output(f"rm -r {FILES}")
    gateway.apply(AUTHORITY)
    gateway.cluster.kubectl("-n acmetest rollout status deployment/pebble --timeout=120s")
    zone = f"{NAME}:53 {{\n  hosts {{\n    {gateway.address} {NAME}\n  }}\n}}"
    gateway.cluster.kubectl(f"-n kube-system create configmap coredns-custom --from-literal=test.server='{zone}'")
    gateway.cluster.kubectl("-n kube-system rollout restart deployment/coredns")
    gateway.cluster.kubectl("-n kube-system rollout status deployment/coredns --timeout=120s")
    patch = json.dumps({"spec": {"acme": {"caBundle": trusted}}})
    gateway.cluster.kubectl(f"-n gateway patch issuer letsencrypt-production --type=merge -p '{patch}'")
    assert eventually(lambda: gateway.certificate().get("Ready") == "True", 180), gateway.cluster.kubectl(
        "-n gateway describe issuers,certificates,orders,challenges"
    )
    return gateway


def test_a_certificate_that_waits_blocks_nothing(gateway):
    """Flux says that everything is ready: a deployment is not held by the public names."""
    assert set(gateway.cluster.states().values()) == {"ready"}
    assert gateway.certificate()["Ready"] == "False"


def test_http_goes_to_https_without_a_certificate(gateway):
    page = f"'http://{NAME}/page?a=b'"
    assert eventually(lambda: gateway.call(page) == f"301 https://{NAME}:443/page?a=b"), gateway.call(page)


def test_the_name_is_proved_through_the_gateway(certified):
    def shown():
        return certified.host.run(
            f"openssl s_client -connect {certified.address}:443 -servername {NAME} < /dev/null 2>/dev/null"
            " | openssl x509 -noout -issuer -ext subjectAltName"
        ).stdout

    # The gateway serves the certificate a little after it is ready.
    assert eventually(lambda: "Pebble" in shown()), shown()
    assert f"DNS:{NAME}" in shown()
    # Nothing of the challenge is left behind.
    assert eventually(lambda: not certified.cluster.get("-n gateway pods"))
    assert certified.call(f"http://{NAME}/") == f"301 https://{NAME}:443/"


def test_only_an_allowed_namespace_is_published(certified):
    for name, labels, host in (("webtest", "public-gateway: allowed", NAME), ("webtest-no", "", f"no.{NAME}")):
        certified.apply(SERVICE.format(name=name, labels=labels, host=host, image=IMAGE))
        certified.cluster.kubectl(f"-n {name} wait --for=condition=Ready pod/web --timeout=120s")
    assert eventually(lambda: certified.call(f"https://{NAME}/hostname", "-k") == "web\n200")
    assert certified.call(f"https://no.{NAME}/hostname", "-k").endswith("404")
    reasons = {}
    for route in certified.cluster.get("-A httproutes"):
        conditions = [c for parent in route["status"]["parents"] for c in parent["conditions"]]
        reasons[route["metadata"]["namespace"]] = {c["reason"] for c in conditions if c["type"] == "Accepted"}
    assert reasons["webtest"] == {"Accepted"}
    assert reasons["webtest-no"] == {"NotAllowedByListeners"}


def test_an_application_does_not_answer_over_http(certified):
    """Its route is only attached to HTTPS: HTTP still redirects."""
    assert certified.call(f"http://{NAME}/hostname") == f"301 https://{NAME}:443/hostname"
