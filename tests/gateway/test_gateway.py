# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the public gateway, and of the certificate that it gets as in production.

Let's Encrypt cannot reach this host: Pebble, its test server, does the same thing in the
cluster. It starts after the gateway, as when the public names do not point here yet.
"""

import base64
import json
import re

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
# A caller that is not the host: a network namespace, linked by a veth pair that Cilium serves.
OUTSIDE, LINK = "gwtest", "veth-gwtest"
LINKED, CALLER, OTHER = "10.201.253.1", "10.201.253.2", "10.201.253.3"
FIREWALL = ("/etc/goabonga-vps-firewall.nft", "/etc/systemd/system/goabonga-vps-firewall.service")
KEPT = "/root/goabonga-vps-firewall-kept.tar"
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

    def from_outside(self, path, source=CALLER, options=""):
        """What an address of the outside gets from the application."""
        command = f"curl -sk --max-time 5 --interface {source} --resolve {NAME}:443:{self.address} {options}"
        return self.host.run(f"ip netns exec {OUTSIDE} {command} 'https://{NAME}{path}'").stdout.strip()

    def certificate(self):
        """What cert-manager says of the certificate of the gateway."""
        found = json.loads(self.cluster.kubectl("-n gateway get certificate public -o json"))
        return {c["type"]: c["status"] for c in found.get("status", {}).get("conditions", [])}


@pytest.fixture(scope="module")
def outside(cluster):
    host = cluster.host
    host.check_output(
        f"ip netns add {OUTSIDE} && ip link add {LINK} type veth peer name eth0 netns {OUTSIDE}"
        f" && ip addr add {LINKED}/24 dev {LINK} && ip link set {LINK} up"
        f" && ip -n {OUTSIDE} addr add {CALLER}/24 dev eth0 && ip -n {OUTSIDE} addr add {OTHER}/24 dev eth0"
        f" && ip -n {OUTSIDE} link set eth0 up && ip -n {OUTSIDE} route add default via {LINKED}"
    )
    yield LINK
    host.run(f"ip netns del {OUTSIDE}; ip link del {LINK}")


@pytest.fixture(scope="module")
def gateway(cluster, run_components, outside):
    """The gateway before anything answers for its name, and its certificate."""
    devices = {"cilium": {"cilium_devices": json.dumps([cluster.main, outside])}}
    with run_components("letsencrypt", settings={**SETTINGS, **devices}):
        # Cilium only reads its interfaces when it starts.
        cluster.kubectl("-n kube-system rollout restart daemonset/cilium")
        cluster.kubectl("-n kube-system rollout status daemonset/cilium --timeout=180s")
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


@pytest.fixture(scope="module")
def published(certified):
    certified.apply(SERVICE.format(name="webtest", labels="public-gateway: allowed", host=NAME, image=IMAGE))
    certified.cluster.kubectl("-n webtest wait --for=condition=Ready pod/web --timeout=120s")
    assert eventually(lambda: certified.from_outside("/hostname") == "web"), certified.from_outside(
        "/hostname", options="-v"
    )
    return certified


@pytest.fixture
def limited(published, run_role):
    """The gateway behind the firewall, which lets one address make a few connections."""
    host = published.host
    before = [path for path in FIREWALL if host.file(path).exists]
    if before:
        host.check_output(f"tar -C / -cpf {KEPT} {' '.join(before)}")
    options = {
        "firewall_enabled": True,
        "firewall_tcp_ports": [22, 80, 443],
        "firewall_trusted_interfaces": ["tun0", "lxc*"],
        "firewall_limited_tcp_ports": [80, 443],
        "firewall_limit_rate": 1,
        "firewall_limit_burst": 10,
    }
    assert not run_role("firewall", options).failed
    yield published
    host.run("systemctl disable --now goabonga-vps-firewall.service; nft delete table inet goabonga_vps")
    host.check_output(f"rm -f {' '.join(FIREWALL)}")
    if before:
        host.check_output(f"tar -C / -xpf {KEPT} && rm {KEPT} && systemctl daemon-reload")
        host.check_output("systemctl enable --now goabonga-vps-firewall.service")


def test_the_gateway_adds_the_address_of_the_caller(published):
    """What the caller wrote stays before it: a service must only believe the last address."""
    written = "-H 'X-Forwarded-For: 203.0.113.9'"
    assert published.from_outside("/header?key=X-Forwarded-For").split(",")[-1].strip() == CALLER
    found = published.from_outside("/header?key=X-Forwarded-For", options=written).split(",")
    assert [address.strip() for address in found] == ["203.0.113.9", CALLER]


def test_a_request_without_progress_ends(gateway):
    """The operator of Cilium read the setting, which its chart does not know."""
    config = gateway.cluster.kubectl("-n gateway get ciliumenvoyconfig cilium-gateway-public -o json")
    assert set(re.findall(r'"streamIdleTimeout": "(\w+)"', config)) == {"60s"}


def test_the_firewall_limits_the_callers_of_the_gateway(limited):
    """Cilium takes the connections of the gateway out of the tracking of the kernel."""
    answers = [limited.from_outside("/hostname", options="--connect-timeout 0.5") for _ in range(20)]
    assert answers[:10] == ["web"] * 10
    # Each refused one waits for half a second, and one more is let in every second.
    assert 1 <= answers.count("") <= 10
    assert limited.from_outside("/hostname", source=OTHER) == "web"
    # The cluster still reaches itself, and its own gateway.
    limited.cluster.kubectl("get --raw /readyz")
    limited.cluster.kubectl("-n webtest exec web -- wget -q -T 5 -O - http://web:8080/hostname")
