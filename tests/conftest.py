# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""What the tests of every role share.

The roles really change the host they run on, which --target names:
  - development: the VM of scripts/dev-vm.sh, which must be running;
  - runner: this machine, only when it is a GitHub runner, thrown away afterwards.

The tests of a role are in tests/<role>/test_<role>.py. They run the role with
the `run_role` fixture and look at the host with `host` (testinfra, as root).
"""

import json
import os
import re
import subprocess
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import pytest
import testinfra
import yaml
from authority import Authority
from cluster import follow, install

ROOT = Path(__file__).resolve().parent.parent
INVENTORY = ROOT / "inventories" / "development"
COMPONENTS = ROOT / "kubernetes" / "components"


@dataclass
class Run:
    """The result of a run of a role."""

    failed: bool
    changed: int
    output: str

    def says(self, text):
        # Ansible wraps its messages.
        return " ".join(text.split()) in " ".join(self.output.split())


def pytest_addoption(parser):
    parser.addoption("--target", choices=["development", "runner"], help="the host that the roles change")
    parser.addoption(
        "--upgrade-from",
        type=Path,
        metavar="DIRECTORY",
        help="a copy of an older kubernetes/: run_components() starts it, then upgrades it to the one of the repository",
    )


@pytest.fixture(scope="session")
def target(request):
    target = request.config.getoption("--target")
    if target is None:
        pytest.exit("--target is required: development or runner (see tests/conftest.py)", returncode=4)
    if target == "runner" and os.environ.get("GITHUB_ACTIONS") != "true":
        pytest.exit("--target runner would change this machine, which is not a GitHub runner", returncode=4)
    return target


@pytest.fixture(scope="session")
def host(target):
    if target == "runner":
        return testinfra.get_host("local://", sudo=True)
    hosts = yaml.safe_load((INVENTORY / "hosts.yml").read_text())
    address = hosts["all"]["hosts"]["vps"]["ansible_host"]
    connection = yaml.safe_load((INVENTORY / "group_vars" / "all" / "main.yml").read_text())
    return testinfra.get_host(
        f"ssh://{connection['ansible_user']}@{address}",
        ssh_identity_file=connection["ansible_ssh_private_key_file"].replace("{{ inventory_dir }}", str(INVENTORY)),
        ssh_extra_args=connection["ansible_ssh_common_args"],
        sudo=True,
    )


@pytest.fixture(scope="session")
def shell(target):
    """The start of a command that runs the rest on the host, for the scripts that need one."""
    if target == "runner":
        return "sudo"
    address = yaml.safe_load((INVENTORY / "hosts.yml").read_text())["all"]["hosts"]["vps"]["ansible_host"]
    connection = yaml.safe_load((INVENTORY / "group_vars" / "all" / "main.yml").read_text())
    key = connection["ansible_ssh_private_key_file"].replace("{{ inventory_dir }}", str(INVENTORY))
    return f"ssh -i {key} {connection['ansible_ssh_common_args']} {connection['ansible_user']}@{address} sudo"


# Stops a cluster with its containers, and leaves its files.
STOP_CLUSTER = """
systemctl disable --now k3s.service 2>/dev/null
systemctl kill --signal=KILL kubepods.slice 2>/dev/null
pkill -KILL -f '/var/lib/rancher/k3s/data/[^/]*/bin/[c]ontainerd-shim'
sleep 1
awk '$2 ~ "^/(run/k3s|run/netns/cni-|var/lib/kubelet)" {print $2}' /proc/mounts | sort -r | xargs -r umount -l
# What Cilium leaves: its interfaces, its programs in the kernel and its rules.
ip -o link | grep -oE '(cilium_[a-z]+|lxc[0-9a-z_]+)@?' | tr -d @ | sort -u | xargs -r -n 1 ip link del 2>/dev/null
rm -rf /sys/fs/bpf/cilium /sys/fs/bpf/tc /run/cilium/state /etc/sysctl.d/99-zzz-override_cilium.conf
for family in iptables ip6tables; do
  if $family-save | grep -q CILIUM; then $family-save | grep -v CILIUM | $family-restore; fi
