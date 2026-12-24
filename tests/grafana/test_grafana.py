# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the grafana component, which asks Prometheus and Loki with its certificate."""

import json
import re
import time
from pathlib import Path

import pytest
from served import eventually

COMPONENT = Path(__file__).resolve().parents[2] / "kubernetes" / "components" / "grafana"
DASHBOARDS = [json.loads(path.read_text()) for path in sorted(COMPONENT.glob("dashboards/*/*.json"))]
FORWARD = "goabonga-vps-grafana-test"
CALLER = "grafana.monitoring.svc"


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
        expression = target["expr"].replace("$namespace", ".+").replace("$search", "")
        query = {**target, "expr": expression, "datasource": {"uid": uid}, "intervalMs": 15000, "maxDataPoints": 500}
        status, content = self.call("/api/ds/query", {"from": "now-1h", "to": "now", "queries": [query]}, self.password)
        return status, json.loads(content)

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
def grafana(cluster, run_components):
    grafana = Grafana(cluster)
    try:
        with run_components("grafana", seconds=600):
            grafana.kubectl(
                "get configmap internal-ca -o jsonpath='{.data.ca\\.crt}' > /root/grafana-test-ca.crt"
            )
            grafana.forward("service/grafana", 3000)
            assert eventually(lambda: grafana.call("/api/health")[0] == 200, 60), grafana.call("/api/health")
            grafana.read_password()
            yield grafana
    finally:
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
    assert not {name for name in names if "tls" not in name}


def test_the_sources_answer_to_the_certificate(grafana):
    """Both refuse who shows none: their own tests check it."""
    status, answer = grafana.query({"refId": "A", "expr": "vector(42)", "instant": True}, "prometheus")
    assert status == 200, answer
    assert answer["results"]["A"]["frames"][0]["data"]["values"][1] == [42]
    # Loki listens in clear in its pod only, where the API server can bring us.
    grafana.forward("pod/loki-0", 3100)
    line = json.dumps({"streams": [{"stream": {"namespace": "test"}, "values": [[str(time.time_ns()), "a test line"]]}]})
    push = "curl -sS --fail --json @- http://127.0.0.1:3100/loki/api/v1/push"
    assert eventually(lambda: grafana.host.run(f"{push} <<'JSON'\n{line}\nJSON").rc == 0, 30)
    logs = {"refId": "A", "expr": '{namespace="test"}', "queryType": "range"}
    assert eventually(lambda: "a test line" in json.dumps(grafana.query(logs, "loki")))


def test_every_dashboard_is_there(grafana):
    found = {item["uid"] for item in grafana.admin("/api/search?type=dash-db")}
    assert found == {dashboard["uid"] for dashboard in DASHBOARDS}


@pytest.mark.parametrize("dashboard", DASHBOARDS, ids=lambda dashboard: dashboard["uid"])
def test_the_queries_are_valid(grafana, dashboard):
    loaded = grafana.admin(f"/api/dashboards/uid/{dashboard['uid']}")
    assert loaded["meta"]["provisioned"]
    assert len(loaded["dashboard"]["panels"]) == len(dashboard["panels"])
    for panel in dashboard["panels"]:
        for target in panel["targets"]:
            status, answer = grafana.query(target, panel["datasource"]["uid"])
            assert status == 200, (panel["title"], answer)
            assert "error" not in answer["results"][target["refId"]], (panel["title"], answer)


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


def test_keeps_its_settings_in_a_new_pod(grafana):
    """Nothing is kept: everything comes from the files, and the password is a new one."""
    grafana.kubectl("rollout restart deployment/grafana")
    grafana.kubectl("rollout status deployment/grafana --timeout=180s")
    assert eventually(lambda: grafana.call("/api/health")[0] == 200, 60)
    assert grafana.call("/api/search", password=grafana.password)[0] == 401
    grafana.read_password()
    test_every_dashboard_is_there(grafana)
