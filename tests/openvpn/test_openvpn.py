# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the openvpn role: the menu through SSH, and real connections to the VPN."""

import time

import pytest
import vpn as shared
from vpn import DIRECTORY, INSTALLED, SERVICE, VPN, WORK, Vpn

DOMAIN = "vpn.example.com"
RESERVED = f"pages.{DOMAIN}"


@pytest.fixture(scope="module")
def machine(host):
    with shared.machine(host):
        yield host


@pytest.fixture(scope="module")
def openvpn(run_role, machine):
    def run(check=False, **options):
        variables = {
            **shared.options(machine),
            "openvpn_domain": DOMAIN,
            "openvpn_reserved_names": [RESERVED],
            "openvpn_dns_domain": "example.com",
            **options,
        }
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
        ({"openvpn_domain": "vpn.example.com\nup"}, "must be DNS names"),
        ({"openvpn_dns_domain": 'example.com"'}, "must be DNS names"),
        ({"openvpn_admin_keys": ['command="/bin/sh" ssh-ed25519 AAAA']}, "must hold public SSH keys without options"),
    ],
    ids=["host", "port", "network", "domain", "DNS domain", "key"],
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
    assert "  connected" in vpn.state("phone")
    vpn.disconnect()
    # Long before the server would notice by itself, after two minutes.
    deadline = time.monotonic() + 20
    while "  connected" in vpn.state("phone") and time.monotonic() < deadline:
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


def test_a_device_has_its_name_until_it_is_removed(vpn):
    vpn.do(f"add phone nas media.{DOMAIN}")
    vpn.do("add pc")
    phone, pc = (vpn.state(name).split()[1] for name in ("phone", "pc"))
    first = {f"phone.{DOMAIN}": phone, f"nas.{DOMAIN}": phone}
    assert vpn.names() == {**first, f"media.{DOMAIN}": phone, f"pc.{DOMAIN}": pc}
    assert vpn.state("phone").endswith(f"phone.{DOMAIN}, nas.{DOMAIN}, media.{DOMAIN}")
    vpn.do("renew phone")
    assert vpn.names() == {**first, f"media.{DOMAIN}": phone, f"pc.{DOMAIN}": pc}
    vpn.do("unname phone media")
    vpn.do("name pc media")
    assert vpn.names() == {**first, f"media.{DOMAIN}": pc, f"pc.{DOMAIN}": pc}
    vpn.do("remove pc")
    assert vpn.names() == first


def test_a_device_can_have_no_name(vpn):
    vpn.do("add phone --no-dns")
    # A name of a device that DNS does not allow.
    vpn.do("add pc- --no-dns")
    assert vpn.names() == {}
    assert DOMAIN not in vpn.do("list")
    vpn.do("name phone")
    assert list(vpn.names()) == [f"phone.{DOMAIN}"]


@pytest.mark.parametrize(
    ("command", "message"),
    [
        ("add pc nas", "already a name of phone"),
        ("name phone pages", "is reserved"),
        (f"name phone {RESERVED}", "is reserved"),
        ("add nas", "or add --no-dns"),
        ("add pc-", "or add --no-dns"),
        ("add pages", "or add --no-dns"),
        ("add pc web --no-dns", "gives no name at all"),
        ("name phone a.b", "cannot be a DNS name"),
        ("name phone www.example.com", "cannot be a DNS name"),
        ("name phone '*'", "cannot be a DNS name"),
        ("name phone Web", "cannot be a DNS name"),
        ("name phone web-", "cannot be a DNS name"),
        ("name phone 'web\n10.8.0.9'", "cannot be a DNS name"),
        ("unname phone web", "is not a name of phone"),
        ("name nobody web", "there is no device named nobody"),
    ],
)
def test_a_name_that_cannot_be_given_is_refused(vpn, command, message):
    vpn.do("add phone nas")
    before = vpn.names()
    # Through the account of the menu: the program itself must refuse.
    result = vpn.host.run(f"runuser -u vpn -- sudo -n /usr/local/sbin/openvpn-admin {command}")
    assert result.rc != 0
    assert message in result.stderr
    assert vpn.names() == before
    assert len(vpn.do("list").splitlines()) == 1


def test_a_device_of_before_the_names_keeps_working(vpn):
    """It has none by itself, until somebody gives it."""
    vpn.do("add phone")
    program = (
        "import json, pathlib, sys; path = pathlib.Path(sys.argv[1]); device = json.loads(path.read_text());"
        " del device['names']; path.write_text(json.dumps(device))"
    )
    vpn.host.check_output(f'python3 -c "{program}" {DIRECTORY}/devices/phone.json')
    vpn.do("add pc")
    assert list(vpn.names()) == [f"pc.{DOMAIN}"]
    profile = vpn.profile("phone")
    assert "never connected" in vpn.state("phone")
    vpn.do("name phone")
    assert vpn.names().keys() == {f"phone.{DOMAIN}", f"pc.{DOMAIN}"}
    assert vpn.connect(profile), "a new name needs no new profile"


def test_a_device_learns_which_dns_server_to_ask(vpn):
    vpn.do("add phone")
    start = vpn.host.check_output("date +%s.%N")
    assert vpn.connect(vpn.profile("phone"))
    log = vpn.host.check_output(f"journalctl -u vpstest-device.service --since @{start} -o cat")
    assert f"dhcp-option DNS {VPN}" in log
    assert f"dns server 0 address {VPN}" in log
    assert "dns server 0 resolve-domains example.com" in log
    # The Internet stays outside of the tunnel.
    assert "redirect-gateway" not in log


@pytest.fixture
def hook(vpn):
    """In the place of openvpn-dnsmasq: it notes what OpenVPN gives it."""
    path, notes = "/usr/bin/openvpn-dnsmasq", f"{WORK}/hook"
    assert not vpn.host.file(path).exists
    script = f'#!/bin/sh\n{{ echo "$script_type $dev"; env | grep ^foreign_option_ || true; }} >> {notes}\n'
    vpn.host.check_output(f"printf %b '{script}' > {path} && chmod 755 {path}")
    yield lambda: vpn.host.check_output(f"cat {notes}").splitlines()
    vpn.disconnect()
    vpn.host.check_output(f"rm -f {path} {notes}")


def test_a_computer_with_dnsmasq_gets_the_server_and_its_domain(vpn, hook):
    vpn.do("add pc")
    assert "openvpn-dnsmasq" not in vpn.profile("pc"), "a phone does not have the script"
    assert vpn.connect(vpn.profile("pc --dnsmasq"))
    given = hook()
    assert given[0].startswith("up tun")
    assert sorted(line.partition("=")[2] for line in given[1:]) == [
        f"dhcp-option DNS {VPN}",
        "dhcp-option DOMAIN example.com",
    ]
    vpn.disconnect()
    assert any(line.startswith("down tun") for line in hook())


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
        "add 'a ../b'",
        "name",
        "unname phone",
        "list --no-dns",
        "add phone --help",
        "show nobody",
        "show nobody --dnsmasq",
        "show --dnsmasq",
        "show phone pc",
        "show phone --no-dns",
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
