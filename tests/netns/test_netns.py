# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the netns role on a real host, which gets back what it had at the end.

The program that the role installs has its own tests in test_goabonga_netns.py.
"""

import json
from pathlib import Path

import pytest
import yaml

NAME = "vpstest"
UNIT = f"goabonga-netns@{NAME}.service"
DESCRIPTION = f"/etc/goabonga-netns/{NAME}.json"
RESOLV_CONF = f"/etc/netns/{NAME}/resolv.conf"
# A service of the tests, running in the namespace.
USER = "vpstest-user.service"

NAMESPACE = {
    "name": NAME,
    "interfaces": [
        {
            "name": "eth0",
            "host_name": "veth-vpstest",
            "ipv4": {"address": "10.200.250.2/30", "gateway": "10.200.250.1"},
            "host_ipv4": {"address": "10.200.250.1/30"},
        }
    ],
    "dns": {"nameservers": ["10.200.250.1"]},
}

ROLE = Path(__file__).resolve().parents[2] / "roles" / "netns"
# An inventory may set some variables: every test starts from the defaults.
DEFAULTS = yaml.safe_load((ROLE / "defaults" / "main.yml").read_text())
# What the role installs with the first namespace.
INSTALLED = [
    "/usr/local/sbin/goabonga-netns",
    "/etc/goabonga-netns",
    "/etc/systemd/system/goabonga-netns@.service",
]


class Network:
    """The network namespaces of the host."""

    def __init__(self, host):
        self.host = host

    @property
    def names(self):
        return {entry["name"] for entry in json.loads(self.host.check_output("ip -j netns list") or "[]")}

    def addresses(self, interface, namespace=None):
        where = f"-n {namespace} " if namespace else ""
        links = json.loads(self.host.check_output(f"ip {where}-j -4 addr show dev {interface}"))
        return {f"{entry['local']}/{entry['prefixlen']}" for link in links for entry in link.get("addr_info", [])}

    def reaches(self, address, namespace=None):
        where = f"ip netns exec {namespace} " if namespace else ""
        return self.host.run(f"{where}ping -c 1 -W 2 {address}").rc == 0

    def clean(self):
        """Removes what a test left, whatever its state and without the role."""
        self.host.run(f"systemctl stop {USER}")
        self.host.run(f"systemctl disable --now {UNIT}")
        self.host.run("ip link del veth-vpstest")
        self.host.run(f"ip netns del {NAME}")
        self.host.check_output(f"rm -rf {DESCRIPTION} /etc/netns/{NAME} /run/goabonga-netns/{NAME}")
        assert NAME not in self.names


@pytest.fixture(scope="module")
def network(host):
    network = Network(host)
    absent = [path for path in [*INSTALLED, "/etc/netns"] if not host.file(path).exists]
    network.clean()
    yield network
    network.clean()
    if absent:
        host.check_output("rm -rf " + " ".join(absent))
        host.check_output("systemctl daemon-reload")


@pytest.fixture(scope="module")
def netns(run_role):
    """Runs the role: netns([NAMESPACE], enabled=False)."""

    def run(namespaces=None, check=False, **options):
        variables = {f"netns_{name}": value for name, value in options.items()}
        return run_role("netns", {**DEFAULTS, "netns_namespaces": namespaces or [], **variables}, check=check)

    return run


@pytest.fixture
def start(network):
    network.clean()


@pytest.fixture
def created(network, start, netns):
    """A host with the namespace."""
    run = netns([NAMESPACE])
    assert not run.failed
    return run


def assert_no_namespace(network):
    assert NAME not in network.names
    assert not network.host.interface("veth-vpstest").exists
    assert not network.host.file(DESCRIPTION).exists


def assert_works(network):
    assert network.addresses("eth0", NAME) == {"10.200.250.2/30"}
    assert network.addresses("veth-vpstest") == {"10.200.250.1/30"}
    assert network.reaches("10.200.250.2")
    assert network.reaches("10.200.250.1", NAME)


def test_does_nothing_when_disabled(network, netns):
    run = netns([NAMESPACE], enabled=False)
    assert not run.failed
    assert run.changed == 0
    assert_no_namespace(network)


def test_check_mode_works_before_the_first_run(network, netns):
    """The plan of a new environment that declares a namespace from the start."""
    if network.host.file(INSTALLED[0]).exists:
        pytest.skip("the role already ran on this host")
    run = netns([NAMESPACE], check=True)
    assert not run.failed
    assert run.changed > 0
    assert_no_namespace(network)
    assert not network.host.file(INSTALLED[0]).exists


def test_installs_nothing_without_a_namespace(network, start, netns):
    before = [path for path in INSTALLED if network.host.file(path).exists]
    run = netns()
    assert not run.failed
    assert run.changed == 0
    assert [path for path in INSTALLED if network.host.file(path).exists] == before
    assert_no_namespace(network)


def test_check_mode_announces_the_namespace_and_does_not_create_it(network, created, netns):
    """The plan of a host that has the program already."""
    network.clean()
    run = netns([NAMESPACE], check=True)
    assert not run.failed
    assert run.changed > 0
    assert_no_namespace(network)


def test_creates_a_namespace_that_works(network, created):
    assert created.changed > 0
    for path in INSTALLED:
        assert network.host.file(path).exists
    assert_works(network)
    assert "default via 10.200.250.1 dev eth0" in network.host.check_output(f"ip -n {NAME} route")
    assert "nameserver 10.200.250.1" in network.host.file(RESOLV_CONF).content_string
    unit = network.host.service(UNIT)
    assert unit.is_running
    assert unit.is_enabled


def test_changes_nothing_the_second_time(network, created, netns):
    run = netns([NAMESPACE])
    assert not run.failed
    assert run.changed == 0


def test_the_unit_builds_the_namespace_again(network, created):
    """What happens at boot, where nothing is left of the namespace."""
    network.host.check_output(f"systemctl stop {UNIT}")
    assert NAME not in network.names
    network.host.check_output(f"systemctl start {UNIT}")
    assert_works(network)


def test_repairs_an_address_removed_by_hand(network, created, netns):
    network.host.check_output("ip addr del 10.200.250.1/30 dev veth-vpstest")
    run = netns([NAMESPACE], check=True)
    assert not run.failed
    assert run.changed == 1
    assert network.addresses("veth-vpstest") == set()
    run = netns([NAMESPACE])
    assert not run.failed
    assert run.changed == 1
    assert_works(network)


def test_removes_a_namespace(network, created, netns):
    run = netns([{"name": NAME, "state": "absent"}])
    assert not run.failed
    assert_no_namespace(network)
    assert not network.host.file(f"/etc/netns/{NAME}").exists
    assert not network.host.service(UNIT).is_enabled


def test_refuses_to_remove_a_namespace_that_a_process_uses(network, created, netns):
    network.host.check_output(f"systemd-run --unit={USER} --property=NetworkNamespacePath=/run/netns/{NAME} sleep 300")
    run = netns([{"name": NAME, "state": "absent"}])
    assert run.failed
    assert run.says(f"the namespace {NAME} is used by the processes")
    assert_works(network)
    assert network.host.service(USER).is_running


def test_leaves_a_namespace_of_someone_else_alone(network, start, netns):
    network.host.check_output(f"ip netns add {NAME}")
    run = netns([{"name": NAME, "state": "absent"}])
    assert run.failed
    assert run.says("was not created by this program")
    assert NAME in network.names


def test_refuses_an_invalid_description_before_any_change(network, start, netns):
    interface = {**NAMESPACE["interfaces"][0], "ipv4": {"address": "10.200.250.2/30", "gateway": "10.99.0.1"}}
    run = netns([{**NAMESPACE, "interfaces": [interface]}])
    assert run.failed
    assert run.changed == 0
    assert run.says("the gateway 10.99.0.1 is on none of the networks of the interface")
    assert_no_namespace(network)
