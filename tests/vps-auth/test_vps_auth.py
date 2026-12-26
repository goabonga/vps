# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of the accounts in the cluster: who reaches them, what they need to start, and what they may use.

They start as the first time in production: the owner makes the key while Flux waits, and gives a
mail server later. tests/gateway-vpn checks with a real device who reaches the gateway of the VPN.
"""

import json
import os
import subprocess
import threading
import time
from pathlib import Path

import pytest
from served import eventually

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
IMAGE = (
    "registry.k8s.io/e2e-test-images/agnhost:2.53"
    "@sha256:99c6b4bb4a1e1df3f0b3752168c89358794d02258ebebc26bf21c29399011a85"
)
KUBECTL = "/usr/local/bin/k3s kubectl"
NAME, CONSOLE, VPN = "auth.dev.goabonga.com", "auth.admin.dev.goabonga.com", "10.8.0.254"
# scripts/accounts-email.py gives them, with email_settings.py.
SETTINGS = {
    "host": "smtp.example.invalid",
    "port": "587",
    "from": "accounts@example.invalid",
    "username": "sender",
    "password": "password of the test",
}
# What somebody could write by mistake: a way from the Internet.
MISTAKE = """
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata: {{name: mistake-{service}, namespace: auth}}
spec:
  parentRefs: [{{name: public, namespace: gateway}}]
  hostnames: [{name}]
  rules: [{{backendRefs: [{{name: {service}, port: {port}}}]}}]
"""
# Out of the cluster, on addresses for documentation: a program that takes every connection.
NETWORK, LINK, ROUTER, OUTSIDE = "authtest", "authtest0", "198.51.100.9", "198.51.100.10"
LISTEN = """
import selectors, socket
found = selectors.DefaultSelector()
for port in (25, 443, 465, 587):
    found.register(socket.create_server(("", port)), selectors.EVENT_READ)
while True:
    for key, _ in found.select():
        key.fileobj.accept()[0].close()
"""
CONNECT = """
import socket, sys
for port in (25, 443, 465, 587):
    try:
        socket.create_connection((sys.argv[1], port), timeout=4).close()
        print(port)
    except OSError:
        pass
"""
# Opens a database with the certificate and the user of the accounts.
OPEN = """
import os, sys
from sqlalchemy import text
from vps_auth.service import connect
address = os.environ["DATABASE_URL"].rsplit("/", 1)[0] + "/" + sys.argv[1]
with connect({**os.environ, "DATABASE_URL": address}, 1)() as session:
    print(session.execute(text("select current_user || ' in ' || current_database()")).scalar())
