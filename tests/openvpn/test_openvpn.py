# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the openvpn role: the menu through SSH, and real connections to the VPN.

A device is a network namespace of the host, linked to it by a veth pair.
"""

import time

import pytest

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

    def state(self, name):
        return next(line for line in self.do("list").splitlines() if line.split()[0] == name)

    def clean(self):
        self.disconnect()
        for line in self.do("list").splitlines():
            if line.startswith("No device"):
                return
            self.do(f"remove {line.split()[0]}")


@pytest.fixture(scope="module")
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


@pytest.fixture(scope="module")
def openvpn(run_role, machine):
    key = machine.file(f"{WORK}/key.pub").content_string.strip()

    def run(check=False, **options):
        variables = {"openvpn_host": HOST, "openvpn_admin_keys": [key], **options}
        return run_role("openvpn", variables, check=check)

    return run


@pytest.fixture(scope="module")
def installed(machine, openvpn):
    run = openvpn()
    assert not run.failed
    assert run.changed > 0
    return Vpn(machine)


@pytest.fixture
def vpn(installed):
    installed.clean()
    return installed


def assert_untouched(machine):
    assert [path for path in INSTALLED if machine.file(path).exists] == []


def test_does_nothing_by_default(machine, openvpn):
    run = openvpn(openvpn_host="")
    assert not run.failed
    assert run.changed == 0
    assert_untouched(machine)


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"openvpn_host": "vpn.example.com\nup /bin/sh"}, "openvpn_host must be a name or an address"),
        ({"openvpn_port": 70000}, "openvpn_host must be a name or an address"),
        ({"openvpn_network": "10.8.0.1/24"}, "openvpn_network is not a network"),
        ({"openvpn_admin_keys": ['command="/bin/sh" ssh-ed25519 AAAA']}, "must hold public SSH keys without options"),
    ],
    ids=["host", "port", "network", "key"],
)
def test_refuses_an_invalid_variable_before_any_change(machine, openvpn, options, message):
    run = openvpn(**options)
    assert run.failed
    assert run.changed == 0
    assert run.says(message)
    assert_untouched(machine)


def test_check_mode_works_before_the_first_run(machine, openvpn):
    run = openvpn(check=True)
    assert not run.failed
    assert run.changed > 0
    assert_untouched(machine)


def test_changes_nothing_the_second_time_and_keeps_the_devices(vpn, openvpn):
    vpn.do("add phone")
    before = vpn.profile("phone")
    run = openvpn()
    assert not run.failed
    assert run.changed == 0
    assert vpn.profile("phone") == before
    service = vpn.host.service(SERVICE)
    assert service.is_running
    assert service.is_enabled


def test_a_device_connects_with_its_profile(vpn):
    assert vpn.do("list").startswith("No device yet")
    vpn.do("add phone")
    assert "never connected" in vpn.state("phone")
    assert vpn.connect(vpn.profile("phone"))
    assert vpn.state("phone").endswith(" connected")
    vpn.disconnect()
    # Long before the server would notice by itself, after two minutes.
    deadline = time.monotonic() + 20
    while vpn.state("phone").endswith(" connected") and time.monotonic() < deadline:
        time.sleep(1)
    assert "offline, last seen" in vpn.state("phone")


def test_the_tunnel_does_not_use_the_acceleration_of_the_kernel(vpn):
    link = vpn.host.check_output("ip -details link show tun0")
    assert "tun type tun" in link, link


def test_another_device_does_not_cut_the_first_one(vpn):
    vpn.do("add phone")
    assert vpn.connect(vpn.profile("phone"))
    started = vpn.host.check_output(f"systemctl show -P ActiveEnterTimestampMonotonic {SERVICE}")
    vpn.do("add pc")
    vpn.do("remove pc")
    assert vpn.reaches(1)
    assert vpn.host.check_output(f"systemctl show -P ActiveEnterTimestampMonotonic {SERVICE}") == started


def test_a_removed_device_is_cut_at_once_and_stays_out(vpn):
    vpn.do("add phone")
    old = vpn.profile("phone")
    assert vpn.connect(old)
    vpn.do("remove phone")
    time.sleep(1)
    assert not vpn.reaches(6)
    # The same name later: the lost phone must not come back with it.
    vpn.do("add phone")
    assert vpn.is_refused(old)
    assert vpn.connect(vpn.profile("phone"))


def test_a_renewed_device_needs_its_new_profile(vpn):
    vpn.do("add phone")
    old, address = vpn.profile("phone"), vpn.state("phone").split()[1]
    vpn.do("renew phone")
    assert vpn.is_refused(old)
    assert vpn.connect(vpn.profile("phone"))
    assert vpn.state("phone").split()[1] == address


def test_the_menu_understands_the_same_commands(vpn):
    menu = vpn.ssh(stdin="add phone\\nlist\\nremove phone\\nn\\nwhat\\nexit\\n")
    assert menu.rc == 0
    assert "phone is allowed" in menu.stdout
    assert "never connected" in menu.stdout
    assert "Not understood" in menu.stderr
    assert "phone" in vpn.do("list"), "removed without a confirmation"
    vpn.ssh(stdin="remove phone\\ny\\n")
    assert "phone" not in vpn.do("list")


def test_the_menu_keeps_what_is_pasted_in_a_terminal(vpn):
    menu = vpn.ssh(stdin="add phone\\nadd pc\\nlist\\nexit\\n", options="-tt")
    assert menu.rc == 0
    assert menu.stdout.count("never connected") == 2


@pytest.mark.parametrize(
    "command",
    [
        "add",
        "add ../phone",
        "add Phone",
        "add -h",
        "add 'a b'",
        "show nobody",
        "init",
        "bash",
        "'list; id'",
        "'add $(id)'",
    ],
)
def test_the_menu_refuses_anything_else(vpn, command):
    result = vpn.ssh(command)
    assert result.rc != 0
    assert "uid=" not in result.stdout + result.stderr
    assert vpn.do("list").startswith("No device yet")


def test_the_account_opens_nothing_but_the_menu(vpn):
    result = vpn.ssh(options="-o ExitOnForwardFailure=yes -R 12345:127.0.0.1:22", command="list")
    assert result.rc != 0, "a tunnel was opened"
    copy = vpn.host.run(
        f"scp -i {WORK}/key -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no "
        f"-o UserKnownHostsFile=/dev/null vpn@127.0.0.1:/etc/passwd {WORK}/copy || exit 1"
    )
    assert copy.rc != 0
    assert not vpn.host.file(f"{WORK}/copy").exists
    # What the account could do if it left the menu.
    assert vpn.host.run("runuser -u vpn -- sudo -n /bin/true").rc != 0
    assert vpn.host.run(f"runuser -u vpn -- ls {DIRECTORY}/devices").rc != 0
    assert vpn.host.run(f"runuser -u vpn -- cat {DIRECTORY}/ca.key").rc != 0


def test_the_keys_are_readable_by_root_only(vpn):
    vpn.do("add phone")
    for name in ["ca.key", "server.key", "tls-crypt.key", "devices/phone.json"]:
        file = vpn.host.file(f"{DIRECTORY}/{name}")
        assert (file.user, file.mode) == ("root", 0o600), name
