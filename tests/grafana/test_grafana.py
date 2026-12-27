# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the grafana component, which asks Prometheus and Loki with its certificate."""

import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import quote

import pytest
from served import eventually

ROOT = Path(__file__).resolve().parents[2]
COMPONENT = ROOT / "kubernetes" / "components" / "grafana"
ALLOY = ROOT / "kubernetes" / "components" / "alloy" / "files" / "config.alloy"
# cert-manager only serves this count after its first error, which a cluster in order never has.
AFTER_AN_ERROR = {"certmanager_controller_sync_error_count"}
# The directory of a dashboard is its folder in Grafana. The ones of "home" are above the folders.
DASHBOARDS = [(path.parent.name, json.loads(path.read_text())) for path in sorted(COMPONENT.rglob("*.json"))]
FORWARD = "goabonga-vps-grafana-test"
CALLER = "grafana.monitoring.svc"
# Opens the page and the api again and again, as visitors do.
VISIT = "curl -sk --max-time 5 -o /dev/null --resolve {name}:443:{address} https://{name}{path}"
VPN, ACCOUNTS, CONSOLE = "10.8.0.254", "auth.dev.goabonga.com", "auth.admin.dev.goabonga.com"
IMAGE = (
    "registry.k8s.io/e2e-test-images/agnhost:2.53"
    "@sha256:99c6b4bb4a1e1df3f0b3752168c89358794d02258ebebc26bf21c29399011a85"
)
# Somebody without an account, who tries a password once.
SIGN_IN = f"""
set -e
call="curl -sk --max-time 20 --resolve {ACCOUNTS}:443:{VPN} --cookie /tmp/cookies --cookie-jar /tmp/cookies"
form=$($call https://{ACCOUNTS}/sign-in | sed -n 's/.*name="csrf" value="\\([^"]*\\)".*/\\1/p' | head -n 1)
$call -o /dev/null -w '%{{http_code}}' -H 'Origin: https://{ACCOUNTS}' --data-urlencode "csrf=$form" \\
  --data-urlencode 'email=nobody@example.invalid' --data-urlencode 'password=a wrong password' https://{ACCOUNTS}/sign-in
"""
# What the accounts may write, with what no page may show.
SOMEBODY, NUMBER = "somebody@example.invalid", "0b7e1c2a-1111-4222-8333-444455556666"
LINES = (
    f'INFO {{"event": "attack-began", "account": "{NUMBER}", "detail": "account-guessed"}}',
    f'INFO {{"event": "invited", "detail": "{SOMEBODY} of the errors"}}',
    f'ERROR {{"event": "unreadable", "what": "authenticator", "of": "{NUMBER}"}}',
    f"ValueError: an error about {SOMEBODY}",
)


def without_choices(expression):
    """A query with every namespace, and no word to search."""
    return expression.replace("$namespace", ".+").replace("$search", "")