"""
READ_SETTINGS = """
import dataclasses, json, pathlib
from vps_auth.mail import MailServer
read = MailServer.read(pathlib.Path("/smtp"))
print(json.dumps(read and dataclasses.asdict(read)))
"""


class Accounts:
    def __init__(self, cluster, shell):
        self.cluster = cluster
        self.host = cluster.host
        self.environment = {**os.environ, "KUBECTL": f"{shell} {KUBECTL}"}
        self.waited = []

    def kubectl(self, command):
        return self.cluster.kubectl(f"-n auth {command}")

    def script(self, name, *arguments, content=None):
        """Runs a script of the owner."""
        command = [SCRIPTS / name, *arguments]
        run = subprocess.run(command, env=self.environment, input=content, capture_output=True, text=True, check=False)
        print(run.stdout + run.stderr)
        return run

    def make_key(self):
        return self.script("openbao.py", "make", "auth/auth", "encryption-keys")

    def public(self):
        """The address of the server, where the public gateway answers."""
        addresses = self.cluster.get("nodes")[0]["status"]["addresses"]
        return next(item["address"] for item in addresses if item["type"] == "InternalIP")

    def call(self, address, name=NAME, path="/", port=443):
        """What a pod of another namespace gets, and the status: 000 without an answer."""
        curl = f"curl -sk --max-time 5 -w '\\n%{{http_code}}' --resolve {name}:{port}:{address}"
        said = self.host.run(f"{KUBECTL} -n default exec caller -- {curl} 'https://{name}:{port}{path}'").stdout
        page, _, status = said.rpartition("\n")
        return page, status

    def answers(self):
        return self.call(VPN, path="/jwks.json")[1] == "200"

    def python(self, code, *arguments):
        """Runs a program in the container of the accounts, with what it may use."""
        command = f"{KUBECTL} -n auth exec -i deployment/auth -c auth -- /usr/bin/python3 - {' '.join(arguments)}"
        return self.host.run(f"{command} <<'PYTHON'\n{code}\nPYTHON")

    def admin(self, command):
        return self.kubectl(f"exec deployment/auth -c auth -- /usr/bin/python3 -m vps_auth.admin {command}")

    def sql(self, query, database="auth"):
        """Asks PostgreSQL as its superuser, from inside of the pod."""
        psql = f"exec -i postgresql-1 -c postgres -- psql -X -A -t {database}"
        return self.host.check_output(f"{KUBECTL} -n postgresql {psql} <<'SQL'\n{query}\nSQL").strip()

    def pods(self):
        return self.cluster.get("-n auth pods -l app.kubernetes.io/name=vps-auth")

    def life(self):
        """Changes when the pod is replaced, or a container restarted."""
        (pod,) = self.pods()
        return pod["metadata"]["uid"], [status["restartCount"] for status in pod["status"]["containerStatuses"]]

    def served(self):
        """The serial number of the certificate that the pod serves."""
        address = self.pods()[0]["status"]["podIP"]
        shown = f"openssl s_client -connect {address}:8443 -servername auth.auth.svc < /dev/null 2>/dev/null"
        return self.host.run(f"{shown} | openssl x509 -noout -serial").stdout.strip()

    def measure(self, expression):
        """What Prometheus answers, asked from its pod."""
        tool = "/bin/promtool query instant --format=json --http.config.file=/etc/prometheus/probe.yaml"
        said = self.host.run(f"{KUBECTL} -n monitoring exec prometheus-0 -- {tool} https://localhost:9090 '{expression}'")
        return [float(item["value"][1]) for item in json.loads(said.stdout or "[]")]


@pytest.fixture(scope="module")
def accounts(cluster, shell, run_components, tmp_path_factory):
    accounts = Accounts(cluster, shell)
    host = cluster.host
    keys = tmp_path_factory.mktemp("openbao")
    assert accounts.script("openbao.py", "init", "development", "--directory", keys).returncode == 0
    over = threading.Event()

    def owner():
        """Makes the key once the pod waits for it, as who did not know."""
        phases = "get pods -l app.kubernetes.io/name=vps-auth -o jsonpath='{.items[*].status.phase}'"
        while not over.wait(5):
            if host.run(f"{KUBECTL} -n auth {phases}").stdout.strip() == "Pending":
                accounts.waited.append(host.run(f"{KUBECTL} -n auth get secret auth-keys").rc != 0)
                if accounts.make_key().returncode == 0:
                    return

    thread = threading.Thread(target=owner)
    thread.start()
    try:
        with run_components("vps-auth", "openbao", "alloy", seconds=1200):
            cluster.kubectl(f"-n default run caller --image={IMAGE} --command -- sleep 86400")
            cluster.kubectl("-n default wait --for=condition=Ready pod/caller --timeout=120s")
            assert eventually(accounts.answers, 120), accounts.call(VPN, path="/jwks.json")
            yield accounts
    finally:
        over.set()
        thread.join()
        # Shown by pytest when a test fails.
        for command in (
            "-n auth get pods,certificates,externalsecrets,httproutes -o wide",
            "-n auth describe pods",
            "-n auth logs deployment/auth --all-containers --tail=60",
            "-n auth top pods --containers",
            "-n postgresql get databases -o yaml",
        ):
            print(host.run(f"{KUBECTL} {command}").stdout[-6000:])


def test_they_wait_for_their_key_then_start_by_themselves(accounts):
    assert accounts.waited[0]
    assert set(accounts.cluster.states().values()) == {"ready"}


def test_their_key_is_never_replaced(accounts):
    """What it encrypted would be lost."""
    run = accounts.make_key()
    assert run.returncode == 0
    assert "it is kept" in run.stdout
    login = "export BAO_TOKEN=$(bao login -method=cert -token-only name=admin)"
    version = "bao kv metadata get -format=json kv/auth/auth/encryption-keys"
    said = accounts.cluster.kubectl(f"-n openbao exec openbao-0 -c configure -- sh -c '{login}; {version}'")
    assert json.loads(said)["data"]["current_version"] == 1


def test_the_issuer_is_the_name_that_never_changes(accounts):
    page, status = accounts.call(VPN, path="/.well-known/openid-configuration")
    assert status == "200"
    found = json.loads(page)
    assert found["issuer"] == f"https://{NAME}"
    assert found["authorization_endpoint"].startswith(f"https://{NAME}/")


def test_the_console_only_answers_to_its_name(accounts):
    # It sends who has no session to the sign-in.
    assert accounts.call(VPN, CONSOLE)[1] in ("302", "303", "307")
    assert accounts.call(VPN, CONSOLE, "/.well-known/openid-configuration")[1] == "404"
    assert accounts.call(VPN, NAME, "/people")[1] == "404"


@pytest.mark.parametrize(("name", "service", "port"), [(NAME, "auth", 8000), (CONSOLE, "auth-console", 8002)])
def test_no_route_leads_to_them_from_the_internet(accounts, name, service, port):
    """Even a route that somebody writes for it."""
    public = accounts.public()
    assert accounts.call(public, name)[1] == "404"
    route = MISTAKE.format(name=name, service=service, port=port)
    accounts.host.check_output(f"{KUBECTL} apply -f - <<'YAML'\n{route}\nYAML")

    def reasons():
        found = json.loads(accounts.kubectl(f"get httproute mistake-{service} -o json"))
        parents = found.get("status", {}).get("parents", [])
        return {c["reason"] for parent in parents for c in parent["conditions"] if c["type"] == "Accepted"}

    try:
        assert eventually(reasons, 60) == {"NotAllowedByListeners"}
        assert accounts.call(public, name)[1] == "404"
        assert accounts.answers()
    finally:
        accounts.kubectl(f"delete httproute mistake-{service}")


@pytest.mark.parametrize(("service", "port"), [("auth", 8000), ("auth-internal", 8001), ("auth-console", 8002)])
def test_a_pod_only_reaches_them_through_the_gateway(accounts, service, port):
    address = accounts.kubectl(f"get service {service} -o jsonpath='{{.spec.clusterIP}}'")
    assert accounts.call(address, f"{service}.auth.svc", "/health", port) == ("", "000")


def test_the_first_administrator_comes_by_a_command(accounts):
    said = accounts.admin("invite first@example.invalid --administrator")
    link = next(word for word in said.split() if "://" in word)
    assert link.startswith(f"https://{NAME}/")
    assert accounts.call(VPN, path=link.removeprefix(f"https://{NAME}"))[1] == "200"


def test_they_only_open_their_own_database(accounts):
    assert accounts.python(OPEN, "auth").stdout.strip() == "auth in auth"
    for other in ("vps", "postgres"):
        run = accounts.python(OPEN, other)
        assert run.rc != 0
        assert "pg_hba.conf rejects" in run.stderr, run.stderr
    assert accounts.sql("select pg_get_userbyid(datdba) from pg_database where datname = 'auth'") == "auth"


def test_the_connections_have_room_for_everybody(accounts):
    """The worst case, two pods of the api at the same time included, leaves alone what is reserved."""
    limits = dict(line.split("|") for line in accounts.sql("select rolname, rolconnlimit from pg_roles").splitlines())
    usable = accounts.sql(
        "select current_setting('max_connections')::int - current_setting('superuser_reserved_connections')::int"
        " - current_setting('reserved_connections')::int"
    )
    pods_of_the_api, migrations = 2 * 5, 1
    assert pods_of_the_api + migrations + int(limits["backup"]) + int(limits["auth"]) <= int(usable)
    paths = " ".join(f"https://{NAME}/sign-in?n={n}" for n in range(30))
    curl = f"curl -sk --max-time 5 --parallel -o /dev/null --resolve {NAME}:443:{VPN}"
    accounts.host.run(f"{KUBECTL} -n default exec caller -- {curl} {paths}")
    assert 1 <= int(accounts.sql("select count(*) from pg_stat_activity where usename = 'auth'")) <= 6


def test_alloy_reads_their_measures(accounts):
    assert eventually(lambda: accounts.measure('up{job="auth-internal"}') == [1.0], 240)
    assert eventually(lambda: accounts.measure('vps_auth_free_places{line="known"}'), 120)


def test_they_run_without_emails_until_a_server_is_given(accounts):
    assert accounts.host.run(f"{KUBECTL} -n auth get secret auth-email").rc != 0
    assert accounts.python(READ_SETTINGS).stdout.strip() == "null"
    run = accounts.script("accounts-email.py", "set", content=json.dumps(SETTINGS))
    assert run.returncode == 0
    for name in ("host", "from", "password"):
        assert SETTINGS[name] not in run.stdout + run.stderr
    read = json.loads(accounts.python(READ_SETTINGS).stdout)
    assert (read["host"], read["port"], read["sender"]) == (SETTINGS["host"], 587, SETTINGS["from"])
    assert (read["username"], read["password"]) == (SETTINGS["username"], SETTINGS["password"])
    assert eventually(accounts.answers, 120)


def test_only_the_ports_of_the_emails_leave_the_cluster(accounts):
    host, program = accounts.host, f"/root/{NETWORK}.py"
    host.check_output(f"cat > {program} <<'PYTHON'\n{LISTEN}\nPYTHON")
    try:
        host.check_output(
            f"ip netns add {NETWORK} && ip link add {LINK} type veth peer name eth0 netns {NETWORK}"
            f" && ip addr add {ROUTER}/30 dev {LINK} && ip link set {LINK} up"
            f" && ip -n {NETWORK} addr add {OUTSIDE}/30 dev eth0 && ip -n {NETWORK} link set eth0 up"
            f" && ip -n {NETWORK} route add default via {ROUTER}"
        )
        host.check_output(
            f"systemd-run --quiet --collect --unit={NETWORK} -p NetworkNamespacePath=/run/netns/{NETWORK} python3 {program}"
        )
        assert eventually(lambda: host.run(f"nc -z -w 2 {OUTSIDE} 443").rc == 0, 30)
        assert accounts.python(CONNECT, OUTSIDE).stdout.split() == ["465", "587"]
    finally:
        host.run(f"systemctl stop {NETWORK}; ip link del {LINK}; ip netns del {NETWORK}; rm {program}")


def test_a_renewed_certificate_needs_no_restart(accounts):
    life, before = accounts.life(), accounts.served()
    assert before
    # Without its secret, cert-manager asks for another certificate.
    accounts.kubectl("delete secret auth-tls")
    assert eventually(lambda: accounts.served() not in ("", before), 240)
    assert accounts.answers()
    # A new connection to PostgreSQL shows the new one.
    assert accounts.python(OPEN, "auth").stdout.strip() == "auth in auth"
    assert accounts.life() == life


def test_an_update_never_runs_two_pods(accounts):
    """Two would hold twice the connections."""
    before = accounts.pods()[0]["metadata"]["uid"]
    accounts.kubectl("rollout restart deployment/auth")
    most, end = 0, time.monotonic() + 180
    while time.monotonic() < end:
        # One that is over stays in the list for a moment, without a connection.
        pods = [pod for pod in accounts.pods() if pod["status"]["phase"] in ("Pending", "Running")]
        most = max(most, len(pods))
        if pods and pods[0]["metadata"]["uid"] != before:
            break
        time.sleep(1)
    assert most == 1
    accounts.kubectl("rollout status deployment/auth --timeout=180s")
    assert eventually(accounts.answers, 60)
