# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""The VPN of the openvpn role, for the tests that need a device.

A device is a network namespace of the host, linked to it by a veth pair.
"""

from contextlib import contextmanager

SERVICE = "openvpn-server@goabonga-vps.service"
DIRECTORY = "/etc/openvpn/goabonga-vps"
HOST = "10.201.250.1"
VPN = "10.8.0.1"
WORK = "/root/goabonga-vps-openvpn-test"
DEVICE = "vpstest"
INSTALLED = [
    DIRECTORY,
    "/etc/openvpn/server/goabonga-vps.conf",
    "/etc/sudoers.d/goabonga-vps-openvpn",
    "/usr/local/bin/openvpn-shell",
    "/usr/local/sbin/openvpn-admin",
    "/var/lib/goabonga-vps-openvpn",
]


def ask(host, name, kind="A", server=VPN, caller=DEVICE, options=""):
    """The status of the answer of a DNS server and what it holds. No status without an answer."""
    command = f"dig @{server} {name} {kind} +time=2 +tries=1 +noall +comments +answer {options}"
    output = host.run(f"ip netns exec {caller} {command}").stdout
    # Shown by pytest when a test fails.
    print(output)
    status = output.partition("status: ")[2].partition(",")[0]
    found = [line.split()[4] for line in output.splitlines() if line and not line.startswith(";")]
    return status, found


class Vpn:
    def __init__(self, host):
        self.host = host
        self.key = host.file(f"{WORK}/key.pub").content_string.strip()

    def ssh(self, command="", stdin=None, options=""):
        """What a person does: ssh vpn@<host> <command>."""
        given = f"printf %b '{stdin}' |" if stdin else ""
        return self.host.run(
            f"{given} ssh -i {WORK}/key -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no "
            f"-o UserKnownHostsFile=/dev/null -o LogLevel=ERROR {options} vpn@127.0.0.1 {command}"
            # testinfra takes 255 for a failure of its own connection.
            " || exit 1"
        )

    def do(self, command):
        result = self.ssh(command)
        assert result.rc == 0, result.stderr
        return result.stdout

    def profile(self, name):
        return self.do(f"show {name}")

    def connect(self, profile, timeout=15):
        """Connects the device, and tells whether it reaches the host through the VPN."""
        self.disconnect()
        # The device is on the host: a recent client would change the DNS of the host too.
        profile += "\nignore-unknown-option dns-updown\ndns-updown disable"
        self.host.check_output(f"cat > {WORK}/device.ovpn <<'PROFILE'\n{profile}\nPROFILE")
        self.host.check_output(
            f"systemd-run --quiet --collect --unit=vpstest-device --property=NetworkNamespacePath=/run/netns/{DEVICE} "
            f"openvpn --config {WORK}/device.ovpn --connect-retry 1 1"
        )
        return self.reaches(timeout)

    def is_refused(self, profile):
        """The server itself must refuse the device: no address is not enough."""
        # Not what the server answered to a previous connection.
        self.disconnect()
        start = self.host.check_output("date +%s.%N")
        reached = self.connect(profile, timeout=5)
        log = self.host.check_output(f"journalctl -u vpstest-device.service --since @{start} -o cat")
        # Shown by pytest when the test fails.
        print(log)
        return not reached and "AUTH_FAILED" in log

    def reaches(self, timeout=15):
        ping = f"ip netns exec {DEVICE} ping -c 1 -W 1 {VPN}"
        return self.host.run(f"for i in $(seq {timeout}); do {ping} && exit 0; sleep 1; done; exit 1").rc == 0

    def disconnect(self):
        self.host.run("systemctl stop vpstest-device.service")

    def names(self):
        """What the DNS server reads."""
        file = self.host.file(f"{DIRECTORY}/names/devices")
        assert (file.user, file.mode) == ("root", 0o644)
        return dict(reversed(line.split()) for line in file.content_string.splitlines())

    def state(self, name):
        return next(line for line in self.do("list").splitlines() if line.split()[0] == name)

    def clean(self):
        self.disconnect()
        for line in self.do("list").splitlines():
            if line.startswith("No device"):
                return
            self.do(f"remove {line.split()[0]}")


@contextmanager
def machine(host):
    """The host, which gets back what it had at the end."""
    package = host.package("openvpn").is_installed
    # The development VM may have a server already, with its devices.
    before = [path for path in INSTALLED if host.file(path).exists]
    host.check_output(f"mkdir -m 700 {WORK}")
    if before:
        host.check_output(f"systemctl disable --now {SERVICE} && tar -C / -cpf {WORK}/before.tar {' '.join(before)}")
        host.check_output("rm -r " + " ".join(before))
    host.check_output("systemctl start ssh.service")
    host.check_output(f"ssh-keygen -q -t ed25519 -N '' -C 'a test' -f {WORK}/key")
    host.check_output(
        f"ip netns add {DEVICE} && ip link add veth-vpstest type veth peer name eth0 netns {DEVICE}"
        f" && ip addr add {HOST}/30 dev veth-vpstest && ip link set veth-vpstest up"
        f" && ip -n {DEVICE} addr add 10.201.250.2/30 dev eth0 && ip -n {DEVICE} link set eth0 up"
    )
    yield host
    host.run("systemctl stop vpstest-device.service")
    host.run(f"systemctl disable --now {SERVICE}")
    host.run(f"ip netns del {DEVICE}; ip link del veth-vpstest")
    host.run("rm -rf " + " ".join(INSTALLED))
    if before:
        host.check_output(f"tar -C / -xpf {WORK}/before.tar && systemctl enable --now {SERVICE} && rm -r {WORK}")
        return
    host.run(f"rm -r {WORK}")
    # The session of the menu outlives it for a while.
    host.run("loginctl terminate-user vpn; sleep 1; userdel --force vpn; userdel goabonga-openvpn")
    if not package:
        host.run("DEBIAN_FRONTEND=noninteractive apt-get -qq purge -y openvpn")


def options(host):
    """The variables of the role that let the tests connect a device."""
    return {"openvpn_host": HOST, "openvpn_admin_keys": [host.file(f"{WORK}/key.pub").content_string.strip()]}
