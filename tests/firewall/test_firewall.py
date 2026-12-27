# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the firewall role: real connections from a network that is not the host.

The outside is a network namespace, linked to the host by a veth pair.
"""

import time

import pytest

TABLE = "inet goabonga_vps"
FILE = "/etc/goabonga-vps-firewall.nft"
SERVICE = "goabonga-vps-firewall.service"
UNIT = f"/etc/systemd/system/{SERVICE}"
ROLLBACK = "goabonga-vps-firewall-rollback.timer"
WORK = "/root/goabonga-vps-firewall-test"
OUTSIDE = "fwtest"
LINK = "veth-fwtest"
HOST = {4: "10.201.251.1", 6: "fd00:201:251::1"}
PEER = {4: "10.201.251.2", 6: "fd00:201:251::2"}
# Other callers of the same outside. The last one shares the /64 network of the first.
OTHER_HOST = {4: "10.201.252.1/30", 6: "fd00:201:252::1/64"}
OTHER = {4: "10.201.252.2", 6: "fd00:201:252::2"}
NEIGHBOUR = "fd00:201:251::3"
OPEN, CLOSED = 18081, 18082

# Answers on every address, over TCP and UDP.
SERVER = """
import socketserver, sys, threading, socket
class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    address_family = socket.AF_INET6
    allow_reuse_address = True
    request_queue_size = 4096
class Datagrams(socketserver.UDPServer):
    address_family = socket.AF_INET6
class Tcp(socketserver.BaseRequestHandler):
    def handle(self): self.request.sendall(b"ok")
class Udp(socketserver.BaseRequestHandler):
    def handle(self): self.request[1].sendto(b"ok", self.client_address)
for port in map(int, sys.argv[1:]):
    for server in (Server(("::", port), Tcp), Datagrams(("::", port), Udp)):
        threading.Thread(target=server.serve_forever).start()
"""
CLIENT = """
import socket, sys
kind, address, port = sys.argv[1], sys.argv[2], int(sys.argv[3])
family = socket.AF_INET6 if ":" in address else socket.AF_INET
with socket.socket(family, socket.SOCK_STREAM if kind == "tcp" else socket.SOCK_DGRAM) as s:
    s.settimeout(2)
    s.connect((address, port))
    if kind == "udp": s.send(b"hello")
    sys.exit(s.recv(2) != b"ok")
"""
# An nft that tells how many addresses a set holds, as the recent ones do, whatever the one of the host.
RECENT_NFT = f"""#!/bin/sh
shown=$({WORK}/nft "$@") || exit
[ -n "$shown" ] || exit 0
if {WORK}/nft list set {TABLE} callers4 2> /dev/null | grep -q elements; then
  shown=$(printf '%s' "$shown" | sed 's/^\\(.*size [0-9]*\\)$/\\1\\t# count 1/')
fi
printf '%s\\n' "$shown"
"""
# Asks for many connections at once, and prints how many were made before anyone tries again.
CROWD = """
import resource, select, socket, sys, time
source, address, port, wanted = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
resource.setrlimit(resource.RLIMIT_NOFILE, (wanted + 100, wanted + 100))
family = socket.AF_INET6 if ":" in address else socket.AF_INET
poll, left, made = select.poll(), {}, 0
for _ in range(wanted):
    s = socket.socket(family, socket.SOCK_STREAM)
    s.setblocking(False)
    s.bind((source, 0))
    s.connect_ex((address, port))
    left[s.fileno()] = s
    poll.register(s, select.POLLOUT)
end = time.monotonic() + 0.8
while left and time.monotonic() < end:
    for number, _ in poll.poll(50):
        poll.unregister(number)
        made += left.pop(number).getsockopt(socket.SOL_SOCKET, socket.SO_ERROR) == 0