class Grafana:
    def __init__(self, cluster):
        self.cluster = cluster
        self.host = cluster.host

    def kubectl(self, command):
        return self.cluster.kubectl(f"-n monitoring {command}")

    def pod(self):
        pod = self.cluster.get("-n monitoring pods -l app.kubernetes.io/name=grafana")[0]
        return pod["metadata"]["uid"], [c["restartCount"] for c in pod["status"]["containerStatuses"]]

    def forward(self, what, port):
        """Reaches a port of a pod, as the README tells the owner to reach Grafana."""
        self.host.check_output(
            f"systemd-run --quiet --collect --unit={FORWARD}-{port} -p Restart=always -p RestartSec=1"
            f" /usr/local/bin/k3s kubectl -n monitoring port-forward {what} {port}"
        )

    def read_password(self):
        self.password = self.kubectl("exec deployment/grafana -c grafana -- cat /run/secrets/grafana/admin-password")

    def call(self, path, data=None, password=None):
        """The status and the answer of Grafana, whose certificate is checked."""
        user = f"--user 'admin:{password}'" if password else ""
        body = "--json @-" if data is not None else ""
        done = self.host.run(
            f"curl -sS --max-time 30 --cacert /root/grafana-test-ca.crt --resolve {CALLER}:3000:127.0.0.1"
            f" -w '\\n%{{http_code}}' {user} {body} 'https://{CALLER}:3000{path}' <<'JSON'\n{json.dumps(data)}\nJSON"
        )
        content, _, status = done.stdout.rpartition("\n")
        return int(status or 0), content or done.stderr

    def admin(self, path, data=None):
        status, content = self.call(path, data, self.password)
        assert status == 200, content
        return json.loads(content)

    def query(self, target, uid):
        """What a panel shows, asked as the page does."""
        expression = without_choices(target["expr"])
        query = {**target, "expr": expression, "datasource": {"uid": uid}, "intervalMs": 15000, "maxDataPoints": 500}
        status, content = self.call("/api/ds/query", {"from": "now-1h", "to": "now", "queries": [query]}, self.password)
        return status, json.loads(content)

    def values(self, target, uid):
        """The values of every series that a panel would draw."""
        status, answer = self.query(target, uid)
        assert status == 200 and "error" not in answer["results"][target["refId"]], (target["expr"], answer)
        frames = answer["results"][target["refId"]].get("frames", [])
        return [value for frame in frames for column in frame["data"]["values"][1:] for value in column if value is not None]

    def panel(self, dashboard, title):
        panels = next(found["panels"] for _, found in DASHBOARDS if found["uid"] == dashboard)
        return next(panel for panel in panels if panel["title"] == title)

    def push(self, labels, *lines):
        """Gives lines to Loki, which listens in clear in its pod only."""
        values = [[str(time.time_ns() + number), line] for number, line in enumerate(lines)]
        content = json.dumps({"streams": [{"stream": labels, "values": values}]})
        push = "curl -sS --fail --json @- http://127.0.0.1:3100/loki/api/v1/push"
        return self.host.run(f"{push} <<'JSON'\n{content}\nJSON").rc == 0

    def prometheus(self, path):
        return self.admin(f"/api/datasources/proxy/uid/prometheus/api/v1/{path}")["data"]

    def measures(self, expression):
        """The names of the measures that a query reads, as Prometheus understands it."""
        expression = re.sub(r"\$__\w+", "5m", without_choices(expression))
        found, left = set(), [self.prometheus(f"parse_query?query={quote(expression)}")]
        while left:
            node = left.pop()
            if isinstance(node, dict):
                if node.get("type") in ("vectorSelector", "matrixSelector"):
                    found.add(node["name"])
                left += node.values()
            elif isinstance(node, list):
                left += node
        return found

    def served(self):
        """The number of the certificate that Grafana serves."""
        return self.host.check_output(
            f"openssl s_client -connect 127.0.0.1:3000 -servername {CALLER} </dev/null 2>/dev/null | openssl x509 -noout -serial"
        ).removeprefix("serial=")

    def describe(self):
        for command in (
            "get pods,certificates,certificaterequests -o wide",
            "describe pods",
            "top pods --containers",
            "exec deployment/grafana -c grafana -- ps -o pid,rss,args",
            "logs deployment/grafana --all-containers --tail=60",
        ):
            print(self.host.run(f"/usr/local/bin/k3s kubectl -n monitoring {command}").stdout)


