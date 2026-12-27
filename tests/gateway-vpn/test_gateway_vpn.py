# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of the gateway of the VPN, called by a real device, and by who must not reach it.

The device and the stranger are network namespaces of the host, each linked to it by a veth pair.
Cilium serves both interfaces, as it does the one of the Internet. The device then connects to the
OpenVPN of the role.
"""

import json

import pytest
from served import eventually

IMAGE = (
    "registry.k8s.io/e2e-test-images/agnhost:2.53"
    "@sha256:99c6b4bb4a1e1df3f0b3752168c89358794d02258ebebc26bf21c29399011a85"
)
KUBECTL = "/usr/local/bin/k3s kubectl"
VPN, ADDRESS = "10.8.0.0/24", "10.8.0.254"
DOMAIN = "dev.goabonga.com"
INSIDE, HIDDEN, PUBLIC = f"inside.{DOMAIN}", f"hidden.{DOMAIN}", "public.test"
WAITING = "waiting.test"
SETTINGS = {
    "gateway": {"gateway_names": json.dumps([PUBLIC]), "auth_name": WAITING},
    "step-ca": {"step_ca_pages": f'"{INSIDE}", "{HIDDEN}"'},
    "step-issuer": {"step_issuer_pages": json.dumps([INSIDE, HIDDEN])},
    "gateway-vpn": {
        "vpn_network": VPN,
        "vpn_gateway_address": ADDRESS,
        "vpn_gateway_names": json.dumps([INSIDE, HIDDEN]),
        # Nobody signs it: as a public name whose record is not there yet.
        "vpn_public_name": WAITING,
        "vpn_public_issuer": json.dumps({"group": "cert-manager.io", "kind": "Issuer", "name": "absent"}),
    },
}
WORK = "/root/goabonga-vps-gateway-vpn-test"
DEVICE, STRANGER = "gwvpndevice", "gwvpnother"
# The name of the namespace, the interface of the host, its address and the one of the caller.
LINKS = {
    DEVICE: ("veth-gwvpn1", "10.201.251.1", "10.201.251.2"),
    STRANGER: ("veth-gwvpn2", "10.201.252.1", "10.201.252.2"),
}
INSTALLED = [
    "/etc/openvpn/goabonga-vps",
    "/etc/openvpn/server/goabonga-vps.conf",
    "/etc/sudoers.d/goabonga-vps-openvpn",
    "/usr/local/bin/openvpn-shell",
    "/usr/local/sbin/openvpn-admin",
    "/var/lib/goabonga-vps-openvpn",
]
SERVICE = """
apiVersion: v1
kind: Namespace
metadata: {{name: {name}, labels: {{{label}}}}}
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
"""
# Each namespace is offered to one gateway, and has a route for both.
ROUTE = """
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata: {{name: to-{gateway}, namespace: {name}}}
spec:
  parentRefs: [{{name: {gateway}, namespace: gateway}}]
  hostnames: [{hosts}]
  rules: [{{backendRefs: [{{name: web, port: 8080}}]}}]
"""

# The accounts, which both gateways offer under one name, and what somebody could write by mistake.
SHARED = """
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata: {{name: {route}, namespace: accounts}}
spec:
  parentRefs: {parents}
  hostnames: [{host}]
  rules: [{{backendRefs: [{{name: web, port: 8080}}]}}]
