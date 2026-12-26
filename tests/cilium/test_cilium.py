# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the cilium role, in a real cluster that the k3s role runs.

The outside is a network namespace, linked to the host by a veth pair.
"""

import json
import time

import pytest

OUTSIDE = "ciltest"
LINK = "veth-ciltest"
GATEWAY, PEER = "10.201.252.1", "10.201.252.2"
FIREWALL = ["/etc/goabonga-vps-firewall.nft", "/etc/systemd/system/goabonga-vps-firewall.service"]
IMAGE = "registry.k8s.io/e2e-test-images/agnhost:2.53"

# An application behind a gateway and behind a port of the node, and another one that
# calls it.
MANIFEST = f"""
apiVersion: v1
kind: Pod
metadata: {{name: web, labels: {{app: web}}}}
spec:
  containers: [{{name: web, image: "{IMAGE}", args: [netexec, --http-port=8080]}}]
---
apiVersion: v1
kind: Pod
metadata: {{name: client, labels: {{app: client}}}}
spec:
  containers: [{{name: client, image: "{IMAGE}", args: [pause]}}]
---
apiVersion: v1
kind: Service
metadata: {{name: web}}
spec: {{type: NodePort, selector: {{app: web}}, ports: [{{port: 80, targetPort: 8080}}]}}
---
apiVersion: cilium.io/v2alpha1
kind: CiliumGatewayClassConfig
metadata: {{name: node}}
spec: {{service: {{type: LoadBalancer, loadBalancerClass: io.cilium/node}}}}
---
apiVersion: gateway.networking.k8s.io/v1
kind: GatewayClass
metadata: {{name: ciltest-node}}
spec:
  controllerName: io.cilium/gateway-controller
  parametersRef: {{group: cilium.io, kind: CiliumGatewayClassConfig, name: node, namespace: default}}
---
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata: {{name: web}}
spec:
  gatewayClassName: ciltest-node
  listeners: [{{name: http, port: 80, protocol: HTTP}}]
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata: {{name: web}}
spec:
  parentRefs: [{{name: web}}]
  rules: [{{backendRefs: [{{name: web, port: 80}}]}}]