@pytest.fixture(scope="module")
def grafana(cluster, run_components, shell, tmp_path_factory):
    """Grafana with everything that its dashboards show."""
    grafana = Grafana(cluster)
    over = threading.Event()

    def owner():
        """Makes what the accounts wait for, once OpenBao answers."""
        left = [
            ("make", "auth/auth", "encryption-keys"),
            ("share", "auth/auth", "monitoring/grafana", "grafana-client"),
            ("share", "auth/auth", "vps/api", "api-client"),
            ("share", "auth/auth", "vps/ssr", "ssr-client"),
            ("make", "vps/ssr", "session-keys"),
        ]
        while left and not over.wait(5):
            command = [ROOT / "scripts" / "openbao.py", *left[0]]
            if subprocess.run(command, env=environment, capture_output=True, check=False).returncode == 0:
                left.pop(0)

    thread = threading.Thread(target=owner)
    try:
        # OpenBao does not start without its key.
        environment = {**os.environ, "KUBECTL": f"{shell} /usr/local/bin/k3s kubectl"}
        keys = ["init", "development", "--directory", tmp_path_factory.mktemp("openbao")]
        subprocess.run([ROOT / "scripts" / "openbao.py", *keys], env=environment, check=True)
        thread.start()
        with run_components("grafana", "alloy", "openbao", "vps-api", "vps-auth", "vps-run", "vps-ssr", seconds=1500):
            jsonpath = "jsonpath='{.items[0].status.addresses[?(@.type==\"InternalIP\")].address}'"
            address = cluster.kubectl(f"get nodes -o {jsonpath}")
            pages = [("vps.test", "/"), ("api.vps.test", "/api/version")]
            visits = "; ".join(VISIT.format(name=name, path=path, address=address) for name, path in pages)
            cluster.host.check_output(
                f"systemd-run --quiet --collect --unit={FORWARD}-visits sh -c 'while true; do {visits}; sleep 5; done'"
            )
            # As a device of the VPN: tests/gateway-vpn checks who else cannot.
            pages = [(ACCOUNTS, "/sign-in"), (CONSOLE, "/")]
            visits = "; ".join(VISIT.format(name=name, path=path, address=VPN) for name, path in pages)
            cluster.kubectl(f"-n default run visitor --image={IMAGE} --command -- sh -c 'while true; do {visits}; sleep 5; done'")
            cluster.kubectl("-n default wait --for=condition=Ready pod/visitor --timeout=120s")
            said = cluster.host.run(f"/usr/local/bin/k3s kubectl -n default exec -i visitor -- sh <<'SH'\n{SIGN_IN}\nSH")
            assert said.stdout == "400", said
            grafana.kubectl(
                "get configmap internal-ca -o jsonpath='{.data.ca\\.crt}' > /root/grafana-test-ca.crt"
            )
            grafana.forward("service/grafana", 3000)
            assert eventually(lambda: grafana.call("/api/health")[0] == 200, 60), grafana.call("/api/health")
            grafana.read_password()
            yield grafana
    finally:
        over.set()
        if thread.ident:
            thread.join()
        grafana.describe()
        cluster.host.run(f"systemctl stop '{FORWARD}-*'; rm -f /root/grafana-test-ca.crt")


@pytest.mark.parametrize("path", ["/api/search", "/api/datasources", "/api/dashboards/uid/node", "/metrics"])
def test_refuses_a_call_without_a_login(grafana, path):
    status, _ = grafana.call(path)
    # A page leads to the login.
    assert status in (302, 401)


def test_refuses_the_usual_password(grafana):
    assert grafana.call("/api/search", password="admin")[0] == 401
    assert len(grafana.password) >= 40


def test_no_secret_nor_log_holds_the_password(grafana):
    assert grafana.password not in grafana.kubectl("logs deployment/grafana --all-containers")
    names = {item["metadata"]["name"] for item in grafana.cluster.get("-n monitoring secrets")}
    # The one that Grafana shares with the accounts is not a password of somebody.
    assert {name for name in names if "tls" not in name} <= {"grafana-accounts"}


def test_the_sources_answer_to_the_certificate(grafana):
    """Both refuse who shows none: their own tests check it."""
    status, answer = grafana.query({"refId": "A", "expr": "vector(42)", "instant": True}, "prometheus")
    assert status == 200, answer
    assert answer["results"]["A"]["frames"][0]["data"]["values"][1] == [42]
    # The API server brings us to its pod.
    grafana.forward("pod/loki-0", 3100)
    assert eventually(lambda: grafana.push({"namespace": "test"}, "a test line"), 30)
    logs = {"refId": "A", "expr": '{namespace="test"}', "queryType": "range"}
    assert eventually(lambda: "a test line" in json.dumps(grafana.query(logs, "loki")))


