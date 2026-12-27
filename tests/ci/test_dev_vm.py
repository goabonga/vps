# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of what scripts/dev-vm.sh refuses before it makes a VM. They need no libvirt."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ADDRESS = re.search(r"ansible_host: (\S+)", (ROOT / "inventories/development/hosts.yml").read_text())[1]
SUBNET = ADDRESS.rsplit(".", 1)[0]
MAC = "52:54:00:00:00:61"
OLD = f"<network><host mac='{MAC}' name='vps-dev-01' ip='192.0.2.61'/><host mac='52:54:00:00:00:11' name='other' ip='192.0.2.11'/></network>"
# Answers from the files of a directory, named after the arguments, and writes what it is asked.
PROGRAM = """#!/bin/sh
echo "$(basename "$0") $*" >> "$ANSWERS/calls"
[ "$1" != -c ] || shift 2
[ "$1" != net-update ] || exit 0
cat "$ANSWERS/$(echo "$*" | tr ' /' '__')" 2> /dev/null
"""
READY = {"uri": "qemu:///system", "pool-info_images": "State:          running"}


@pytest.fixture
def machine(tmp_path):
    """Runs the script with a libvirt that gives these answers, and fails for the others."""
    # A copy: the script writes next to itself.
    for path in ("scripts/dev-vm.sh", "inventories/development/hosts.yml"):
        (tmp_path / path).parent.mkdir(parents=True)
        shutil.copy2(ROOT / path, tmp_path / path)
    for name in ("virsh", "ip"):
        (tmp_path / name).write_text(PROGRAM)
        (tmp_path / name).chmod(0o755)

    def run(action, **answers):
        for name, answer in answers.items():
            (tmp_path / name).write_text(answer + "\n")
        environment = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "ANSWERS": str(tmp_path)}
        done = subprocess.run([tmp_path / "scripts/dev-vm.sh", action], env=environment, capture_output=True, text=True, check=False)
        done.calls = (tmp_path / "calls").read_text().splitlines()
        # Nothing was made.
        assert not [call for call in done.calls if re.search(r"net-define|net-start|vol-create|virsh.* start", call)]
        return done

    return run


@pytest.mark.parametrize(
    ("answers", "message"),
    [
        ({}, "libvirt does not answer"),
        ({"uri": "qemu:///system"}, "pool-start images"),
        ({**READY, "dominfo_vps-dev-01": "", "domiflist_vps-dev-01": "vnet0 network default virtio x"}, "destroy, then up"),
        ({**READY, f"-4_route_show_root_{SUBNET}.0_24": f"{SUBNET}.0/24 dev eth0"}, "is already used on this computer"),
        ({**READY, "link_show_virbr-vps-dev": "7: virbr-vps-dev"}, "already exists, and this script did not make it"),
        (
            {**READY, "net-list_--all_--name": "lab", "net-dumpxml_lab": f"<ip address='{SUBNET}.1' prefix='24'>"},
            "the network lab of libvirt already uses",
        ),
        ({**READY, "net-info_vps-dev": "", "net-dumpxml_vps-dev": "<network/>"}, "this script did not make it"),
        (
            {**READY, "net-info_vps-dev": "", "net-dumpxml_vps-dev": f"<host mac='{MAC}' ip='192.0.2.1'/>"},
            f"another address than {ADDRESS}",
        ),
    ],
)
def test_it_says_what_is_wrong_and_makes_nothing(machine, answers, message):
    done = machine("up", **answers)
    assert done.returncode == 1
    assert message in done.stderr


def test_only_the_reservation_of_the_vm_leaves_the_old_network(machine):
    done = machine("destroy", **READY, **{"net-dumpxml_default": OLD.replace("><", ">\n<")})
    assert done.returncode == 0, done.stderr
    (update,) = [call for call in done.calls if "net-update" in call]
    assert MAC in update and "52:54:00:00:00:11" not in update
    assert update.endswith("--config")


def test_a_network_of_something_else_is_not_removed(machine):
    done = machine("destroy", **READY, **{"net-info_vps-dev": "Active: yes", "net-dumpxml_vps-dev": "<network/>"})
    assert done.returncode == 0, done.stderr
    assert not [call for call in done.calls if re.search("net-(destroy|undefine)", call)]
