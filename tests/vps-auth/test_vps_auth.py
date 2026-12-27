# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of the accounts in the cluster: who reaches them, what they need to start, and what they may use.

They start as the first time in production: the owner makes the key while Flux waits, and gives a
mail server later. tests/gateway-vpn checks with a real device who reaches the gateway of the VPN.
"""

import importlib.util
import json
import os
import subprocess
import threading
import time
from pathlib import Path

import pytest
import yaml
from served import eventually

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
IMAGE = (
    "registry.k8s.io/e2e-test-images/agnhost:2.53"
    "@sha256:99c6b4bb4a1e1df3f0b3752168c89358794d02258ebebc26bf21c29399011a85"
)
KUBECTL = "/usr/local/bin/k3s kubectl"
NAME, CONSOLE, VPN = "auth.dev.goabonga.com", "auth.admin.dev.goabonga.com", "10.8.0.254"
GRAFANA = "grafana.dev.goabonga.com"
PAGE = "vps.test"
SECRETS = (
    ("share", "auth/auth", "monitoring/grafana", "grafana-client"),
    ("share", "auth/auth", "vps/api", "api-client"),
    ("share", "auth/auth", "vps/ssr", "ssr-client"),
    ("make", "vps/ssr", "session-keys"),
)
# scripts/accounts-email.py gives them, with email_settings.py.
SETTINGS = {
    "host": "smtp.example.invalid",
    "port": "587",
    "from": "accounts@example.invalid",
    "username": "sender",
    "password": "password of the test",
}
PASSWORD = "four words of the test"
# The image of the accounts has Python, and every namespace has the root.
BROWSER_POD = """
apiVersion: v1
kind: Pod
metadata: {{name: browser, namespace: default}}
spec:
  containers:
    - name: browser
      image: {image}
      command: [/usr/bin/python3, -c, "import time; time.sleep(86400)"]
      volumeMounts: [{{name: ca, mountPath: /ca}}]
  volumes: [{{name: ca, configMap: {{name: internal-ca}}}}]