def test_the_gateway_of_the_vpn_offers_it(grafana):
    """A pod calls this gateway as a device does: tests/gateway-vpn checks who else cannot."""
    cluster, name = grafana.cluster, "grafana.dev.goabonga.com"
    cluster.kubectl(f"-n default run caller --image={IMAGE} --command -- sleep 3600")
    try:
        cluster.kubectl("-n default wait --for=condition=Ready pod/caller --timeout=120s")
        node = cluster.get("nodes")[0]["status"]["addresses"]
        public = next(address["address"] for address in node if address["type"] == "InternalIP")

        def call(address, path):
            curl = f"curl -sk --max-time 5 -w '%{{http_code}}' --resolve {name}:443:{address} https://{name}{path}"
            return grafana.host.run(f"/usr/local/bin/k3s kubectl -n default exec caller -- {curl}").stdout

        health = call(VPN, "/api/health")
        assert '"database": "ok"' in health and health.endswith("200"), health
        assert call(VPN, "/api/search").endswith("401")
        assert call(public, "/api/health") == "404"
    finally:
        cluster.kubectl("-n default delete pod caller --now")


def test_every_dashboard_is_in_its_folder(grafana):
    found = {item["uid"]: item.get("folderUid", "home") for item in grafana.admin("/api/search?type=dash-db")}
    assert found == {dashboard["uid"]: folder for folder, dashboard in DASHBOARDS}


def test_the_overview_opens_first(grafana):
    home = grafana.admin("/api/dashboards/home")
    assert "overview" in home.get("redirectUri", "") or home["dashboard"]["title"] == "Overview", home


@pytest.mark.parametrize("dashboard", [dashboard for _, dashboard in DASHBOARDS], ids=lambda dashboard: dashboard["uid"])
def test_the_panels_show_what_is_measured(grafana, dashboard):
    """Every measure is collected. A panel is only empty when it says what this means."""
    loaded = grafana.admin(f"/api/dashboards/uid/{dashboard['uid']}")
    assert loaded["meta"]["provisioned"]
    assert len(loaded["dashboard"]["panels"]) == len(dashboard["panels"])
    for panel in dashboard["panels"]:
        uid = panel["datasource"]["uid"]
        may_be_empty = "noValue" in panel["fieldConfig"]["defaults"]
        for target in panel["targets"]:
            # A rate needs two measures, which are taken every minute.
            assert eventually(lambda t=target, u=uid: grafana.values(t, u), 0 if may_be_empty else 300) or may_be_empty, (
                panel["title"],
                target["expr"],
            )
            # Prometheus writes ALERTS itself, only while there is an alert.
            for name in grafana.measures(target["expr"]) - {"ALERTS"} if uid == "prometheus" else ():
                if name in AFTER_AN_ERROR:
                    assert name in ALLOY.read_text(), (panel["title"], name)
                    continue
                series = f"series?match%5B%5D={quote(name)}"
                assert eventually(lambda path=series: grafana.prometheus(path), 120), (panel["title"], name)


def test_the_services_are_seen_through_the_gateway(grafana):
    """These panels may be empty, when nobody comes: with visits, they are not."""
    for title in ("Requests by service", "Time to answer, 95 %"):
        target = grafana.panel("application", title)["targets"][0]

        def services(target=target):
            frames = grafana.query(target, "prometheus")[1]["results"]["A"].get("frames", [])
            return {field.get("labels", {}).get("service") for frame in frames for field in frame["schema"]["fields"][1:]}

        assert eventually(lambda: services() >= {"api", "ssr", "auth", "auth-console"}, 300), (title, services())


