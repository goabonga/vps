# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The files that the solution ubuntu-server installs, read by the programs of Ubuntu 24.04.

The playbooks themselves do not run here.
"""

import os
import subprocess
from pathlib import Path

from jinja2 import Environment, StrictUndefined

ROLES = Path(__file__).parents[2] / "solutions/ubuntu-server/roles"
DOCKER = os.environ.get("DOCKER", "docker")

SCRIPT = """
set -eu
export DEBIAN_FRONTEND=noninteractive
apt-get -qq update >/dev/null
apt-get -qq install --no-install-recommends nftables openssh-server >/dev/null 2>&1
mkdir -p /run/sshd
nft -f /given/harden.nft
# A second time: it replaces the rules, and does not add to them.
nft -f /given/harden.nft
nft list table inet harden
cp /given/harden.conf /etc/ssh/sshd_config.d/00-harden.conf
echo PasswordAuthentication yes > /etc/ssh/sshd_config.d/50-cloud-init.conf
sshd -T
"""


def render(template: str, **variables: object) -> str:
    environment = Environment(  # noqa: S701 - these are not pages
        undefined=StrictUndefined, trim_blocks=True, keep_trailing_newline=True
    )
    text = (ROLES / template).read_text()
    return environment.from_string(text).render(ansible_managed="", **variables)


def test_ubuntu_accepts_the_firewall_and_the_settings_of_ssh(tmp_path: Path) -> None:
    tmp_path.chmod(0o755)
    (tmp_path / "harden.nft").write_text(
        render(
            "firewall/templates/harden.nft.j2",
            firewall_tcp_ports=[443, 22, 80],
            firewall_udp_ports=[51820],
            firewall_ssh_per_minute=20,
        )
    )
    (tmp_path / "harden.conf").write_text(
        render(
            "ssh/templates/harden.conf.j2",
            ssh_settings={"PasswordAuthentication": "no", "PermitRootLogin": "no"},
        )
    )

    result = subprocess.run(  # noqa: S603
        [DOCKER, "run", "--rm", "--interactive", "--cap-add", "NET_ADMIN"]
        + ["--volume", f"{tmp_path}:/given:ro", "ubuntu:24.04", "sh"],
        input=SCRIPT,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    said = result.stdout
    assert "policy drop" in said
    assert "tcp dport { 22, 80, 443 } accept" in said
    assert said.count("udp dport 51820 accept") == 1
    # The first file that sshd reads counts, whatever the image of the host says after.
    assert "\npasswordauthentication no\n" in said
    assert "\npermitrootlogin no\n" in said
