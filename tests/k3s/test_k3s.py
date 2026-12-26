# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the k3s role: a real cluster, which has no network on purpose."""

import json
import time

import pytest

BINARY = "/usr/local/bin/k3s"
CONFIG = "/etc/rancher/k3s/config.yaml"
CREDENTIALS = "/etc/rancher/k3s/k3s.yaml"
UNIT = "/etc/systemd/system/k3s.service"
DATA = "/var/lib/rancher/k3s"
NAME = "10.8.0.1"


class Cluster:
    def __init__(self, host):
        self.host = host

    def kubectl(self, command):
        return self.host.check_output(f"{BINARY} kubectl {command}")

    def names(self, kind):
        items = json.loads(self.kubectl(f"get {kind} -A -o json"))["items"]
        return {item["metadata"]["name"] for item in items}

    def accepts(self, name):
        """Whether the certificate of the API is valid for this name."""
        kind = "ip" if name.replace(".", "").isdigit() else "hostname"
        answer = self.host.run(
            f"openssl s_client -connect 127.0.0.1:6443 -CAfile {DATA}/server/tls/server-ca.crt"
            f" -verify_{kind} {name} -verify_return_error </dev/null"
        )
        return answer.rc == 0

    def started(self):
        return self.host.check_output("systemctl show -P ActiveEnterTimestampMonotonic k3s.service")


@pytest.fixture(scope="module")
def k3s(run_role, without_cluster):
    def run(check=False, **options):
        variables = {"k3s_enabled": True, "k3s_api_names": [NAME], **options}
        return run_role("k3s", variables, check=check)

    return run


@pytest.fixture(scope="module")
def cluster(k3s, without_cluster):
    run = k3s()
    assert not run.failed
    assert run.changed > 0
    return Cluster(without_cluster)


def assert_untouched(host):
    assert [path for path in (BINARY, CONFIG, UNIT, DATA) if host.file(path).exists] == []


# The tests that need a host without a cluster come first.


def test_does_nothing_unless_enabled(without_cluster, k3s):
    run = k3s(k3s_enabled=False)
    assert not run.failed
    assert run.changed == 0
    assert_untouched(without_cluster)


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"k3s_version": "latest"}, "k3s_version must look like"),
        ({"k3s_checksum": "abc"}, "k3s_checksum be the SHA-256"),
        ({"k3s_api_names": ['a"\nkube-apiserver-arg: x']}, "Not a name or an address"),
    ],
    ids=["version", "checksum", "two lines"],
)
def test_refuses_an_invalid_variable_before_any_change(without_cluster, k3s, options, message):
    run = k3s(**options)
    assert run.failed
    assert run.changed == 0
    assert run.says(message)
    assert_untouched(without_cluster)


def test_check_mode_works_before_the_first_run(without_cluster, k3s):
    run = k3s(check=True)
    assert not run.failed
    assert run.changed > 0
    assert_untouched(without_cluster)


def test_refuses_a_file_that_is_not_the_expected_one(without_cluster, k3s):
    run = k3s(k3s_checksum="0" * 64)
    assert run.failed
    assert_untouched(without_cluster)


def test_changes_nothing_the_second_time(cluster, k3s):
    started = cluster.started()
    run = k3s()
    assert not run.failed
    assert run.changed == 0
    assert cluster.started() == started
    assert cluster.host.service("k3s.service").is_enabled


def test_runs_only_what_nothing_else_provides(cluster):
    wanted = {"coredns", "local-path-provisioner", "metrics-server"}
    deadline = time.monotonic() + 60
    while not wanted <= cluster.names("deployments") and time.monotonic() < deadline:
        time.sleep(2)
    assert cluster.names("deployments") == wanted
    assert cluster.names("daemonsets") == set()
    assert not [name for name in cluster.names("crds") if "gateway" in name or "traefik" in name]
    # No kube-proxy, no flannel: the network is for another program.
    assert "KUBE-SERVICES" not in cluster.host.run("iptables-save").stdout
    assert not cluster.host.interface("flannel.1").exists
    reason = "jsonpath='{.items[0].status.conditions[?(@.type==\"Ready\")].message}'"
    assert "cni plugin not initialized" in cluster.kubectl(f"get nodes -o {reason}")


def test_only_uses_ipv4_with_the_internet(cluster):
    def answers(address):
        return cluster.host.run(f"curl --insecure --silent --max-time 3 https://{address}:6443/readyz").rc == 0

    # An address of the Internet, that the host gives to itself for the test.
    cluster.host.check_output("ip -6 address add 2001:db8::1/128 dev lo nodad")
    try:
        assert cluster.host.run("ping -6 -c 1 -W 2 2001:db8::1").rc == 0
        assert answers("127.0.0.1")
        assert not answers("[2001:db8::1]")
    finally:
        cluster.host.check_output("ip -6 address del 2001:db8::1/128 dev lo")


def test_the_credentials_are_for_root_only(cluster):
    for path in (CONFIG, CREDENTIALS, f"{DATA}/server/token"):
        file = cluster.host.file(path)
        assert (file.user, file.mode) == ("root", 0o600), path


def test_a_secret_is_not_readable_on_the_disk(cluster):
    cluster.kubectl("create secret generic k3stest --from-literal=key=goabonga-vps-in-clear")
    cluster.kubectl("create configmap k3stest --from-literal=key=goabonga-vps-in-a-configmap")

    def on_the_disk(text):
        return cluster.host.run(f"grep -rlaF {text} {DATA}/server/db").rc == 0

    # The object that is not a secret proves that the search works.
    assert on_the_disk("goabonga-vps-in-a-configmap")
    assert not on_the_disk("goabonga-vps-in-clear")


def test_the_api_is_valid_for_the_given_names(cluster, k3s):
    assert cluster.accepts(NAME)
    assert not cluster.accepts("k3s.example.com")
    started = cluster.started()
    assert not k3s(k3s_api_names=[NAME, "k3s.example.com"]).failed
    assert cluster.started() != started
    # The API answers a moment before its certificate has the new names.
    deadline = time.monotonic() + 20
    while not cluster.accepts("k3s.example.com") and time.monotonic() < deadline:
        time.sleep(1)
    assert cluster.accepts("k3s.example.com")
    assert cluster.accepts(NAME)
