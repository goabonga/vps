# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of the dns role: who gets an answer, about which names, and what stops it.

The questions come from a device that is connected to the VPN of the openvpn role, and from a
stranger, on another network of the host. A second dnsmasq is the DNS of the Internet: it writes
down every question that leaves the server.
"""

import pytest
import vpn as shared
from served import eventually
from vpn import DEVICE, VPN, Vpn

SERVICE = "goabonga-vps-dns.service"
DOMAIN = "vpn.example.com"
PAGE = "page.example.com"
PUBLIC, ADDRESS = "www.example.com", "192.0.2.7"
UPSTREAM = "127.0.0.99"
QUESTIONS = f"{shared.WORK}/questions"
STRANGER, LINK = "dnsstranger", "veth-dnstest"
LINKED = "10.201.249.1"
WEBHOOK, CERTIFICATE = "goabonga-vps-dns-webhook.service", "goabonga-vps-dns-certificate.service"
WATCHERS = ["goabonga-vps-dns-certificate.timer", "goabonga-vps-dns-reload.path"]
FILES = "/var/lib/goabonga-vps-dns"
INSTALLED = [
    "/etc/goabonga-vps-dns",
    *(
        f"/etc/systemd/system/{unit}"
        for unit in (SERVICE, WEBHOOK, CERTIFICATE, *WATCHERS, "goabonga-vps-dns-reload.service")
    ),
    "/usr/local/libexec/goabonga-vps-dns-webhook",
    "/usr/local/libexec/goabonga-vps-dns-webhook-certificate",
    FILES,
]


class Dns:
    def __init__(self, vpn):
        self.vpn = vpn
        self.host = vpn.host

    def ask(self, name, kind="A", server=VPN, caller=DEVICE, options=""):
        """The status of the answer and what it holds. No status without an answer."""
        command = f"dig @{server} {name} {kind} +time=2 +tries=1 +noall +comments +answer {options}"
        output = self.host.run(f"ip netns exec {caller} {command}").stdout
        # Shown by pytest when a test fails.
        print(output)
        status = output.partition("status: ")[2].partition(",")[0]
        found = [line.split()[4] for line in output.splitlines() if line and not line.startswith(";")]
        return status, found

    def left(self, name):
        """Whether a question about this name left the server."""
        return name in self.host.file(QUESTIONS).content_string

    def show(self, setting):
        return self.host.check_output(f"systemctl show -P {setting} {SERVICE}")


def sockets(host):
    """Who listens on the port 53, and where."""
    lines = host.check_output("ss -Hlntup 'sport = :53'").splitlines()
    return {(line.split()[4], line.split('"')[1]) for line in lines}


@pytest.fixture(scope="module")
def machine(host):
    with shared.machine(host):
        package = host.package("dnsmasq-base").is_installed
        before = [path for path in INSTALLED if host.file(path).exists]
        assert not before, "this host has a DNS server for its VPN already"
        host.check_output(
            f"ip netns add {STRANGER} && ip link add {LINK} type veth peer name eth0 netns {STRANGER}"
            f" && ip addr add {LINKED}/24 dev {LINK} && ip link set {LINK} up"
            f" && ip -n {STRANGER} addr add 10.201.249.2/24 dev eth0 && ip -n {STRANGER} link set eth0 up"
            f" && ip -n {STRANGER} route add default via {LINKED}"
        )
        yield host
        host.run(f"systemctl disable --now {SERVICE} {' '.join(WATCHERS)}; systemctl stop {WEBHOOK}; systemctl stop dnstest-upstream.service")
        host.run(f"rm -rf {' '.join(INSTALLED)}; systemctl daemon-reload")
        host.run(f"ip netns del {STRANGER}; ip link del {LINK}; userdel goabonga-dns; userdel goabonga-dns-webhook")
        if not package:
            host.run("DEBIAN_FRONTEND=noninteractive apt-get -qq purge -y dnsmasq-base")


@pytest.fixture(scope="module")
def dns_role(run_role, machine):
    def run(check=False, **options):
        variables = {
            "dns_interface": "tun0",
            "dns_local_domains": [DOMAIN],
            "dns_hosts_directories": [f"{shared.DIRECTORY}/names"],
            "dns_upstreams": [UPSTREAM],
            "dns_published_domain": "example.com",
            "dns_published_address": "10.8.0.254",
            "dns_webhook_address": VPN,
            **options,
        }
        return run_role("dns", variables, check=check)

    return run


@pytest.fixture(scope="module")
def before(machine):
    """How the host itself resolves names, before the role."""
    return sockets(machine), machine.check_output("readlink -f /etc/resolv.conf; cat /etc/resolv.conf")


@pytest.fixture(scope="module")
def installed(machine, before, dns_role, run_role):
    """In the order of the site: the DNS starts before the interface of the VPN exists."""
    run = dns_role()
    assert not run.failed
    assert run.changed > 0
    options = {**shared.options(machine), "openvpn_domain": DOMAIN, "openvpn_dns_domain": "example.com"}
    assert not run_role("openvpn", options).failed
    machine.check_output(
        "systemd-run --quiet --collect --unit=dnstest-upstream dnsmasq --keep-in-foreground --user=root --conf-file=/dev/null"
        f" --listen-address={UPSTREAM} --bind-interfaces --no-resolv --no-hosts --pid-file={shared.WORK}/upstream.pid"
        f" --address=/{PUBLIC}/{ADDRESS} --address=/{PAGE}/2001:db8::7 --log-queries --log-facility={QUESTIONS}"
    )
    return Dns(Vpn(machine))


@pytest.fixture
def dns(installed):
    """With one device, also named nas, that is connected."""
    installed.vpn.clean()
    installed.vpn.do("add phone nas")
    assert installed.vpn.connect(installed.vpn.profile("phone"))
    assert eventually(lambda: installed.ask(f"nas.{DOMAIN}")[1], 15)
    return installed


def address(dns, device):
    return dns.vpn.state(device).split()[1]


def test_does_nothing_by_default(machine, dns_role):
    run = dns_role(dns_interface="")
    assert not run.failed
    assert run.changed == 0
    assert not any(machine.file(path).exists for path in INSTALLED)


@pytest.mark.parametrize(
    "options",
    [
        {"dns_interface": "tun0\nport=5353"},
        {"dns_local_domains": ["*.example.com"]},
        {"dns_hosts_directories": ["/etc/../root"]},
        {"dns_upstreams": []},
        {"dns_upstreams": ["dns.example.com"]},
    ],
    ids=["interface", "domain", "directory", "no upstream", "upstream"],
)
def test_refuses_an_invalid_variable_before_any_change(machine, dns_role, options):
    run = dns_role(**options)
    assert run.failed
    assert run.changed == 0
    assert run.says("dns_interface must be the name of an interface")
    assert not any(machine.file(path).exists for path in INSTALLED)


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"dns_published_domain": DOMAIN}, "dns_published_domain must be a DNS name"),
        ({"dns_published_domain": "*.example.com"}, "dns_published_domain must be a DNS name"),
        ({"dns_published_address": ""}, "dns_published_domain must be a DNS name"),
        ({"dns_webhook_network": "any"}, "dns_published_domain must be a DNS name"),
    ],
    ids=["the devices", "every name", "no address", "network"],
)
def test_refuses_to_let_the_cluster_publish_too_much(machine, dns_role, options, message):
    run = dns_role(**options)
    assert run.failed
    assert run.changed == 0
    assert run.says(message)


def test_check_mode_works_before_the_first_run(machine, dns_role):
    run = dns_role(check=True)
    assert not run.failed
    assert run.changed > 0
    assert not any(machine.file(path).exists for path in INSTALLED)


def test_changes_nothing_the_second_time(dns, dns_role):
    process = dns.show("MainPID")
    run = dns_role()
    assert not run.failed
    assert run.changed == 0
    assert dns.show("MainPID") == process
    assert dns.host.service(SERVICE).is_enabled


@pytest.mark.parametrize("options", ["", "+tcp"], ids=["udp", "tcp"])
def test_a_device_finds_another_one_by_its_name(dns, options):
    assert dns.ask(f"nas.{DOMAIN}", options=options) == ("NOERROR", [address(dns, "phone")])


def test_the_changes_of_a_name_need_no_restart(dns):
    process = dns.show("MainPID")
    dns.vpn.do("add pc web")
    assert eventually(lambda: dns.ask(f"web.{DOMAIN}") == ("NOERROR", [address(dns, "pc")]), 10)
    dns.vpn.do("unname phone nas")
    dns.vpn.do("name pc nas")
    assert eventually(lambda: dns.ask(f"nas.{DOMAIN}") == ("NOERROR", [address(dns, "pc")]), 10)
    dns.vpn.do("remove pc")
    for name in ("nas", "web", "pc"):
        assert eventually(lambda asked=name: dns.ask(f"{asked}.{DOMAIN}") == ("NXDOMAIN", []), 10), name
    assert dns.show("MainPID") == process


def test_our_names_never_leave_the_server(dns):
    """The public DNS must not know them, nor answer in their place."""
    # Without an IPv6 address, the name exists all the same.
    assert dns.ask(f"nas.{DOMAIN}", "AAAA") == ("NOERROR", [])
    assert dns.ask(f"unknown.{DOMAIN}") == ("NXDOMAIN", [])
    assert dns.ask(PUBLIC) == ("NOERROR", [ADDRESS])
    assert dns.left(PUBLIC)
    assert not dns.left(DOMAIN)


def test_the_other_names_are_answered_as_elsewhere_and_not_logged(dns):
    """A phone sends all its questions to the DNS of its VPN: it would have no Internet."""
    assert dns.ask(PUBLIC) == ("NOERROR", [ADDRESS])
    assert PUBLIC not in dns.host.check_output(f"journalctl -u {SERVICE} -o cat")


@pytest.mark.parametrize("server", [LINKED, VPN], ids=["public address", "address of the VPN"])
@pytest.mark.parametrize("options", ["", "+tcp"], ids=["udp", "tcp"])
def test_a_stranger_gets_no_answer(dns, server, options):
    """Without any firewall: the second address is one that the stranger can send to."""
    ping = f"ip netns exec {STRANGER} ping -c 1 -W 2 {server}"
    assert dns.host.run(ping).rc == 0
    for name in (PUBLIC, f"nas.{DOMAIN}"):
        assert dns.ask(name, server=server, caller=STRANGER, options=options) == ("", [])


def test_the_host_keeps_its_own_dns(dns, before):
    listening, resolver = before
    added = {address for address, _ in sockets(dns.host) - listening} - {f"{UPSTREAM}:53"}
    # The interface of the VPN may have a local IPv6 address too.
    assert {address for address in added if not address.startswith("[fe80:")} == {f"{VPN}:53"}
    assert listening <= sockets(dns.host)
    assert dns.host.check_output("readlink -f /etc/resolv.conf; cat /etc/resolv.conf") == resolver
    assert dns.host.run(f"getent hosts nas.{DOMAIN}").rc != 0
    assert not dns.host.package("dnsmasq").is_installed


def test_it_answers_again_after_the_vpn_restarts(dns):
    """The interface goes away with the VPN, and comes back."""
    dns.host.check_output(f"systemctl restart {shared.SERVICE}")
    assert dns.vpn.reaches(60)
    assert eventually(lambda: dns.ask(f"nas.{DOMAIN}")[1] == [address(dns, "phone")], 30)


def test_it_starts_again_when_it_dies(dns):
    dns.host.check_output(f"systemctl kill --signal=KILL {SERVICE}")
    assert eventually(lambda: dns.ask(f"nas.{DOMAIN}")[1] == [address(dns, "phone")], 30)


def test_it_does_not_run_as_root(dns):
    process = dns.show("MainPID")
    assert dns.host.check_output(f"ps -o user:32= -p {process}") == "goabonga-dns"
    status = dns.host.check_output(f"cat /proc/{process}/status")
    # Only CAP_NET_BIND_SERVICE.
    assert "CapEff:\t0000000000000400" in status
    assert int(dns.show("MemoryCurrent")) < 32 * 1024 * 1024
    print(f"memory: {dns.show('MemoryCurrent')}")


def test_a_published_name_hides_the_public_one(dns):
    """What the webhook writes, as its own account does: a name, and that it stays here."""
    # The next DNS server knows an IPv6 address for it, as the public DNS may for a public page.
    assert dns.ask(PAGE, "AAAA") == ("NOERROR", ["2001:db8::7"])
    process = dns.show("MainPID")

    def write(file, line):
        command = f"echo {line} > {FILES}/.new && mv {FILES}/.new {FILES}/{file}"
        dns.host.check_output(f"runuser -u goabonga-dns-webhook -- sh -c '{command}'")

    write("servers", f"server=/{PAGE}/")
    write("names/published", f"10.8.0.254 {PAGE}")
    assert eventually(lambda: dns.ask(PAGE) == ("NOERROR", ["10.8.0.254"]), 10)
    assert eventually(lambda: dns.ask(PAGE, "AAAA") == ("NOERROR", []), 10)
    assert dns.ask(PUBLIC) == ("NOERROR", [ADDRESS])
    write("servers", "")
    write("names/published", "")
    assert eventually(lambda: dns.ask(PAGE, "AAAA") == ("NOERROR", ["2001:db8::7"]), 10)
    assert dns.show("MainPID") == process


def test_the_webhook_waits_for_its_certificate(dns):
    """This host has no cluster: nothing listens, nothing fails, and the DNS answers."""
    assert all(dns.host.service(unit).is_enabled for unit in WATCHERS)
    dns.host.check_output(f"systemctl start {CERTIFICATE}")
    states = dns.host.check_output(f"systemctl show -P ActiveState {WEBHOOK} {CERTIFICATE}")
    assert states.split() == ["inactive", "inactive"]
    assert dns.host.run("ss -Hltn 'sport = :9853'").stdout == ""