done
rm -rf /run/k3s /run/netns/cni-*
true
"""
CLUSTER = [
    "/etc/cni",
    "/etc/rancher",
    "/etc/systemd/system/k3s.service",
    "/opt/cni",
    "/usr/local/bin/k3s",
    "/var/lib/kubelet",
    "/var/lib/rancher",
]


@pytest.fixture(scope="module")
def without_cluster(host):
    """The host without a cluster. The one it had, if any, is put back at the end."""
    aside = "/var/lib/goabonga-vps-cluster-test"
    before = [path for path in CLUSTER if host.file(path).exists]
    host.check_output(f"mkdir -m 700 {aside}")
    host.check_output(STOP_CLUSTER)
    for path in before:
        host.check_output(f"mkdir -p {aside}{Path(path).parent} && mv {path} {aside}{path}")
    host.check_output("systemctl daemon-reload")
    yield host
    host.check_output(STOP_CLUSTER)
    host.check_output("rm -rf " + " ".join(CLUSTER))
    for path in before:
        host.check_output(f"mv {aside}{path} {path}")
    host.check_output(f"rm -r {aside} && systemctl daemon-reload")
    if "/etc/systemd/system/k3s.service" in before:
        host.check_output("systemctl enable --now k3s.service")


@pytest.fixture(scope="session")
def upgrade_from(request):
    """The older kubernetes/ that run_components() starts from, or None."""
    return request.config.getoption("--upgrade-from")


@pytest.fixture(scope="session")
def component(upgrade_from):
    """Reads a file of kubernetes/components/, whose variables are left as they are.

    It is the older one in an upgrade: the roles made the cluster before it.
    """
    directory = upgrade_from / "components" if upgrade_from else COMPONENTS
    return lambda path: yaml.safe_load((directory / path).read_text())["spec"]


@pytest.fixture(scope="session")
def cilium_files(component):
    """The options that make the cilium role install what kubernetes/ describes.

    Cilium takes the interfaces that have a route to the outside.
    """
    return {
        "cilium_url": component("cilium/source.yaml")["url"],
        "cilium_digest": component("cilium/source.yaml")["ref"]["digest"],
        "cilium_gateway_api_url": component("gateway-api/source.yaml")["url"],
        "cilium_gateway_api_commit": component("gateway-api/source.yaml")["ref"]["commit"],
        "cilium_values": {**component("cilium/release.yaml")["values"], "devices": []},
    }


@pytest.fixture(scope="session")
def flux_files(component):
    """The options that make the flux role install what kubernetes/ describes, and follow nothing.

    The inventory of the development VM names a repository and its keys, that a test must ask
    for.
    """
    return {
        "flux_repository": "",
        "flux_public_keys": [],
        "flux_url": component("flux/source.yaml")["url"],
        "flux_digest": component("flux/source.yaml")["ref"]["digest"],
        "flux_patches": component("flux/release.yaml")["patches"],
    }


@pytest.fixture(scope="module")
def cluster(run_role, without_cluster, cilium_files, flux_files):
    """A new cluster with what the roles install: Cilium, and Flux that follows nothing yet."""
    return install(without_cluster, run_role, cilium_files, flux_files)


@pytest.fixture(scope="module")
def internal_authority(shell, tmp_path_factory):
    """The authority of the cluster, made by the first run_components() that needs step-ca."""
    return Authority(tmp_path_factory.mktemp("authority"), shell)


@pytest.fixture(scope="module")
def run_components(cluster, run_role, flux_files, internal_authority, shell, upgrade_from):
    """Applies components of kubernetes/, and what they need, in the cluster.

    with run_components("cilium", settings={"cilium": {"cilium_devices": "[eth0]"}}) as repository:

    A component that holds data gives started=, a function that writes some once it runs. With
    --upgrade-from, what runs then is the older version, and the tests find the new one.
    """
    return partial(follow, cluster, run_role, flux_files, internal_authority, shell=shell, upgrade_from=upgrade_from)


@pytest.fixture(scope="session")
def collection():
    """Installs the collection of the working tree."""
    subprocess.run([ROOT / "scripts" / "install-collection.sh", "local"], cwd=ROOT, check=True)


@pytest.fixture(scope="session")
def run_role(target, collection):
    """Runs a role: run_role("sysctl", {"sysctl_enabled": False}, check=True)."""
    inventory = ["-i", str(INVENTORY)] if target == "development" else ["-i", "localhost,", "-c", "local"]

    def run(role, variables, check=False, unreachable=False):
        command = [
            "ansible-playbook",
            *inventory,
            "tests/role.yml",
            "-e",
            json.dumps({"tested_role": role, **variables}),
        ]
        if check:
            command.append("--check")
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
        output = result.stdout + result.stderr
        # Shown by pytest when the test fails.
        print(output)
        recap = re.search(r"^\S+ +: ok=.* changed=(\d+) +unreachable=(\d+)", output, re.MULTILINE)
        assert recap and (recap[2] != "0") == unreachable, "the role did not run as expected"
        return Run(failed=result.returncode != 0, changed=int(recap[1]), output=output)

    return run