"""


class Gateway:
    def __init__(self, cluster):
        self.cluster = cluster
        self.host = cluster.host
        jsonpath = "jsonpath='{.items[0].status.addresses[?(@.type==\"InternalIP\")].address}'"
        self.public = cluster.kubectl(f"get nodes -o {jsonpath}").strip("'")
        self.device = self.host.check_output(
            f"ip -n {DEVICE} -4 -o addr show dev tun0 | awk '{{print $4}}' | cut -d/ -f1"
        )

    def apply(self, objects):
        return self.host.check_output(f"{KUBECTL} apply -f - <<'YAML'\n{objects}\nYAML")

    def call(self, caller, name, address, path="/hostname", port=443, options=""):
        """The page and the status that a caller gets for a name, which it sends to an address.

        The name is in the TLS and in the request. The status is 000 without an answer.
        """
        scheme = "https" if port == 443 else "http"
        command = (
            f"ip netns exec {caller} curl -sk --max-time 5 --resolve {name}:{port}:{address} {options}"
            f" -w '\\n%{{http_code}}' '{scheme}://{name}:{port}{path}'"
        )
        page, _, status = self.host.run(command).stdout.strip().rpartition("\n")
        return page, status

    def service(self):
        """The load balancer that Cilium makes for the gateway."""
        return json.loads(self.cluster.kubectl("-n gateway get service cilium-gateway-vpn -o json"))["spec"]


def link(host, namespace):
    interface, address, caller = LINKS[namespace]
    host.check_output(
        f"ip netns add {namespace} && ip link add {interface} type veth peer name eth0 netns {namespace}"
        f" && ip addr add {address}/24 dev {interface} && ip link set {interface} up"
        f" && ip -n {namespace} addr add {caller}/24 dev eth0 && ip -n {namespace} link set lo up"
        f" && ip -n {namespace} link set eth0 up && ip -n {namespace} route add default via {address}"
    )


@pytest.fixture(scope="module")
def device(cluster, run_role):
    """A device that is connected to the VPN of the role, and somebody who is not."""
    host = cluster.host
    if any(host.file(path).exists for path in INSTALLED):
        pytest.skip("this host has a VPN already")
    host.check_output(f"mkdir -m 700 {WORK} && ssh-keygen -q -t ed25519 -N '' -f {WORK}/key")
    try:
        for namespace in LINKS:
            link(host, namespace)
        key = host.file(f"{WORK}/key.pub").content_string.strip()
        options = {"openvpn_host": LINKS[DEVICE][1], "openvpn_network": VPN, "openvpn_admin_keys": [key]}
        assert not run_role("openvpn", options).failed
        host.check_output(f"openvpn-admin add phone && openvpn-admin show phone > {WORK}/phone.ovpn")
        host.check_output(
            f"systemd-run --quiet --collect --unit=gwvpntest --property=NetworkNamespacePath=/run/netns/{DEVICE}"
            f" openvpn --config {WORK}/phone.ovpn --connect-retry 1 1"
        )
        ping = f"ip netns exec {DEVICE} ping -c 1 -W 1 10.8.0.1"
        assert eventually(lambda: host.run(ping).rc == 0, 30), host.run("journalctl -u gwvpntest -o cat").stdout
        yield
    finally:
        host.run("systemctl stop gwvpntest; systemctl disable --now openvpn-server@goabonga-vps.service")
        for namespace, (interface, *_) in LINKS.items():
            host.run(f"ip netns del {namespace}; ip link del {interface}")
        host.run(f"rm -rf {WORK} {' '.join(INSTALLED)}")


@pytest.fixture(scope="module")
def gateway(cluster, device, run_components, internal_authority):
    """The gateway, with a page for the VPN, and one for the Internet."""
    devices = json.dumps([cluster.main, *(interface for interface, *_ in LINKS.values()), "tun0"])
    with run_components("gateway-vpn", settings={**SETTINGS, "cilium": {"cilium_devices": devices}}):
        # Cilium only reads its interfaces when it starts.
        cluster.kubectl("-n kube-system rollout restart daemonset/cilium")
        cluster.kubectl("-n kube-system rollout status daemonset/cilium --timeout=180s")
        gateway = Gateway(cluster)
        root = (internal_authority.directory / "root" / "root.crt").read_text()
        cluster.host.check_output(f"cat > {WORK}/root.crt <<'PEM'\n{root}\nPEM")
        for name, label in (("inside", "vpn-gateway: allowed"), ("published", "public-gateway: allowed")):
            gateway.apply(SERVICE.format(name=name, label=label, image=IMAGE))
            cluster.kubectl(f"-n {name} wait --for=condition=Ready pod/web --timeout=120s")
        gateway.apply(ROUTE.format(name="inside", gateway="vpn", hosts=INSIDE))
        gateway.apply(ROUTE.format(name="inside", gateway="public", hosts=INSIDE))
        gateway.apply(ROUTE.format(name="published", gateway="public", hosts=PUBLIC))
        gateway.apply(ROUTE.format(name="published", gateway="vpn", hosts=HIDDEN))
        answers = [(DEVICE, INSIDE, ADDRESS), (STRANGER, PUBLIC, gateway.public)]
        for answer in answers:
            ready = eventually(lambda asked=answer: gateway.call(*asked) == ("web", "200"), 120)
            print(cluster.host.run(f"{KUBECTL} -n gateway get gateways,services,certificates -o wide").stdout)
            assert ready, gateway.call(*answer, options="-v")
        yield gateway


def test_a_device_reaches_what_is_offered_to_the_vpn(gateway):
    assert gateway.call(DEVICE, INSIDE, ADDRESS) == ("web", "200")


def test_a_device_that_trusts_the_root_accepts_the_certificate(gateway):
    """The root is all that the owner installs: the gateway sends the rest."""
    def verify(name):
        shown = f"openssl s_client -connect {ADDRESS}:443 -servername {name} -verify_hostname {name}"
        shown += f" -CAfile {WORK}/root.crt -verify_return_error < /dev/null"
        return gateway.host.run(f"ip netns exec {DEVICE} {shown}")

    found = verify(INSIDE)
    assert found.rc == 0, found.stderr
    ends = gateway.host.check_output(f"openssl x509 -noout -ext extendedKeyUsage <<'PEM'\n{found.stdout}\nPEM")
    assert "Server Authentication" in ends and "Client" not in ends
    # It has these names only.
    assert verify(PUBLIC).rc != 0


@pytest.mark.parametrize(
    ("namespace", "changes"),
    [
        ("inside", {}),
        ("gateway", {"dnsNames": [f"other.{DOMAIN}"]}),
        ("gateway", {"dnsNames": [INSIDE, "web.inside.svc"]}),
        ("gateway", {"usages": ["digital signature", "server auth", "client auth"]}),
    ],
    ids=["another namespace", "another name", "the name of a service", "to call a service"],
)
def test_nobody_else_gets_these_names(gateway, namespace, changes):
    wanted = {
        "secretName": "stolen-tls",
        "duration": "24h",
        "dnsNames": [INSIDE],
        "usages": ["digital signature", "server auth"],
        "privateKey": {"algorithm": "ECDSA", "size": 256, "rotationPolicy": "Always"},
        "issuerRef": {"group": "certmanager.step.sm", "kind": "StepClusterIssuer", "name": "internal"},
        **changes,
    }
    metadata = {"name": "stolen", "namespace": namespace}
    gateway.apply(json.dumps({"apiVersion": "cert-manager.io/v1", "kind": "Certificate", "metadata": metadata, "spec": wanted}))

    def said():
        requests = gateway.cluster.get(f"-n {namespace} certificaterequests")
        mine = [item for item in requests if item["metadata"]["name"].startswith("stolen")]
        return {c["type"]: c["status"] for item in mine for c in item.get("status", {}).get("conditions", [])}

    try:
        assert eventually(lambda: "Denied" in said(), 60), said()
        assert "Approved" not in said()
    finally:
        gateway.cluster.kubectl(f"-n {namespace} delete certificate stolen")
        assert eventually(lambda: not said(), 60)


def test_a_public_name_without_its_certificate_does_not_block_the_others(gateway):
    waiting = json.loads(gateway.cluster.kubectl("-n gateway get certificate vpn-public -o json"))
    assert {c["type"]: c["status"] for c in waiting["status"]["conditions"]}["Ready"] == "False"
    assert gateway.call(DEVICE, WAITING, ADDRESS)[1] in ("000", "404")
    assert gateway.call(DEVICE, INSIDE, ADDRESS) == ("web", "200")
    # The public gateway waits for the same one.
    assert gateway.call(STRANGER, WAITING, gateway.public)[1] in ("000", "404")
    assert gateway.call(STRANGER, PUBLIC, gateway.public) == ("web", "200")


def test_the_service_knows_which_device_calls(gateway):
    assert gateway.call(DEVICE, INSIDE, ADDRESS, "/header?key=X-Forwarded-For")[0] == gateway.device


def test_a_pod_reaches_it(gateway):
    """As a service that needs a name of the VPN does."""
    page = f"curl -sk --max-time 5 --resolve {INSIDE}:443:{ADDRESS} https://{INSIDE}/hostname"
    done = gateway.host.run(f"{KUBECTL} -n published exec web -- {page}")
    assert done.stdout.strip() == "web", done.stderr


def test_the_server_itself_reaches_it(gateway):
    """As its own programs, and as the tunnel of "scripts/dev-vm.sh pages" does from the VM."""
    done = gateway.host.run(f"curl -sk --max-time 5 --resolve {INSIDE}:443:{ADDRESS} https://{INSIDE}/hostname")
    assert done.stdout.strip() == "web", done.stderr


@pytest.mark.parametrize("caller", [DEVICE, STRANGER])
def test_the_public_address_refuses_a_name_of_the_vpn(gateway, caller):
    """Also for who knows the name, and sends it to the public address."""
    assert gateway.call(caller, INSIDE, gateway.public) == ("", "404")
    # It redirects every name, and says nothing of this one.
    page, status = gateway.call(caller, INSIDE, gateway.public, port=80)
    assert (page, status) == ("", "301")
    assert gateway.call(caller, "unknown.test", gateway.public, port=80) == (page, status)
    assert gateway.call(caller, "unknown.test", gateway.public) == ("", "404")


def test_the_public_certificate_does_not_have_the_name(gateway):
    shown = gateway.host.check_output(
        f"ip netns exec {STRANGER} openssl s_client -connect {gateway.public}:443 -servername {INSIDE}"
        " < /dev/null 2>/dev/null | openssl x509 -noout -ext subjectAltName"
    )
    assert INSIDE not in shown and f"DNS:{PUBLIC}" in shown


def test_the_address_of_the_vpn_does_not_answer_to_a_stranger(gateway):
    """The stranger sends the packets to the server, which could answer."""
    for name in (INSIDE, PUBLIC):
        assert gateway.call(STRANGER, name, ADDRESS) == ("", "000")
    # The same address answers to the device, so the gateway did not stop meanwhile.
    assert gateway.call(DEVICE, INSIDE, ADDRESS) == ("web", "200")


def test_a_stranger_with_the_address_of_a_device_gets_nothing(gateway):
    """Even if its packets pass, the answers leave by the VPN."""
    gateway.host.check_output(f"ip -n {STRANGER} addr add 10.8.0.77/32 dev lo")
    try:
        assert gateway.call(STRANGER, INSIDE, ADDRESS, options="--interface 10.8.0.77") == ("", "000")
    finally:
        gateway.host.check_output(f"ip -n {STRANGER} addr del 10.8.0.77/32 dev lo")


def test_there_is_no_other_way_to_the_gateway(gateway):
    service = gateway.service()
    assert not [port for port in service["ports"] if port.get("nodePort")]
    assert gateway.call(STRANGER, INSIDE, service["clusterIP"]) == ("", "000")


def test_a_namespace_is_only_offered_to_the_gateway_of_its_label(gateway):
    """A route that is written for the wrong gateway is refused, whoever wrote it."""
    found = {}
    for route in gateway.cluster.get("-A httproutes"):
        conditions = [c for parent in route["status"]["parents"] for c in parent["conditions"]]
        name = f"{route['metadata']['namespace']}/{route['metadata']['name']}"
        found[name] = {c["reason"] for c in conditions if c["type"] == "Accepted"}
    assert found["inside/to-vpn"] == found["published/to-public"] == {"Accepted"}
    assert found["inside/to-public"] == found["published/to-vpn"] == {"NotAllowedByListeners"}
    assert gateway.call(DEVICE, HIDDEN, ADDRESS) == ("", "404")


@pytest.fixture(scope="module")
def accounts(gateway):
    """A service that both gateways offer under one name, once the certificate of this name is there."""
    labels = "vpn-gateway: allowed, public-auth-gateway: allowed"
    gateway.apply(SERVICE.format(name="accounts", label=labels, image=IMAGE))
    gateway.cluster.kubectl("-n accounts wait --for=condition=Ready pod/web --timeout=120s")
    parents = [
        {"name": "vpn", "namespace": "gateway", "sectionName": "https-public"},
        {"name": "public", "namespace": "gateway", "sectionName": "https-auth"},
    ]
    gateway.apply(SHARED.format(route="accounts", parents=json.dumps(parents), host=WAITING))
    gateway.host.check_output(
        f"cd {WORK} && openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -noenc -days 2"
        f" -keyout shared.key -out shared.crt -subj /CN={WAITING} -addext subjectAltName=DNS:{WAITING} 2>&1"
    )
    gateway.cluster.kubectl(f"-n gateway create secret tls vpn-public-tls --cert={WORK}/shared.crt --key={WORK}/shared.key")
    return gateway


@pytest.mark.parametrize("caller", [DEVICE, STRANGER])
def test_the_accounts_answer_on_both_gateways_and_know_who_calls(accounts, caller):
    address = ADDRESS if caller == DEVICE else accounts.public
    seen = accounts.device if caller == DEVICE else LINKS[STRANGER][2]
    trusted = f"--cacert {WORK}/shared.crt --no-insecure"
    ready = eventually(lambda: accounts.call(caller, WAITING, address, options=trusted) == ("web", "200"), 120)
    assert ready, accounts.call(caller, WAITING, address, options=trusted)
    assert accounts.call(caller, WAITING, address, "/header?key=X-Forwarded-For")[0] == seen


@pytest.mark.parametrize("section", [None, "https", "https-auth"])
def test_what_is_beside_the_accounts_does_not_become_public(accounts, section):
    """Their console is in the same namespace: only the name of the accounts leaves the VPN."""
    name = f"console.{DOMAIN}"
    parent = {"name": "public", "namespace": "gateway", **({"sectionName": section} if section else {})}
    accounts.apply(SHARED.format(route="mistake", parents=json.dumps([parent]), host=name))

    def seen():
        """The gateway looked at the route."""
        return json.loads(accounts.cluster.kubectl("-n accounts get httproute mistake -o json")).get("status", {}).get("parents")

    try:
        assert eventually(seen, 60)
        assert not eventually(lambda: accounts.call(STRANGER, name, accounts.public) != ("", "404"), 10)
        # Nor with the name of the accounts in the TLS, and this one in the request.
        assert accounts.call(STRANGER, WAITING, accounts.public, options=f"-H 'Host: {name}'") == ("", "404")
        assert accounts.call(STRANGER, WAITING, accounts.public) == ("web", "200")
    finally:
        accounts.cluster.kubectl("-n accounts delete httproute mistake")
