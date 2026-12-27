# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the names that the cluster gives to its pages, from the route to the device.

The device is connected to the VPN of the openvpn role, and asks the DNS of the dns role. What
the webhook refuses, and who may call it, is tested in tests/dns, without a cluster.
"""

import json

import pytest
import vpn as shared
from served import eventually
from storage import only_on_a_runner
from vpn import Vpn

IMAGE = (
    "registry.k8s.io/e2e-test-images/agnhost:2.53"
    "@sha256:99c6b4bb4a1e1df3f0b3752168c89358794d02258ebebc26bf21c29399011a85"
)
KUBECTL = "/usr/local/bin/k3s kubectl"
DOMAIN = "dev.goabonga.com"
DEVICES = f"vpn.{DOMAIN}"
FIRST = f"first.{DOMAIN}"
ADDRESS = "10.8.0.254"
SERVICE, WEBHOOK = "goabonga-vps-dns.service", "goabonga-vps-dns-webhook.service"
TIMER = "goabonga-vps-dns-certificate.timer"
NAMESPACES = """
apiVersion: v1
kind: Namespace
metadata: {name: inside, labels: {vpn-gateway: allowed}}
---
apiVersion: v1
kind: Namespace
metadata: {name: published, labels: {public-gateway: allowed}}
---
apiVersion: v1
kind: Pod
metadata: {name: caller, namespace: inside}
spec: {containers: [{name: caller, image: "%s", args: [pause]}]}
"""


class Names:
    def __init__(self, cluster, vpn):
        self.cluster = cluster
        self.host = cluster.host
        self.vpn = vpn

    def apply(self, objects):
        return self.host.check_output(f"{KUBECTL} apply -f - <<'YAML'\n{objects}\nYAML")

    def route(self, name, *hosts, gateway="vpn", namespace="inside"):
        """A route that answers by itself: it needs no service."""
        to = {"path": {"type": "ReplaceFullPath", "replaceFullPath": "/found"}, "statusCode": 302}
        spec = {
            "parentRefs": [{"name": gateway, "namespace": "gateway"}],
            "hostnames": hosts,
            "rules": [{"filters": [{"type": "RequestRedirect", "requestRedirect": to}]}],
        }
        metadata = {"name": name, "namespace": namespace}
        kind = {"apiVersion": "gateway.networking.k8s.io/v1", "kind": "HTTPRoute"}
        self.apply(json.dumps({**kind, "metadata": metadata, "spec": spec}))

    def ask(self, name, **options):
        return shared.ask(self.host, name, **options)

    def leads(self, name, seconds=90):
        """Whether the name leads to the gateway of the VPN, now or soon."""
        return eventually(lambda: self.ask(name) == ("NOERROR", [ADDRESS]), seconds)

    def published(self):
        lines = self.host.file("/var/lib/goabonga-vps-dns/names/published").content_string.splitlines()
        return dict(reversed(line.split()) for line in lines)

    def pod(self):
        (pod,) = self.cluster.get("-n external-dns pods")
        return pod

    def said(self):
        log = self.host.run(f"{KUBECTL} -n external-dns logs deployment/external-dns --all-containers --tail=60")
        webhook = self.host.run(f"journalctl -u {WEBHOOK} -u goabonga-vps-dns-certificate.service -o cat -n 60")
        return log.stdout + log.stderr + webhook.stdout


@pytest.fixture(scope="module")
def names(target, cluster, run_role, run_components):
    only_on_a_runner(target)
    host = cluster.host
    with shared.machine(host):
        # In the order of a deployment: the server first, then the cluster.
        variables = {
            "dns_interface": "tun0",
            "dns_local_domains": [DEVICES],
            "dns_hosts_directories": [f"{shared.DIRECTORY}/names"],
            "dns_published_domain": DOMAIN,
            "dns_published_address": ADDRESS,
            "dns_webhook_address": shared.VPN,
        }
        assert not run_role("dns", variables).failed
        options = {**shared.options(host), "openvpn_domain": DEVICES, "openvpn_dns_domain": DOMAIN}
        assert not run_role("openvpn", options).failed
        vpn = Vpn(host)
        vpn.do("add phone")
        assert vpn.connect(vpn.profile("phone"))
        settings = {
            "cilium": {"cilium_devices": json.dumps([cluster.main, "tun0"])},
            "step-ca": {"step_ca_pages": f'"{FIRST}"'},
            "step-issuer": {"step_issuer_pages": json.dumps([FIRST])},
            "gateway-vpn": {"vpn_gateway_names": json.dumps([FIRST])},
        }
        with run_components("cilium", settings=settings):
            # Cilium only reads its interfaces when it starts.
            cluster.kubectl("-n kube-system rollout restart daemonset/cilium")
            cluster.kubectl("-n kube-system rollout status daemonset/cilium --timeout=180s")
        names = Names(cluster, vpn)
        try:
            with run_components("external-dns", settings=settings, seconds=900):
                names.apply(NAMESPACES % IMAGE)
                cluster.kubectl("-n inside wait --for=condition=Ready pod/caller --timeout=120s")
                names.route("first", FIRST)
                assert names.leads(FIRST, 120)
                yield names
        finally:
            # Shown by pytest when a test fails.
            print(names.said())


def test_a_device_opens_a_page_by_its_name(names):
    status, (address,) = names.ask(FIRST)
    page = f"curl -sk --max-time 5 --resolve {FIRST}:443:{address} -o /dev/null -w '%{{http_code}} %{{redirect_url}}'"

    def found():
        return names.host.run(f"ip netns exec {shared.DEVICE} {page} https://{FIRST}/").stdout

    assert status == "NOERROR"
    assert eventually(lambda: found() == f"302 https://{FIRST}:443/found", 60), found()


def test_a_new_page_needs_no_change_of_the_dns(names):
    """Its name comes with its route, and goes away with it."""
    page = f"auth.admin.{DOMAIN}"
    assert names.ask(page)[1] == []
    process = names.host.check_output(f"systemctl show -P MainPID {SERVICE}")
    names.route("new", page)
    assert names.leads(page)
    assert names.ask(page, kind="AAAA") == ("NOERROR", [])
    names.cluster.kubectl("-n inside delete httproute new")
    assert eventually(lambda: page not in names.published(), 90)
    assert eventually(lambda: names.ask(page)[1] == [], 10)
    assert names.ask(FIRST) == ("NOERROR", [ADDRESS])
    assert names.host.check_output(f"systemctl show -P MainPID {SERVICE}") == process


def test_only_the_routes_of_the_vpn_have_a_name(names):
    """The others are left out, and do not stop the ones that follow."""
    before = names.pod()["status"]["containerStatuses"]
    names.route("public", f"public.{DOMAIN}", gateway="public", namespace="published")
    # The gateway of the VPN refuses this namespace.
    names.route("refused", f"refused.{DOMAIN}", namespace="published")
    names.route("elsewhere", "www.example.org")
    names.route("device", f"phone.{DEVICES}", f"nas.{DEVICES}")
    names.route("last", f"last.{DOMAIN}")
    assert names.leads(f"last.{DOMAIN}")
    assert names.published() == {FIRST: ADDRESS, f"last.{DOMAIN}": ADDRESS}
    phone = names.vpn.state("phone").split()[1]
    assert names.ask(f"phone.{DEVICES}") == ("NOERROR", [phone])
    assert names.ask(f"nas.{DEVICES}") == ("NXDOMAIN", [])
    after = names.pod()["status"]["containerStatuses"]
    assert [item["restartCount"] for item in after] == [item["restartCount"] for item in before]


def test_the_names_do_not_need_the_cluster(names):
    """The DNS keeps them without its webhook, also when it starts again."""
    names.host.check_output(f"systemctl stop {TIMER} {WEBHOOK}")
    try:
        assert names.leads(FIRST, 5)
        names.host.check_output(f"systemctl restart {SERVICE}")
        assert names.leads(FIRST, 15)
        names.route("later", f"later.{DOMAIN}")
        assert not names.leads(f"later.{DOMAIN}", 20)
    finally:
        names.host.check_output(f"systemctl start {TIMER}")
    # external-dns waits longer and longer before it tries again.
    assert names.leads(f"later.{DOMAIN}", 400), names.said()


def test_a_pod_gets_nothing_from_the_server(names):
    """Neither an answer of the DNS, nor a word of the webhook without a certificate."""
    inside = f"{KUBECTL} -n inside exec caller --"
    asked = names.host.run(f"{inside} dig @{shared.VPN} {FIRST} +time=2 +tries=1 +short")
    assert ADDRESS not in asked.stdout
    called = names.host.run(f"{inside} curl -sk --max-time 5 https://{shared.VPN}:9853/records")
    assert called.rc != 0 and called.stdout == ""


def test_it_reads_the_routes_and_nothing_else(names):
    def may(verb, what, namespace="inside"):
        account = "system:serviceaccount:external-dns:external-dns"
        return names.host.run(f"{KUBECTL} auth can-i {verb} {what} -n {namespace} --as={account}").stdout.strip()

    assert may("list", "httproutes.gateway.networking.k8s.io") == "yes"
    assert may("get", "gateways.gateway.networking.k8s.io", "gateway") == "yes"
    for verb, what in (("get", "secrets"), ("list", "pods"), ("list", "services"), ("list", "gateways"), ("update", "httproutes")):
        assert may(verb, what) == "no", (verb, what)
    assert may("get", "secrets", "external-dns") == "no"


def test_it_is_small(names, capsys):
    """The figures are always shown: they say what the server gives for these names."""
    assert eventually(lambda: names.host.run(f"systemctl is-active {WEBHOOK}").rc == 0, 90)
    used = {}

    def measured():
        """A container that just started has no figure yet, and one that stopped has none anymore."""
        label = "--label io.kubernetes.pod.namespace=external-dns"
        stats = json.loads(names.host.check_output(f"/usr/local/bin/k3s crictl stats -o json {label}"))["stats"]
        for item in stats:
            if size := item.get("memory", {}).get("workingSetBytes"):
                used[item["attributes"]["metadata"]["name"]] = int(size["value"])
        return used.keys() == {"external-dns", "mtls"}

    assert eventually(measured, 60), used
    for unit in (SERVICE, WEBHOOK):
        used[unit] = int(names.host.check_output(f"systemctl show -P MemoryCurrent {unit}"))
    with capsys.disabled():
        print("\nmemory:", {name: f"{size / 1024 / 1024:.1f} MiB" for name, size in used.items()})
    assert sum(used.values()) < 160 * 1024 * 1024
