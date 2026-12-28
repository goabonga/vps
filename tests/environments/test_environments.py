# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the values that each environment gives to the roles. They need no host.

The tests of a role use their own values: on a runner they never read inventories/, so they
cannot find a mistake there. These ones read each environment as Ansible does, and compare it
with the roles of the working tree. They connect to nothing and change nothing.

Production reads some values in the branch that Flux follows: origin/kubernetes/production must
have been fetched.
"""

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
ENVIRONMENTS = sorted(path.parent for path in ROOT.glob("inventories/*/hosts.yml"))
SPECS = {path.parents[1].name: path for path in sorted(ROOT.glob("roles/*/meta/argument_specs.yml"))}
# Their validate.yml also reads the host: its system, its keys. Only the types are checked here.
READ_HOST = {"openvpn", "sysctl"}


def ansible(*command):
    # The address of production is a secret: this one belongs to nobody.
    environment = {**os.environ, "VPS_HOST": "192.0.2.1"}
    return subprocess.run(command, cwd=ROOT, env=environment, capture_output=True, text=True, check=False)


def check(inventory, role):
    """Runs the checks of a role with the values of an inventory."""
    variables = {"checked_role": role, "specs": str(SPECS[role]), "reads_host": role in READ_HOST}
    playbook = "tests/environments/values.yml"
    return ansible("ansible-playbook", "-i", str(inventory), "-c", "local", playbook, "-e", json.dumps(variables))


def unread(inventory):
    """The variables of an inventory that no role reads, nor another variable."""
    listed = ansible("ansible-inventory", "-i", str(inventory), "--list")
    assert listed.returncode == 0, listed.stderr
    specs = [yaml.safe_load(path.read_text())["argument_specs"]["main"]["options"] for path in SPECS.values()]
    options = {name for spec in specs for name in spec}
    # A role without options, such as version, is read as text.
    without = [path for path in ROOT.glob("roles/*/tasks/*.yml") if path.parents[1].name not in SPECS]
    found = set()
    for variables in json.loads(listed.stdout)["_meta"]["hostvars"].values():
        for name in variables:
            others = [json.dumps(value) for other, value in variables.items() if other != name]
            text = "\n".join([*others, *(path.read_text() for path in without)])
            if name not in options and not name.startswith("ansible_") and not re.search(rf"\b{name}\b", text):
                found.add(name)
    return found


@pytest.mark.parametrize("environment", ENVIRONMENTS, ids=lambda path: path.name)
def test_every_variable_is_read(environment):
    """Ansible says nothing of a misspelt variable: the role takes its default."""
    assert unread(environment) == set()


@pytest.mark.parametrize("role", SPECS)
@pytest.mark.parametrize("environment", ENVIRONMENTS, ids=lambda path: path.name)
def test_the_role_accepts_the_values(collection, environment, role):
    result = check(environment, role)
    assert result.returncode == 0, result.stdout + result.stderr


def substituted(environment, component):
    path = ROOT / "kubernetes/environments" / environment.name / f"{component}.yaml"
    return yaml.safe_load(path.read_text())["spec"]["postBuild"]["substitute"]


@pytest.mark.parametrize("environment", ENVIRONMENTS, ids=lambda path: path.name)
def test_step_ca_signs_the_pages_of_the_vpn_and_no_other(environment):
    """Three components hold these names: a certificate would wait for ever, or more would be allowed."""
    gateway, authority = substituted(environment, "gateway-vpn"), substituted(environment, "step-ca")
    names = json.loads(gateway["vpn_gateway_names"])
    issuer = json.loads(gateway["vpn_public_issuer"])
    # Only where there is no public DNS.
    public = [gateway["vpn_public_name"]] if issuer["kind"] == "StepClusterIssuer" else []
    assert names + public == json.loads(f"[{authority['step_ca_pages']}]")
    assert names + public == json.loads(substituted(environment, "step-issuer")["step_issuer_pages"])
    # The policy of the public gateway would refuse this name for its own issuer.
    assert issuer["name"] != substituted(environment, "gateway")["gateway_issuer"]


@pytest.mark.parametrize("environment", ENVIRONMENTS, ids=lambda path: path.name)
def test_the_accounts_have_one_name_on_both_gateways(environment):
    """The public gateway serves the certificate of the other one: with another name, nobody could enter."""
    name = substituted(environment, "gateway-vpn")["vpn_public_name"]
    assert substituted(environment, "gateway")["auth_name"] == name
    assert substituted(environment, "vps-auth")["auth_name"] == name


@pytest.mark.parametrize("environment", ENVIRONMENTS, ids=lambda path: path.name)
def test_the_page_and_the_accounts_know_each_other(environment):
    """Each one holds the name of the other: with a mistake, nobody comes back from the sign-in."""
    page, accounts = substituted(environment, "vps-ssr"), substituted(environment, "vps-auth")
    assert page["auth_name"] == accounts["auth_name"]
    assert accounts["ssr_name"] == page["ssr_name"]
    # The page only offers a sign-up that the accounts accept.
    assert page["sign_up"] == accounts["sign_up"]
    assert page["vpn_gateway_address"] == substituted(environment, "gateway-vpn")["vpn_gateway_address"]


@pytest.mark.parametrize("environment", ENVIRONMENTS, ids=lambda path: path.name)
def test_the_dns_of_the_vpn_accepts_the_pages_of_the_cluster(environment):
    """The role and the cluster each hold the address of the webhook, and the one of the gateway."""
    listed = ansible("ansible-inventory", "-i", str(environment), "--list")
    assert listed.returncode == 0, listed.stderr
    (role,) = json.loads(listed.stdout)["_meta"]["hostvars"].values()
    gateway, publisher = substituted(environment, "gateway-vpn"), substituted(environment, "external-dns")
    assert role["dns_published_address"] == gateway["vpn_gateway_address"]
    assert role["dns_webhook_address"] == publisher["external_dns_webhook_address"]
    domain, devices = role["dns_published_domain"], f".{role['openvpn_domain']}"
    names = json.loads(gateway["vpn_gateway_names"])
    assert names
    assert [name for name in names if not name.endswith(f".{domain}") or name.endswith(devices)] == []


@pytest.fixture
def inventory(tmp_path):
    def write(**variables):
        (tmp_path / "hosts.yml").write_text(json.dumps({"all": {"hosts": {"vps": None}, "vars": variables}}))
        return tmp_path

    return write


def test_finds_a_misspelt_variable(inventory):
    assert unread(inventory(firewall_tcp_ports=[22], firewall_tcp_port=[22])) == {"firewall_tcp_port"}


@pytest.mark.parametrize("ports", ["ssh", [70000]], ids=["type", "value"])
def test_finds_a_wrong_value(collection, inventory, ports):
    assert check(inventory(firewall_tcp_ports=[22]), "firewall").returncode == 0
    assert check(inventory(firewall_tcp_ports=ports), "firewall").returncode != 0