"""
DENY = """
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: {name: deny}
spec: {podSelector: {matchLabels: {app: web}}, policyTypes: [Ingress]}
"""


class Cluster:
    def __init__(self, host):
        self.host = host
        # The address that the node has for the cluster.
        jsonpath = "jsonpath='{.items[0].status.addresses[?(@.type==\"InternalIP\")].address}'"
        self.address = self.kubectl(f"get nodes -o {jsonpath}")

    def kubectl(self, command, stdin=""):
        given = f"<<'MANIFEST'\n{stdin}\nMANIFEST" if stdin else ""
        return self.host.check_output(f"/usr/local/bin/k3s kubectl {command} {given}")

    def get(self, what):
        return json.loads(self.kubectl(f"get {what} -o json"))

    def node_port(self, service):
        return self.get(f"service {service}")["spec"]["ports"][0]["nodePort"]

    def answers(self, port):
        """Whether the node answers to the outside on this port."""
        url = f"http://{self.address}:{port}/hostname"
        return self.host.run(f"ip netns exec {OUTSIDE} curl -sf -m 3 {url}").stdout.strip() == "web"

    def client_reaches_web(self):
        call = "exec client -- /agnhost connect web:80 --timeout=3s"
        return self.host.run(f"/usr/local/bin/k3s kubectl {call}").rc == 0


def eventually(check, timeout=60):
    deadline = time.monotonic() + timeout
    while not check() and time.monotonic() < deadline:
        time.sleep(1)
    return check()


@pytest.fixture(scope="module")
def machine(without_cluster):
    host = without_cluster
    host.check_output(
        f"ip netns add {OUTSIDE} && ip link add {LINK} type veth peer name eth0 netns {OUTSIDE}"
        f" && ip addr add {GATEWAY}/30 dev {LINK} && ip link set {LINK} up"
        f" && ip -n {OUTSIDE} addr add {PEER}/30 dev eth0 && ip -n {OUTSIDE} link set eth0 up"
        f" && ip -n {OUTSIDE} route add default via {GATEWAY}"
    )
    yield host
    host.run(f"ip netns del {OUTSIDE}; ip link del {LINK}")


@pytest.fixture(scope="module")
def cilium(run_role, machine, cilium_files):
    main = machine.check_output("ip -4 route show default | awk '{print $5; exit}'")

    def run(check=False, **options):
        values = {**cilium_files["cilium_values"], "devices": [main, "veth-cil+", "not-there-yet"]}
        variables = {"cilium_enabled": True, **cilium_files, "cilium_values": values, **options}
        return run_role("cilium", variables, check=check)

    return run


@pytest.fixture(scope="module")
def cluster(run_role, machine, cilium):
    assert not run_role("k3s", {"k3s_enabled": True}).failed
    run = cilium()
    assert not run.failed
    assert run.changed == 1
    return Cluster(machine)


@pytest.fixture(scope="module")
def application(cluster):
    cluster.kubectl("apply -f -", MANIFEST)
    cluster.kubectl("wait pod/web pod/client --for=condition=Ready --timeout=120s")
    cluster.kubectl("wait gateway/web --for=condition=Programmed --timeout=60s")
    return cluster


@pytest.fixture
def firewall(machine, run_role):
    """The host without a firewall, then the rules of the role. It gets its own back."""
    table = "inet goabonga_vps"
    before = [path for path in FIREWALL if machine.file(path).exists]
    aside = "/root/goabonga-vps-cilium-test.tar"
    if before:
        machine.check_output(f"tar -C / -cpf {aside} {' '.join(before)}")
    machine.run(f"nft delete table {table}")

    def run(**options):
        variables = {
            "firewall_enabled": True,
            "firewall_tcp_ports": [22, 80],
            "firewall_trusted_interfaces": ["lxc*"],
            **options,
        }
        return run_role("firewall", variables)

    yield run
    machine.run(f"systemctl disable --now goabonga-vps-firewall; nft delete table {table}; rm -f {' '.join(FIREWALL)}")
    machine.check_output("systemctl daemon-reload")
    if before:
        machine.check_output(f"tar -C / -xpf {aside} && rm {aside} && systemctl daemon-reload")
        machine.check_output("systemctl enable --now goabonga-vps-firewall")


# The tests that need a host without a cluster come first.


def test_does_nothing_unless_enabled(cilium):
    run = cilium(cilium_enabled=False)
    assert not run.failed
    assert run.changed == 0


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"cilium_url": "https://quay.io/cilium"}, "cilium_url must be the address"),
        ({"cilium_gateway_api_url": "gateway-api"}, "the HTTPS address of a repository"),
        ({"cilium_digest": "latest"}, "cilium_digest must be the digest"),
        ({"cilium_gateway_api_commit": "main"}, "the 40 characters of a commit"),
    ],
    ids=["chart address", "repository address", "digest", "commit"],
)
def test_refuses_an_invalid_variable(cilium, options, message):
    run = cilium(**options)
    assert run.failed
    assert run.changed == 0
    assert run.says(message)


def test_check_mode_works_before_the_cluster_exists(cilium):
    run = cilium(check=True)
    assert not run.failed
    assert run.changed == 1


def test_the_cluster_works(cluster):
    cluster.kubectl("-n kube-system rollout status deployment/coredns --timeout=120s")
    cluster.kubectl("-n kube-system rollout status deployment/metrics-server --timeout=120s")
    cluster.kubectl("wait gatewayclass/cilium --for=condition=Accepted --timeout=60s")


def test_never_changes_an_installed_cilium(cluster, cilium):
    """Another program may have taken it over, at another release."""
    before = cluster.get("-n kube-system daemonset cilium")["metadata"]["generation"]
    run = cilium(cilium_digest="sha256:" + "0" * 64, cilium_values={})
    assert not run.failed
    assert run.changed == 0
    assert cluster.get("-n kube-system daemonset cilium")["metadata"]["generation"] == before


def test_leaves_no_temporary_file(cluster):
    assert cluster.host.run("ls -d /tmp/*.cilium /root/.ansible/tmp/*.cilium").stdout == ""


def test_a_network_policy_is_enforced(application):
    assert eventually(application.client_reaches_web)
    application.kubectl("apply -f -", DENY)
    assert eventually(lambda: not application.client_reaches_web())
    application.kubectl("delete networkpolicy deny")
    assert eventually(application.client_reaches_web)


def test_the_firewall_closes_the_ports_that_kubernetes_opens(application, firewall):
    """Each load balancer and each NodePort service opens a port from 30000 to 32767."""
    ports = [application.node_port("web"), application.node_port("cilium-gateway-web")]
    for port in [80, *ports]:
        assert eventually(lambda port=port: application.answers(port), 30), f"{port}: the test itself does not work"
    assert not firewall().failed
    assert application.answers(80), "the gateway is closed"
    for port in ports:
        assert not application.answers(port), port
    # The containers still reach the API and each other.
    assert application.client_reaches_web()
    application.kubectl("-n kube-system rollout restart deployment/coredns")
    application.kubectl("-n kube-system rollout status deployment/coredns --timeout=120s")