print(made)
"""


class Firewall:
    def __init__(self, host):
        self.host = host

    @property
    def rules(self):
        """The rules of the host, empty without the table."""
        return self.host.run(f"nft --stateless --terse list table {TABLE}").stdout

    def reset(self):
        self.host.run(f"systemctl stop {ROLLBACK}; systemctl disable --now {SERVICE}; nft delete table {TABLE}")
        self.host.check_output(f"rm -f {FILE} {UNIT} && systemctl daemon-reload")

    def answers(self, port, kind="tcp", version=4):
        """Whether the host answers to the outside."""
        return self.connects(f"ip netns exec {OUTSIDE}", HOST[version], port, kind)

    def connects(self, where, address, port, kind="tcp"):
        return self.host.run(f"{where} python3 {WORK}/client.py {kind} {address} {port}").rc == 0

    def crowd(self, wanted, source=None, version=4, port=OPEN):
        """How many of the connections that one address asks for at once are made."""
        where = f"ip netns exec {OUTSIDE} python3 {WORK}/crowd.py"
        return int(self.host.check_output(f"{where} {source or PEER[version]} {HOST[version]} {port} {wanted}"))

    def forwarded_packets_dropped(self):
        chain = self.host.check_output(f"nft list chain {TABLE} forward")
        return int(chain.split("counter packets ")[1].split()[0])

    def assert_untouched(self):
        assert self.rules == ""
        assert not self.host.file(FILE).exists
        assert not self.host.file(UNIT).exists

    def assert_no_rollback_left(self):
        assert self.host.run(f"systemctl is-active {ROLLBACK}").stdout.strip() == "inactive"
        assert not self.host.file("/run/goabonga-vps-firewall").exists


@pytest.fixture(scope="module")
def machine(host):
    """The host, which gets back what it had at the end."""
    before = [path for path in (FILE, UNIT) if host.file(path).exists]
    host.check_output(f"mkdir -m 700 {WORK}")
    if before:
        host.check_output(f"tar -C / -cpf {WORK}/before.tar {' '.join(before)}")
    for name, content in (("server", SERVER), ("client", CLIENT), ("crowd", CROWD)):
        host.check_output(f"cat > {WORK}/{name}.py <<'PYTHON'\n{content}\nPYTHON")
    host.check_output(
        f"ip netns add {OUTSIDE} && ip link add {LINK} type veth peer name eth0 netns {OUTSIDE}"
        f" && ip addr add {HOST[4]}/30 dev {LINK} && ip addr add {HOST[6]}/64 dev {LINK} nodad"
        f" && ip link set {LINK} up && ip -n {OUTSIDE} link set lo up"
        f" && ip -n {OUTSIDE} addr add {PEER[4]}/30 dev eth0 && ip -n {OUTSIDE} addr add {PEER[6]}/64 dev eth0 nodad"
        f" && ip addr add {OTHER_HOST[4]} dev {LINK} && ip addr add {OTHER_HOST[6]} dev {LINK} nodad"
        f" && ip -n {OUTSIDE} addr add {OTHER[4]}/30 dev eth0 && ip -n {OUTSIDE} addr add {OTHER[6]}/64 dev eth0 nodad"
        f" && ip -n {OUTSIDE} link set eth0 up && ip -n {OUTSIDE} route add default via {HOST[4]}"
    )
    run = "systemd-run --quiet --collect"
    host.check_output(f"{run} --unit=fwtest-host python3 {WORK}/server.py {OPEN} {CLOSED}")
    host.check_output(
        f"{run} --unit=fwtest-outside --property=NetworkNamespacePath=/run/netns/{OUTSIDE}"
        f" python3 {WORK}/server.py {CLOSED}"
    )
    yield host
    Firewall(host).reset()
    host.run(f"systemctl stop fwtest-host fwtest-outside; ip netns del {OUTSIDE}; ip link del {LINK}")
    if before:
        host.check_output(f"tar -C / -xpf {WORK}/before.tar && systemctl daemon-reload")
        host.check_output(f"systemctl enable --now {SERVICE}")
    host.check_output(f"rm -r {WORK}")


@pytest.fixture
def firewall(machine):
    firewall = Firewall(machine)
    firewall.reset()
    deadline = time.monotonic() + 10
    while not firewall.answers(CLOSED) and time.monotonic() < deadline:
        time.sleep(0.5)
    assert firewall.answers(CLOSED), "the test itself does not work"
    return firewall


@pytest.fixture
def apply(run_role):
    def run(check=False, unreachable=False, **options):
        variables = {
            "firewall_enabled": True,
            "firewall_tcp_ports": [22, OPEN],
            "firewall_udp_ports": [OPEN],
            "firewall_rollback_delay": 60,
            **options,
        }
        return run_role("firewall", variables, check=check, unreachable=unreachable)

    return run


def reachable(firewall):
    try:
        return firewall.host.run("true").succeeded
    except RuntimeError:
        # How testinfra reports a connection that is refused.
        return False


def test_does_nothing_unless_enabled(firewall, apply):
    run = apply(firewall_enabled=False)
    assert not run.failed
    assert run.changed == 0
    firewall.assert_untouched()


def test_check_mode_announces_the_change_and_makes_none(firewall, apply):
    run = apply(check=True)
    assert not run.failed
    assert run.changed > 0
    firewall.assert_untouched()


def test_closes_every_port_but_the_given_ones(firewall, apply):
    assert not apply().failed
    for kind in ("tcp", "udp"):
        for version in (4, 6):
            assert firewall.answers(OPEN, kind, version), (kind, version)
            assert not firewall.answers(CLOSED, kind, version), (kind, version)
    # The host itself is not limited, nor what it asks to others.
    assert firewall.connects("", "127.0.0.1", CLOSED)
    assert firewall.connects("", "::1", CLOSED)
    for version in (4, 6):
        assert firewall.connects("", PEER[version], CLOSED), version
        assert firewall.connects("", PEER[version], CLOSED, "udp"), version
        assert firewall.host.run(f"ip netns exec {OUTSIDE} ping -c 1 -W 2 {HOST[version]}").rc == 0
    firewall.assert_no_rollback_left()


def test_changes_nothing_the_second_time(firewall, apply):
    assert not apply().failed
    before = firewall.rules
    run = apply()
    assert not run.failed
    assert run.changed == 0
    assert firewall.rules == before


def test_replaces_the_rules_when_a_port_changes(firewall, apply):
    assert not apply().failed
    assert not apply(firewall_tcp_ports=[22, CLOSED]).failed
    assert firewall.answers(CLOSED)
    assert not firewall.answers(OPEN)


def test_does_not_filter_a_trusted_interface(firewall, apply):
    assert not apply(firewall_trusted_interfaces=["veth-fw*", "not-there-yet"]).failed
    assert firewall.answers(CLOSED)
    assert firewall.answers(CLOSED, "udp", 6)


@pytest.mark.parametrize(("trusted", "dropped"), [([], True), ([LINK], False)], ids=["other", "trusted"])
def test_routes_only_what_comes_from_a_trusted_interface(firewall, apply, trusted, dropped):
    host = firewall.host
    forwarding = host.check_output("sysctl -n net.ipv4.ip_forward")
    assert not apply(firewall_trusted_interfaces=trusted).failed
    host.check_output("sysctl -q net.ipv4.ip_forward=1")
    try:
        # An address that nobody has: only what the firewall does with it matters.
        firewall.connects(f"ip netns exec {OUTSIDE}", "192.0.2.1", 80)
        assert (firewall.forwarded_packets_dropped() > 0) == dropped
    finally:
        host.check_output(f"sysctl -q net.ipv4.ip_forward={forwarding}")


def test_limits_nobody_by_default(firewall, apply):
    assert not apply().failed
    assert firewall.crowd(600) == 600


def test_the_default_limit_stops_a_crowd_from_one_address(firewall, apply):
    assert not apply(firewall_limited_tcp_ports=[OPEN]).failed
    made = firewall.crowd(600)
    assert 300 <= made <= 320, made


@pytest.mark.parametrize("version", [4, 6])
def test_limits_one_address_and_not_the_others(firewall, apply, version):
    limits = {"firewall_limit_rate": 1, "firewall_limit_burst": 10}
    assert not apply(firewall_limited_tcp_ports=[OPEN], firewall_tcp_ports=[22, OPEN, CLOSED], **limits).failed
    assert 10 <= firewall.crowd(40, version=version) <= 12
    # The other callers, the other ports and what the host asks are as before.
    assert firewall.crowd(10, source=OTHER[version], version=version) == 10
    assert firewall.crowd(40, version=version, port=CLOSED) == 40
    assert firewall.connects("", HOST[version], OPEN)
    if version == 6:
        firewall.host.check_output(f"ip -n {OUTSIDE} addr add {NEIGHBOUR}/64 dev eth0 nodad")
        try:
            assert firewall.crowd(10, source=NEIGHBOUR, version=6) <= 2, "an address has a whole /64 network"
        finally:
            firewall.host.check_output(f"ip -n {OUTSIDE} addr del {NEIGHBOUR}/64 dev eth0")
    # The address is let in again by itself.
    time.sleep(5)
    assert 3 <= firewall.crowd(40, version=version) <= 10


def test_does_not_limit_a_trusted_interface(firewall, apply):
    limits = {"firewall_limit_rate": 1, "firewall_limit_burst": 10}
    assert not apply(firewall_limited_tcp_ports=[OPEN], firewall_trusted_interfaces=[LINK], **limits).failed
    assert firewall.crowd(40) == 40


def test_the_addresses_that_are_followed_are_not_a_change(firewall, apply):
    assert not apply(firewall_limited_tcp_ports=[OPEN]).failed
    before = firewall.rules
    assert firewall.crowd(5) == 5
    assert PEER[4] in firewall.host.check_output(f"nft list set {TABLE} callers4")
    run = apply(firewall_limited_tcp_ports=[OPEN])
    assert not run.failed
    assert run.changed == 0
    assert firewall.rules == before


def test_the_number_of_these_addresses_is_not_a_change(firewall, apply):
    host = firewall.host
    assert not apply(firewall_limited_tcp_ports=[OPEN]).failed
    host.check_output(f"cp /usr/sbin/nft {WORK}/nft && cat > {WORK}/recent <<'NFT'\n{RECENT_NFT}\nNFT")
    host.check_output(f"chmod 755 {WORK}/recent && mount --bind {WORK}/recent /usr/sbin/nft")
    try:
        assert firewall.crowd(5) == 5
        assert "# count " in firewall.rules, "the test itself does not work"
        run = apply(firewall_limited_tcp_ports=[OPEN])
    finally:
        host.check_output("umount /usr/sbin/nft")
    assert not run.failed
    assert run.changed == 0


def test_removes_the_limit(firewall, apply):
    assert not apply().failed
    before = firewall.rules
    assert not apply(firewall_limited_tcp_ports=[OPEN]).failed
    assert not apply().failed
    assert firewall.rules == before
    assert firewall.crowd(600) == 600


def test_puts_the_rules_back_when_another_program_removed_them(firewall, apply):
    assert not apply().failed
    before = firewall.rules
    firewall.host.check_output(f"nft delete table {TABLE}")
    assert apply(check=True).changed == 1
    run = apply()
    assert not run.failed
    assert run.changed == 1
    assert firewall.rules == before


def test_the_service_loads_the_rules_at_boot(firewall, apply):
    assert not apply().failed
    before = firewall.rules
    service = firewall.host.service(SERVICE)
    assert service.is_enabled
    firewall.host.check_output(f"nft delete table {TABLE}")
    firewall.host.check_output(f"systemctl restart {SERVICE}")
    assert firewall.rules == before


def test_leaves_the_tables_of_other_programs(firewall, apply):
    firewall.host.check_output("nft add table inet fwtest_other")
    try:
        assert not apply().failed
        assert firewall.host.run("nft list table inet fwtest_other").rc == 0
    finally:
        firewall.host.check_output("nft delete table inet fwtest_other")


def test_the_host_recovers_by_itself_when_ansible_is_locked_out(firewall, apply, target):
    if target == "runner":
        pytest.skip("the runner is not reached through SSH")
    assert not apply().failed
    before, kept = firewall.rules, firewall.host.file(FILE).content_string
    assert apply(firewall_tcp_ports=[OPEN], unreachable=True).failed
    assert not reachable(firewall), "the rules do not lock out"
    deadline = time.monotonic() + 90
    while not reachable(firewall) and time.monotonic() < deadline:
        time.sleep(3)
    assert reachable(firewall), "the host did not put the previous rules back"
    assert firewall.rules == before
    assert firewall.host.file(FILE).content_string == kept, "a reboot would lock out"
    assert not apply().failed


def test_waits_for_the_rollback_of_a_previous_run(firewall, apply):
    assert not apply().failed
    before = firewall.rules
    # What a run that lost its connection leaves: the rules, and the timer that removes them.
    firewall.host.check_output(
        f"systemd-run --unit={ROLLBACK.removesuffix('.timer')} --on-active=20 --timer-property=AccuracySec=1s"
        f" /usr/sbin/nft delete table {TABLE}"
    )
    assert not apply().failed
    firewall.assert_no_rollback_left()
    assert firewall.rules == before


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"firewall_tcp_ports": [22, 70000]}, "A port is a number from 1 to 65535"),
        ({"firewall_udp_ports": [0]}, "A port is a number from 1 to 65535"),
        ({"firewall_limited_tcp_ports": [22]}, "Only an open port other than the one of SSH"),
        ({"firewall_limited_tcp_ports": [CLOSED]}, "Only an open port other than the one of SSH"),
        ({"firewall_limit_rate": 0}, "The limit needs a rate of 1 or more"),
        ({"firewall_limit_rate": 20, "firewall_limit_burst": 10}, "a burst that is not below the rate"),
        ({"firewall_limit_callers": 0}, "from 1 to 65536 callers"),
        ({"firewall_trusted_interfaces": ["*"]}, "Not the name of an interface"),
        ({"firewall_trusted_interfaces": ['tun0" accept\n#']}, "Not the name of an interface"),
    ],
    ids=["tcp", "udp", "ssh", "closed", "rate", "burst", "callers", "every interface", "two lines"],
)
def test_refuses_an_invalid_variable_before_any_change(firewall, apply, options, message):
    run = apply(**options)
    assert run.failed
    assert run.changed == 0
    assert run.says(message)
    firewall.assert_untouched()