def test_the_answers_to_the_vpn_are_counted_with_the_others(grafana):
    """Only the console of the accounts sends its visitor somewhere else."""
    (target,) = grafana.panel("application", "Answers by code")["targets"]

    def codes():
        frames = grafana.query(target, "prometheus")[1]["results"]["A"].get("frames", [])
        return {field["labels"]["envoy_response_code_class"] for frame in frames for field in frame["schema"]["fields"][1:]}

    assert eventually(lambda: codes() >= {"2", "3"}, 300), codes()


def test_the_first_event_of_the_accounts_is_counted(grafana):
    """It makes its counter, so increase() alone does not see it."""

    def shown(title):
        return [round(value) for value in grafana.values(grafana.panel("accounts", title)["targets"][0], "prometheus")]

    assert eventually(lambda: shown("Refused, 24 h") == [1], 300), shown("Refused, 24 h")
    # Nobody signed in: this is a number too.
    assert shown("Sign-ins, 24 h") == [0]


def test_the_connections_of_the_accounts_are_measured(grafana):
    (target,) = grafana.panel("accounts", "Connections to the database")["targets"]
    assert eventually(lambda: max(grafana.values(target, "prometheus")) >= 1, 300)


def test_the_logs_of_the_accounts_show_nobody(grafana):
    """Neither an address nor the number of an account."""
    assert eventually(lambda: grafana.push({"namespace": "auth", "container": "auth"}, *LINES), 30)
    for dashboard, title, wanted in (
        ("application", "Errors in the logs", "an error about (hidden)"),
        ("accounts", "What the accounts warn about", "attack-began account-guessed"),
    ):
        (target,) = grafana.panel(dashboard, title)["targets"]

        def said(target=target):
            return json.dumps(grafana.query(target, "loki")[1]["results"]["A"].get("frames", []))

        assert eventually(lambda text=wanted, said=said: text in said(), 60), title
        assert "unreadable" in said(), title
        for secret in (SOMEBODY, NUMBER, "invited"):
            assert secret not in said(), title


def test_asks_nothing_to_the_internet(grafana):
    logs = grafana.kubectl("logs deployment/grafana -c grafana")
    assert not re.findall(r".*(?:grafana\.com|grafana\.org).*", logs)
    plugins = {item["id"] for item in grafana.admin("/api/plugins?embedded=0&type=app")}
    assert not plugins


def test_uses_a_renewed_certificate_without_a_restart(grafana):
    pod, before = grafana.pod(), grafana.served()
    assert before
    # Without its secret, cert-manager asks for another certificate.
    grafana.kubectl("delete secret grafana-tls")
    assert eventually(lambda: grafana.served() not in ("", before), 240)
    # The sidecars read the same files, every minute.
    since = grafana.host.check_output("date -u +%Y-%m-%dT%H:%M:%SZ")
    for name in ("prometheus", "loki"):
        logs = f"logs deployment/grafana -c {name} --since-time={since}"
        assert eventually(lambda logs=logs: "reloading configuration complete" in grafana.kubectl(logs), 90)
        expression = {"prometheus": "vector(1)", "loki": '{namespace="test"}'}[name]
        assert grafana.query({"refId": "A", "expr": expression}, name)[0] == 200
    assert grafana.pod() == pod


def test_stays_within_its_memory(grafana):
    """Once every dashboard was asked."""
    used = {"refId": "A", "expr": 'max_over_time(container_memory_working_set_bytes{container="grafana"}[1h])'}
    assert max(grafana.values(used, "prometheus")) < 400 << 20


def test_keeps_its_settings_in_a_new_pod(grafana):
    """Nothing is kept: everything comes from the files, and the password is a new one."""
    grafana.kubectl("rollout restart deployment/grafana")
    grafana.kubectl("rollout status deployment/grafana --timeout=180s")
    assert eventually(lambda: grafana.call("/api/health")[0] == 200, 60)
    assert grafana.call("/api/search", password=grafana.password)[0] == 401
    grafana.read_password()
    test_every_dashboard_is_in_its_folder(grafana)