"""
# What somebody could write by mistake: a way from the Internet.
MISTAKE = """
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata: {{name: mistake, namespace: {namespace}}}
spec:
  parentRefs: [{{{section}name: public, namespace: gateway}}]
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
# A person with a browser, whose computer knows the names of the VPN and trusts the root.
BROWSER = """
import html.parser, http.cookiejar, json, socket, ssl, sys, urllib.error, urllib.parse, urllib.request

found = socket.getaddrinfo
places = {{"{page}": "{public}"}}
socket.getaddrinfo = lambda name, *others, **more: found(places.get(name, "{vpn}"), *others, **more)


class Form(html.parser.HTMLParser):
    "The first form of a page: where it goes, and what it has already."

    def __init__(self, page):
        super().__init__()
        self.action, self.fields, self.over = None, {{}}, False
        self.feed(page)

    def handle_starttag(self, tag, attributes):
        attributes = dict(attributes)
        if tag == "form" and self.action is None:
            self.action = attributes["action"]
        elif tag == "input" and self.action and not self.over and attributes.get("name"):
            self.fields[attributes["name"]] = attributes.get("value") or ""

    def handle_endtag(self, tag):
        self.over = self.over or tag == "form"


context = ssl.create_default_context(cafile="/ca/ca.crt")
if "{checked}" == "no":
    # The certificate of the public names is self-signed here.
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
trusted = urllib.request.HTTPSHandler(context=context)
jar = http.cookiejar.CookieJar()
cookies = urllib.request.HTTPCookieProcessor(jar)
browser = urllib.request.build_opener(trusted, cookies, urllib.request.ProxyHandler({{}}))


def visit(address, fields=None):
    data = urllib.parse.urlencode(fields).encode() if fields else None
    # The accounts refuse a form without it.
    headers = {{"Origin": "/".join(address.split("/")[:3])}} if fields else {{"Sec-Fetch-Site": "same-origin"}}
    try:
        with browser.open(urllib.request.Request(address, data, headers), timeout=20) as answer:
            return answer.status, answer.url, answer.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.url, error.read().decode()


def send(page, **typed):
    form = Form(page[2])
    return visit(urllib.parse.urljoin(page[1], form.action), {{**form.fields, **typed}})


email, password, link = sys.argv[1:4]
if link != "-":
    opened = send(visit(link), password=password)
    assert opened[0] == 200, opened
"""
# In Grafana, which knows people by the accounts.
IN_GRAFANA = """
page = visit("https://{grafana}/login/generic_oauth")
assert page[0] == 200 and page[1].startswith("https://{name}/"), page
page = send(page, email=email, password=password)
status, _, orgs = visit("https://{grafana}/api/user/orgs")
print(json.dumps({{"at": page[1], "status": status, "roles": [one["role"] for one in json.loads(orgs)] if status == 200 else []}}))
"""
# On our page: the browser ends with a cookie that only names a session.
IN_THE_PAGE = """
page = visit("https://{page}/sign-in")
assert page[0] == 200 and page[1].startswith("https://{name}/"), page
page = send(page, email=email, password=password)
kept = {{cookie.name: cookie.value for cookie in jar if cookie.domain.startswith("{page}")}}
print(json.dumps({{"at": page[1], "status": page[0], "cookies": kept}}))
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

    def call(self, address, name=NAME, path="/", port=443, options=""):
        """What a pod of another namespace gets, and the status: 000 without an answer."""
        curl = f"curl -sk --max-time 5 -w '\\n%{{http_code}}' --resolve {name}:{port}:{address} {options}"
        said = self.host.run(f"{KUBECTL} -n default exec caller -- {curl} 'https://{name}:{port}{path}'").stdout
        page, _, status = said.rpartition("\n")
        return page, status

    def browse(self, email, link="-", steps=IN_GRAFANA, checked="yes"):
        """Signs in as a person does, to Grafana or to the page, and says where this led."""
        program = (BROWSER + steps).format(
            vpn=VPN, public=self.public(), grafana=GRAFANA, name=NAME, page=PAGE, checked=checked
        )
        command = f"{KUBECTL} -n default exec -i browser -- /usr/bin/python3 - {email} '{PASSWORD}' '{link}'"
        done = self.host.run(f"{command} <<'PYTHON'\n{program}\nPYTHON")
        assert done.rc == 0, done.stderr
        return json.loads(done.stdout)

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
        """Makes the key and the secrets of the applications once the pod waits for them, as who did not know."""
        phases = "get pods -l app.kubernetes.io/name=vps-auth -o jsonpath='{.items[*].status.phase}'"
        while not over.wait(5):
            if host.run(f"{KUBECTL} -n auth {phases}").stdout.strip() == "Pending":
                accounts.waited.append(host.run(f"{KUBECTL} -n auth get secret auth-keys").rc != 0)
                made = [accounts.make_key(), *(accounts.script("openbao.py", *secret) for secret in SECRETS)]
                if not any(run.returncode for run in made):
                    return

    thread = threading.Thread(target=owner)
    thread.start()
    try:
        with run_components("vps-auth", "openbao", "grafana", "alloy", "vps-api", "vps-ssr", seconds=1200):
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
            "-n monitoring logs deployment/grafana -c grafana --tail=60",
            "-n vps get pods,externalsecrets,secretstores -o wide",
            "-n vps logs deployment/ssr -c ssr --tail=60",
            "-n vps logs deployment/api -c api --tail=60",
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


def test_they_answer_on_the_internet_with_their_public_port_only(accounts):
    public = accounts.public()
    assert eventually(lambda: accounts.call(public, path="/jwks.json")[1] == "200", 60)
    # What the other two ports serve.
    for path in ("/introspect", "/metrics", "/health", "/ready", "/people", "/docs", "/openapi.json"):
        page, status = accounts.call(public, path=path)
        assert status == "404", path
        assert "Traceback" not in page and "vps_auth" not in page
    page = accounts.call(public, path="/sign-in", options="-D - -o /dev/null")[0].lower()
    assert "strict-transport-security: max-age=31536000" in page and "content-security-policy:" in page


def test_nobody_opens_an_account_from_the_internet(accounts):
    page = accounts.call(accounts.public(), path="/sign-up")[0]
    assert "by invitation" in page


@pytest.mark.parametrize("section", ["", "sectionName: https, ", "sectionName: https-auth, "])
@pytest.mark.parametrize(
    ("name", "namespace", "service", "port"),
    [(CONSOLE, "auth", "auth-console", 8002), (GRAFANA, "monitoring", "grafana", 3000)],
    ids=["console", "grafana"],
)
def test_no_route_leads_to_the_pages_of_the_vpn_from_the_internet(accounts, name, namespace, service, port, section):
    """Even a route that somebody writes for it."""
    public, kubectl = accounts.public(), accounts.cluster.kubectl
    assert accounts.call(public, name)[1] == "404"
    route = MISTAKE.format(name=name, namespace=namespace, service=service, port=port, section=section)
    accounts.host.check_output(f"{KUBECTL} apply -f - <<'YAML'\n{route}\nYAML")

    def seen():
        """The gateway looked at the route."""
        return json.loads(kubectl(f"-n {namespace} get httproute mistake -o json")).get("status", {}).get("parents")

    try:
        assert eventually(seen, 60)
        assert not eventually(lambda: accounts.call(public, name)[1] != "404", 10)
        assert accounts.call(public, path="/jwks.json")[1] == "200"
    finally:
        kubectl(f"-n {namespace} delete httproute mistake")


@pytest.mark.parametrize(("service", "port"), [("auth", 8000), ("auth-internal", 8001), ("auth-console", 8002)])
def test_a_pod_only_reaches_them_through_the_gateway(accounts, service, port):
    address = accounts.kubectl(f"get service {service} -o jsonpath='{{.spec.clusterIP}}'")
    assert accounts.call(address, f"{service}.auth.svc", "/health", port) == ("", "000")


def test_the_first_administrator_comes_by_a_command(accounts):
    said = accounts.admin("invite first@example.invalid --administrator")
    link = next(word for word in said.split() if "://" in word)
    assert link.startswith(f"https://{NAME}/")
    assert accounts.call(VPN, path=link.removeprefix(f"https://{NAME}"))[1] == "200"


@pytest.fixture(scope="module")
def browser(accounts):
    image = accounts.pods()[0]["spec"]["containers"][0]["image"]
    accounts.host.check_output(f"{KUBECTL} apply -f - <<'YAML'\n{BROWSER_POD.format(image=image)}\nYAML")
    accounts.cluster.kubectl("-n default wait --for=condition=Ready pod/browser --timeout=120s")


@pytest.fixture(scope="module")
def grafana(accounts, browser):
    """Grafana, which read the secret that it shares with the accounts, and a person with a browser."""
    kubectl = accounts.cluster.kubectl
    assert eventually(lambda: accounts.host.run(f"{KUBECTL} -n monitoring get secret grafana-accounts").rc == 0, 330)
    kubectl("-n monitoring rollout restart deployment/grafana")
    kubectl("-n monitoring rollout status deployment/grafana --timeout=180s")
    assert eventually(lambda: accounts.call(VPN, GRAFANA, "/api/health")[1] == "200", 60)


def test_nobody_enters_grafana_without_a_role(accounts, grafana):
    link = next(word for word in accounts.admin("invite person@example.invalid").split() if "://" in word)
    found = accounts.browse("person@example.invalid", link)
    assert found["at"].startswith(f"https://{GRAFANA}/login")
    assert (found["status"], found["roles"]) == (401, [])


@pytest.mark.parametrize(("role", "there"), [("admin", "Admin"), ("editor", "Editor"), ("viewer", "Viewer")])
def test_a_group_gives_the_role_of_grafana(accounts, grafana, role, there):
    """The groups are data: a first installation has none."""
    assert role not in accounts.admin("group list")
    accounts.admin(f"group create {role}-group")
    try:
        accounts.admin(f"group give {role}-group grafana {role}")
        accounts.admin(f"group add {role}-group person@example.invalid")
        found = accounts.browse("person@example.invalid")
        assert (found["status"], found["roles"]) == (200, [there]), found
    finally:
        accounts.admin(f"group delete {role}-group")


def test_the_local_administrator_enters_without_the_accounts(accounts, grafana):
    monitoring = f"{KUBECTL} -n monitoring exec deployment/grafana -c grafana --"
    password = accounts.host.check_output(f"{monitoring} cat /run/secrets/grafana/admin-password")
    accounts.kubectl("scale deployment/auth --replicas=0")
    try:
        assert eventually(lambda: not accounts.pods(), 60)
        user = f"--user 'admin:{password}'"
        curl = f"curl -sk --max-time 5 {user} --resolve {GRAFANA}:443:{VPN}"
        said = accounts.host.run(f"{KUBECTL} -n default exec caller -- {curl} https://{GRAFANA}/api/user").stdout
        assert json.loads(said)["login"] == "admin"
    finally:
        accounts.kubectl("scale deployment/auth --replicas=1")
        accounts.kubectl("rollout status deployment/auth --timeout=180s")
        assert eventually(accounts.answers, 60)


class Visitor:
    """Somebody who signed in to the page. Everything behind it runs as in an environment with the sign-in."""

    def __init__(self, accounts, email):
        self.accounts, self.email = accounts, email
        self.public = accounts.public()
        self.cookie = ""

    def sign_in(self, link="-"):
        found = self.accounts.browse(self.email, link, IN_THE_PAGE, checked="no")
        self.cookie = found["cookies"].get("__Host-vps-session", "")
        return found

    def ask(self, path="/api/me", options=""):
        ours = "-H 'Sec-Fetch-Site: same-origin' -H 'X-Vps-Page: 1'"
        cookie = f"-H 'Cookie: __Host-vps-session={self.cookie}'"
        page, status = self.accounts.call(self.public, PAGE, path, options=f"{ours} {cookie} {options}")
        return status, page

    def roles(self):
        status, page = self.ask()
        assert status == "200", (status, page)
        return json.loads(page)["roles"]

    def said(self):
        return self.accounts.cluster.kubectl("-n vps logs deployment/ssr -c ssr --tail=-1")


@pytest.fixture(scope="module")
def visitor(accounts, browser):
    visitor = Visitor(accounts, "visitor@example.invalid")
    # The secrets are copied every 5 minutes, and the kubelet gives them to the pods a little later.
    ready = "-H 'Sec-Fetch-Site: same-origin' -o /dev/null"
    assert eventually(lambda: accounts.call(visitor.public, PAGE, "/sign-in", options=ready)[1] == "303", 480)
    assert eventually(lambda: accounts.host.run(f"{KUBECTL} -n vps get secret api-accounts").rc == 0, 330)
    link = next(word for word in accounts.admin(f"invite {visitor.email}").split() if "://" in word)
    found = visitor.sign_in(link)
    assert (found["status"], found["at"]) == (200, f"https://{PAGE}/"), found
    # The kubelet may give its secret to the api after the one of the ssr.
    assert eventually(lambda: visitor.ask()[0] == "200", 180), visitor.ask()
    return visitor


def test_somebody_signs_in_to_the_page(visitor):
    """The ssr calls the accounts, the api and Redis, and the api asks the accounts who calls."""
    assert json.loads(visitor.ask()[1])["id"]
    assert visitor.roles() == []
    page = visitor.accounts.call(visitor.public, PAGE, "/api/me", options="-H 'Sec-Fetch-Site: same-origin' -H 'X-Vps-Page: 1'")
    assert page[1] == "401"


def test_the_role_of_a_group_counts_at_once_in_the_api(accounts, visitor):
    accounts.admin("group create api-group")
    try:
        accounts.admin("group give api-group vps-api admin")
        accounts.admin(f"group add api-group {visitor.email}")
        assert visitor.roles() == ["admin"]
    finally:
        accounts.admin("group delete api-group")
    assert visitor.roles() == []


def test_the_accounts_tell_the_ssr_that_a_session_is_over(accounts, visitor):
    """Through the sidecar that shows their certificate."""
    before = visitor.said().count("the accounts ended 1 sessions")
    accounts.admin(f"sign-out {visitor.email}")
    # Before anybody asks for the page: only the notice ends the session in Redis.
    assert eventually(lambda: visitor.said().count("the accounts ended 1 sessions") > before, 120), visitor.said()
    assert visitor.ask()[0] == "401"


def test_signing_out_of_the_page_ends_the_session(visitor):
    assert visitor.sign_in()["at"] == f"https://{PAGE}/"
    assert visitor.ask()[0] == "200"
    status, page = visitor.ask("/sign-out", f"-X POST -H 'Origin: https://{PAGE}'")
    assert status == "200", page
    assert json.loads(page)["next"].startswith(f"https://{NAME}/logout?")
    assert visitor.ask()[0] == "401"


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


def test_an_older_image_starts_with_newer_tables(accounts):
    """Flux goes back to it when an upgrade fails, and nothing undoes the migrations then."""
    revision = accounts.sql("select version_num from alembic_version")
    accounts.sql("update alembic_version set version_num = 'newer'")
    try:
        accounts.kubectl("rollout restart deployment/auth")
        accounts.kubectl("rollout status deployment/auth --timeout=180s")
        assert eventually(accounts.answers, 60)
        assert "newer than this image" in accounts.kubectl("logs deployment/auth -c migrations")
        assert accounts.sql("select version_num from alembic_version") == "newer"
    finally:
        accounts.sql(f"update alembic_version set version_num = '{revision}'")  # noqa: S608


def test_their_tables_go_back_before_they_start(accounts):
    """What scripts/database-back.py writes, with the published image, which has nothing to undo yet."""
    spec = importlib.util.spec_from_file_location("database_back", SCRIPTS / "database-back.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    image = accounts.pods()[0]["spec"]["initContainers"][0]["image"].rpartition(":")[2]
    revision = accounts.sql("select version_num from alembic_version")

    def go_back(running):
        (written,) = yaml.safe_load(script.PATCH.format(image=running, last=image, revision=revision))
        steps = json.dumps(yaml.safe_load(written["patch"])).replace("'", "'\\''")
        return accounts.host.run(f"{KUBECTL} -n auth patch deployment auth --type=json -p '{steps}'")

    assert go_back("another").rc != 0
    done = go_back(image)
    assert done.rc == 0, done.stderr
    try:
        accounts.kubectl("rollout status deployment/auth --timeout=180s")
        assert eventually(accounts.answers, 60)
        names = [status["name"] for status in accounts.pods()[0]["status"]["initContainerStatuses"]]
        assert names == ["tables-back", "migrations"]
        assert accounts.sql("select version_num from alembic_version") == revision
    finally:
        accounts.kubectl("rollout undo deployment/auth")
        accounts.kubectl("rollout status deployment/auth --timeout=180s")
