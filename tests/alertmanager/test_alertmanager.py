# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of Alertmanager: an alert of Prometheus becomes an email, for the right server and nobody else.

The mail server is mailserver.py, in a network of its own with addresses that are out of the
cluster: what the cluster opens to the Internet is what lets the emails go. The tests follow each
other: the end of an alert takes 5 minutes to be sent, while the next ones run.

The settings are given by scripts/alert-email.py, and its email_settings.py.
"""

import email
import email.policy
import json
import os
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

import pytest
import yaml
from served import WORK, eventually

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
SERVER = Path(__file__).with_name("mailserver.py")
FILES = "/root/goabonga-vps-alertmanager-test"
KUBECTL = "/usr/local/bin/k3s kubectl"
UNIT = "alertmanagertest"
# The network of the mail server. A name of an interface has 15 letters at most.
NETWORK, LINK = "mailtest", "mailtest0"
# Addresses for documentation: nobody has them.
GATEWAY, SMTP, CLEAR = "198.51.100.1", "198.51.100.2", "198.51.100.3"
SETTINGS = {
    "host": "smtp.example.invalid",
    "port": "587",
    "from": "alerts@example.invalid",
    "to": "owner@example.invalid",
    "username": "sender",
    "password": "password of the test",
}
# What the test adds to the component: the names and the authority of its mail server.
PATCH = [
    {
        "op": "add",
        "path": "/spec/template/spec/hostAliases",
        "value": [
            {"ip": SMTP, "hostnames": ["smtp.example.invalid", "other.example.invalid", "untrusted.example.invalid"]},
            {"ip": CLEAR, "hostnames": ["clear.example.invalid"]},
        ],
    },
    {
        "op": "add",
        "path": "/spec/template/spec/containers/0/env/-",
        "value": {"name": "SSL_CERT_FILE", "value": "/test/ca.crt"},
    },
    {
        "op": "add",
        "path": "/spec/template/spec/containers/0/volumeMounts/-",
        "value": {"name": "test", "mountPath": "/test"},
    },
    {"op": "add", "path": "/spec/template/spec/volumes/-", "value": {"name": "test", "configMap": {"name": "test"}}},
]
RULES = """
  - name: test
    rules:
      - alert: TestBroken
        expr: test_broken > 0
        labels:
          severity: critical
        annotations:
          summary: "{{ $value }} things are broken."
          runbook_url: https://example.invalid/broken
"""
CERTIFICATE = """
apiVersion: cert-manager.io/v1
kind: Certificate
metadata: {{name: test-{name}, namespace: monitoring}}
spec:
  secretName: test-{name}
  duration: 24h
  renewBefore: 8h
  commonName: {name}.monitoring.svc
  dnsNames: [{name}.monitoring.svc]
  usages: [server auth, client auth]
  privateKey: {{algorithm: ECDSA, size: 256, rotationPolicy: Always}}
  issuerRef: {{group: certmanager.step.sm, kind: StepClusterIssuer, name: internal}}
"""
# What the component of a caller allows: to call Alertmanager.
EGRESS = """
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: {name: test, namespace: monitoring}
spec:
  podSelector: {matchLabels: {test: alertmanager}}
  policyTypes: [Egress]
  egress: [{to: [{podSelector: {matchLabels: {app.kubernetes.io/name: alertmanager}}}], ports: [{port: 9093}]}]
"""


class Alerting:
    def __init__(self, cluster, shell, repository, terminal):
        self.cluster = cluster
        self.host = cluster.host
        self.repository = repository
        self.terminal = terminal
        self.environment = {**os.environ, "KUBECTL": f"{shell} {KUBECTL}"}

    def kubectl(self, command):
        return self.cluster.kubectl(f"-n monitoring {command}")

    def apply(self, manifest):
        self.host.check_output(f"{KUBECTL} -n monitoring apply -f - <<'YAML'\n{manifest}\nYAML")

    def script(self, action, content=None):
        """Runs the script of the owner."""
        command = [SCRIPTS / "alert-email.py", action]
        run = subprocess.run(command, env=self.environment, input=content, capture_output=True, text=True, check=False)
        print(run.stdout + run.stderr)
        return run

    def give(self, **changes):
        run = self.script("set", content=json.dumps({**SETTINGS, **changes}))
        assert run.returncode == 0, run.stderr
        return run

    def certificate(self, name):
        """Gets a certificate of the internal authority for a caller."""
        self.apply(CERTIFICATE.format(name=name))
        self.kubectl(f"wait certificate/test-{name} --for=condition=Ready --timeout=120s")
        for key in ("tls.crt", "tls.key"):
            jsonpath = "jsonpath='{.data." + key.replace(".", "\\.") + "}'"
            self.kubectl(f"get secret test-{name} -o {jsonpath} | base64 -d > {FILES}/{name}.{key[4:]}")

    def call(self, name, path, service="alertmanager", port=9093):
        """Calls a service with the certificate of a name, or without any."""
        address = self.kubectl(f"get service {service} -o jsonpath='{{.spec.clusterIP}}'")
        target = f"{service}.monitoring.svc:{port}"
        shown = f"--cert {FILES}/{name}.crt --key {FILES}/{name}.key" if name else ""
        return self.host.run(
            f"curl -sS --fail --max-time 20 --cacert {FILES}/ca.crt {shown} --resolve {target}:{address} 'https://{target}{path}'"
        )

    def measure(self, name):
        """The sum of a measure of Alertmanager, asked as alloy does. Nothing when it does not answer."""
        lines = self.call("alloy", "/metrics").stdout.splitlines()
        values = [float(line.split()[-1]) for line in lines if line.startswith((f"{name} ", f"{name}{{"))]
        return sum(values) if values else None

    def query(self, expression):
        run = self.call("grafana", f"/api/v1/query?query={quote(expression)}", "prometheus", 9090)
        found = json.loads(run.stdout)["data"]["result"] if run.rc == 0 else []
        return [(item["metric"], float(item["value"][1])) for item in found]

    def push(self, value):
        """Writes the measure of the test, as alloy does."""
        promtool = "/bin/promtool push metrics --http.config.file=/etc/prometheus/probe.yaml https://localhost:9090"
        self.host.check_output(
            f"printf '# TYPE test_broken gauge\\ntest_broken {value}\\n' | {KUBECTL} -n monitoring exec -i prometheus-0 -- {promtool}"
        )

    def alert(self, name, severity, seconds):
        """Gives an alert to Alertmanager alone, that ends after a time."""
        start, end = (self.host.check_output(f"date -u -d '+{after} seconds' +%Y-%m-%dT%H:%M:%SZ") for after in (0, seconds))
        options = "--alertmanager.url=https://localhost:9093 --http.config.file=/config/client.yaml"
        annotation = "--annotation='summary=\"This is a test.\"'"
        self.kubectl(
            f"exec deployment/alertmanager -- amtool {options} alert add {name} severity={severity} {annotation} --start={start} --end={end}"
        )

    def messages(self, name):
        """The emails about an alert, the first one first."""
        lines = self.host.run(f"cat {FILES}/mail/messages.jsonl").stdout.splitlines()
        found = [json.loads(line) for line in lines]
        for message in found:
            message["email"] = email.message_from_string(message.pop("content"), policy=email.policy.default)
        return [message for message in found if message["email"]["Subject"].endswith(f": {name}")]

    def calls(self):
        """What the mail server saw."""
        return self.host.run(f"cat {FILES}/mail/calls.txt").stdout.splitlines()

    def pod(self):
        pod = self.cluster.get("-n monitoring pods -l app.kubernetes.io/name=alertmanager")[0]
        return pod["metadata"]["uid"], pod["status"]["containerStatuses"][0]["restartCount"]

    def served(self):
        """The serial number of the certificate that Alertmanager shows."""
        address = self.kubectl("get service alertmanager -o jsonpath='{.spec.clusterIP}'")
        call = f"openssl s_client -connect {address}:9093 </dev/null 2>/dev/null"
        return self.host.run(f"{call} | openssl x509 -noout -serial").stdout

    def add_what_the_test_needs(self):
        """Changes the files that Flux follows, as a commit does."""
        components = f"{WORK}/repository/kubernetes/components"
        patches = yaml.safe_dump({"patches": [{"target": {"kind": "Deployment"}, "patch": json.dumps(PATCH)}]})
        self.host.check_output(f"cat >> {components}/alertmanager/kustomization.yaml <<'YAML'\n{patches}\nYAML")
        self.host.check_output(f"cat >> {components}/prometheus/files/rules.yaml <<'YAML'{RULES}YAML")
        self.repository.commit_all()
        commit = self.host.check_output(f"git -C {WORK}/repository rev-parse HEAD")
        request = f"reconcile.fluxcd.io/requestedAt={time.time_ns()} --overwrite"
        self.cluster.kubectl(f"-n flux-system annotate gitrepository cluster {request}")

        def applied():
            items = self.cluster.get("-n flux-system kustomizations")
            wanted = [item for item in items if item["metadata"]["name"] in ("alertmanager", "prometheus")]
            return all(commit in item["status"].get("lastAppliedRevision", "") for item in wanted)

        assert eventually(applied, 240), self.cluster.states()
        self.kubectl("rollout status deployment/alertmanager --timeout=120s")
        self.kubectl("rollout status statefulset/prometheus --timeout=180s")


def read(message):
    """The text and the HTML of an email."""
    return [message["email"].get_body((kind,)).get_content() for kind in ("plain", "html")]


def start_mailserver(host):
    """The server, its certificates, and a network where it is out of the cluster."""
    key = "-newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -noenc"
    mail = f"{FILES}/mail"
    host.check_output(f"cat > {mail}/server.py <<'PYTHON'\n{SERVER.read_text()}\nPYTHON")
    host.check_output(f"openssl req -x509 {key} -subj /CN=authority -keyout {mail}/ca.key -out {mail}/ca.crt")
    # Both have the name that is asked for. Nobody signed the second one.
    signed = f"-CA {mail}/ca.crt -CAkey {mail}/ca.key"
    for file, name, signer in (("good", "smtp", signed), ("bad", "untrusted", "")):
        name = f"-subj /CN={name}.example.invalid -addext subjectAltName=DNS:{name}.example.invalid"
        ends = "-addext basicConstraints=critical,CA:FALSE"
        host.check_output(f"openssl req -x509 {key} {name} {ends} {signer} -keyout {mail}/{file}.key -out {mail}/{file}.crt")
        host.check_output(f"cat {mail}/{file}.crt {mail}/{file}.key > {mail}/{file}.pem")
    for command in (
        f"ip netns add {NETWORK}",
        f"ip link add {LINK} type veth peer name eth0 netns {NETWORK}",
        f"ip address add {GATEWAY}/29 dev {LINK}",
        f"ip link set {LINK} up",
        f"ip -n {NETWORK} address add {SMTP}/29 dev eth0",
        f"ip -n {NETWORK} address add {CLEAR}/29 dev eth0",
        f"ip -n {NETWORK} link set eth0 up",
        f"ip -n {NETWORK} route add default via {GATEWAY}",
    ):
        host.check_output(command)
    for unit, address, ports in (("tls", SMTP, "587 465 25"), ("clear", CLEAR, "587-clear")):
        host.check_output(
            f"systemd-run --quiet --collect --unit={UNIT}-{unit} -p NetworkNamespacePath=/run/netns/{NETWORK}"
            f" python3 {mail}/server.py {mail} {address} {ports}"
        )
    assert eventually(lambda: host.run(f"nc -z -w 2 {SMTP} 587 && nc -z -w 2 {CLEAR} 587").rc == 0, 30)


@pytest.fixture(scope="module")
def alerting(cluster, shell, run_components, tmp_path_factory, pytestconfig):
    host = cluster.host
    terminal = pytestconfig.pluginmanager.get_plugin("terminalreporter")
    init = [SCRIPTS / "openbao.py", "init", "development", "--directory", tmp_path_factory.mktemp("openbao")]
    subprocess.run(init, env={**os.environ, "KUBECTL": f"{shell} {KUBECTL}"}, check=True)
    # Everything is ready without any setting: missing emails stop nothing else.
    with run_components("alertmanager", "openbao", "alloy", seconds=900) as repository:
        alerting = Alerting(cluster, shell, repository, terminal)
        host.check_output(f"mkdir -m 700 {FILES} {FILES}/mail")
        try:
            start_mailserver(host)
            alerting.kubectl(f"get configmap internal-ca -o jsonpath='{{.data.ca\\.crt}}' > {FILES}/ca.crt")
            for name in ("alloy", "prometheus", "grafana", "stranger"):
                alerting.certificate(name)
            yield alerting
        finally:
            # Shown by pytest when a test fails.
            for command in (
                "get pods,certificates,externalsecrets -o wide",
                "get events",
                "logs deployment/alertmanager --tail=80",
            ):
                print(host.run(f"{KUBECTL} -n monitoring {command}").stdout[-6000:])
            print("\n".join(alerting.calls()[-40:]))
            host.run(f"systemctl stop '{UNIT}-*'; ip link del {LINK}; ip netns del {NETWORK}; rm -r {FILES}")


@pytest.fixture(scope="module")
def given(alerting):
    """The settings of the test, given as the owner does: what the script said."""
    alerting.kubectl(f"create configmap test --from-file=ca.crt={FILES}/mail/ca.crt")
    alerting.add_what_the_test_needs()
    run = alerting.give()
    return run.stdout + run.stderr


def test_runs_without_any_setting_and_says_that_the_emails_are_off(alerting):
    assert alerting.host.run(f"{KUBECTL} -n monitoring get secret alertmanager-email").rc != 0
    assert set(alerting.cluster.states().values()) == {"ready"}
    assert alerting.measure("alertmanager_integrations") == 0
    # From the measures that alloy brought. It fires after 10 minutes.
    assert eventually(lambda: alerting.query('ALERTS{alertname="EmailOff"}'), 240)
    run = alerting.script("test")
    assert run.returncode == 1
    assert "the emails are off" in run.stderr


def test_only_a_few_measures_are_kept(alerting):
    kept = alerting.query('count by (__name__) ({job="alertmanager"})')
    names = {labels["__name__"] for labels, _ in kept}
    assert {"alertmanager_integrations", "alertmanager_notification_requests_failed_total"} <= names
    assert sum(count for _, count in kept) < 25, kept
    assert alerting.query("prometheus_notifications_errors_total")


@pytest.mark.parametrize("name", [None, "stranger", "grafana"], ids=["no certificate", "stranger", "grafana"])
def test_refuses_the_certificates_of_the_others(alerting, name):
    assert alerting.call("prometheus", "/-/ready").rc == 0
    assert alerting.call("alloy", "/-/ready").rc == 0
    assert alerting.call(name, "/-/ready").rc != 0


def test_the_network_only_lets_its_callers_in(alerting):
    alerting.apply(EGRESS)
    image = alerting.kubectl("get deployment alertmanager -o jsonpath='{.spec.template.spec.containers[0].image}'")
    security = {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}}
    for name in ("alloy", "stranger"):
        container = {"name": "test", "image": image, "command": ["sleep", "600"], "securityContext": security}
        spec = {
            "terminationGracePeriodSeconds": 0,
            "securityContext": {"runAsNonRoot": True, "runAsUser": 65534, "seccompProfile": {"type": "RuntimeDefault"}},
            "containers": [container],
        }
        metadata = {"name": f"test-{name}", "labels": {"app.kubernetes.io/name": name, "test": "alertmanager"}}
        alerting.apply(json.dumps({"apiVersion": "v1", "kind": "Pod", "metadata": metadata, "spec": spec}))
        alerting.kubectl(f"wait pod/test-{name} --for=condition=Ready --timeout=120s")

    def reaches(name):
        command = f"exec test-{name} -- nc -z -w 5 alertmanager.monitoring.svc 9093"
        return alerting.host.run(f"{KUBECTL} -n monitoring {command}").rc == 0

    assert eventually(lambda: reaches("alloy"), 30)
    assert not reaches("stranger")
    alerting.kubectl("delete pod test-alloy test-stranger")


def test_the_settings_are_given_without_showing_them(alerting, given):
    for name, value in SETTINGS.items():
        assert name == "port" or value not in given
    assert eventually(lambda: alerting.measure("alertmanager_integrations") == 1, 60)
    shown = json.loads(alerting.call("alloy", "/api/v2/status").stdout)["config"]["original"]
    assert SETTINGS["host"] in shown
    assert SETTINGS["password"] not in shown


def test_only_reaches_the_ports_of_a_mail_server(alerting, given):
    def reaches(address, port):
        command = f"exec deployment/alertmanager -- nc -z -w 5 {address} {port}"
        return alerting.host.run(f"{KUBECTL} -n monitoring {command}").rc == 0

    assert reaches(SMTP, 587)
    assert reaches(SMTP, 465)
    assert alerting.host.run(f"nc -z -w 5 {SMTP} 25").rc == 0
    assert not reaches(SMTP, 25)
    assert not reaches("prometheus.monitoring.svc", 9090)


def test_an_alert_of_prometheus_becomes_one_email(alerting, given):
    alerting.push(3)
    assert eventually(lambda: alerting.messages("TestBroken"), 180), alerting.query("ALERTS")
    # Its end is sent 5 minutes later: see test_the_end_of_the_alert_becomes_one_email.
    alerting.push(0)
    (message,) = alerting.messages("TestBroken")
    assert (message["from"], message["to"], message["tls"]) == (SETTINGS["from"], [SETTINGS["to"]], True)
    assert message["email"]["Subject"] == "[vps] CRITICAL: TestBroken"
    # One message with both, the text first: a program shows the last one that it knows.
    parts = [part.get_content_type() for part in message["email"].iter_parts()]
    assert (message["email"].get_content_type(), parts) == ("multipart/alternative", ["text/plain", "text/html"])
    text, html = read(message)
    for shown in (text, html):
        assert "Happening now:" in shown
        assert "3 things are broken." in shown
        assert "TestBroken (critical), since " in shown
    assert "What to do: https://example.invalid/broken" in text
    assert 'What to do: <a href="https://example.invalid/broken">https://example.invalid/broken</a>' in html
    # Said in words, not with a colour.
    assert "CRITICAL: TestBroken</h1>" in html


def test_without_measures_the_other_alerts_are_kept_quiet(alerting, given):
    alerting.alert("MeasuresMissing", "critical", 60)
    alerting.alert("DiskAlmostFull", "critical", 60)
    assert eventually(lambda: alerting.messages("MeasuresMissing"), 90)
    time.sleep(10)
    assert not alerting.messages("DiskAlmostFull")


def test_the_owner_can_try_the_emails(alerting, given):
    begin = time.monotonic()
    run = alerting.script("test")
    alerting.terminal.write_line(f"\nMEASURED alert-email.py test: {time.monotonic() - begin:.0f} seconds")
    assert run.returncode == 0, run.stderr
    assert eventually(lambda: len(alerting.messages("EmailTest")) == 2, 120)
    subjects = [message["email"]["Subject"] for message in alerting.messages("EmailTest")]
    assert subjects == ["[vps] INFO: EmailTest", "[vps] RESOLVED: EmailTest"]


def test_the_values_of_an_alert_stay_text(alerting, given):
    """Whoever writes a label or an annotation writes neither HTML, nor a template, nor a header."""
    name = "Hostile<img src=https://stranger.invalid/x>"
    summary = '{{ 7*7 }} </p><script>alert(1)</script> {{ template "vps.reason" . }}'
    alert = {
        "labels": {"alertname": name, "severity": 'info\r\nBcc: stranger@example.invalid\r\n\r\n"><b>'},
        "annotations": {"summary": summary, "runbook_url": "javascript:alert(1)"},
    }
    address = alerting.kubectl("get service alertmanager -o jsonpath='{.spec.clusterIP}'")
    target = "alertmanager.monitoring.svc:9093"
    alerting.host.check_output(
        f"curl -sS --fail --max-time 20 --cacert {FILES}/ca.crt --cert {FILES}/prometheus.crt --key {FILES}/prometheus.key"
        f" --resolve {target}:{address} -H 'Content-Type: application/json' --data @- https://{target}/api/v2/alerts"
        f" <<'JSON'\n{json.dumps([alert])}\nJSON"
    )
    assert eventually(lambda: alerting.messages(name), 90)
    message = alerting.messages(name)[0]
    assert message["to"] == [SETTINGS["to"]]
    assert message["email"]["Bcc"] is None
    text, html = read(message)
    assert summary in text
    assert "{{ 7*7 }} &lt;/p&gt;&lt;script&gt;alert(1)&lt;/script&gt; {{ template" in html
    for tag in ("<img", "<script", "<b>", 'href="javascript:'):
        assert tag not in html


def test_a_renewed_certificate_is_served_without_a_restart(alerting, given):
    before, pod = alerting.served(), alerting.pod()
    assert before
    # Without its secret, cert-manager asks for another certificate.
    alerting.kubectl("delete secret alertmanager-tls")
    assert eventually(lambda: alerting.served() not in ("", before), 240)
    assert alerting.call("prometheus", "/-/ready").rc == 0
    assert alerting.pod() == pod


def test_the_end_of_the_alert_becomes_one_email(alerting, given):
    assert eventually(lambda: len(alerting.messages("TestBroken")) > 1, 420)
    _, message = alerting.messages("TestBroken")
    assert message["email"]["Subject"] == "[vps] RESOLVED: TestBroken"
    for shown in read(message):
        assert "Over, or not measured anymore." in shown


def test_stays_within_its_memory(alerting, given):
    used = alerting.query('max_over_time(container_memory_working_set_bytes{container="alertmanager"}[30m])')
    most = max(value for _, value in used)
    alerting.terminal.write_line(f"\nMEASURED memory of Alertmanager: {int(most) >> 20} MiB")
    # Far from its limit of 128 MiB.
    assert most < 96 << 20
    assert alerting.pod()[1] == 0


def test_new_settings_are_read_without_a_restart(alerting, given):
    """As when a commit changes the routes: nothing restarts the pod."""
    pod = alerting.pod()
    put = [SCRIPTS / "openbao.py", "put", "monitoring/alertmanager", "email"]
    changed = json.dumps({**SETTINGS, "port": "465"})
    subprocess.run(put, env=alerting.environment, input=changed, text=True, check=True)
    alerting.kubectl(f"annotate externalsecret alertmanager-email force-sync={time.time_ns()} --overwrite")
    assert eventually(lambda: "smtp.example.invalid:465" in alerting.call("alloy", "/api/v2/status").stdout, 240)
    assert alerting.pod() == pod
    before = len(alerting.messages("EmailTest"))
    alerting.alert("EmailTest", "info", 30)
    assert eventually(lambda: len(alerting.messages("EmailTest")) > before, 60)
    message = alerting.messages("EmailTest")[-1]
    assert (message["port"], message["tls"]) == ("465", True)


# The last ones: they leave settings that do not work.
@pytest.mark.parametrize(
    "server",
    ["untrusted.example.invalid", "other.example.invalid", "clear.example.invalid"],
    ids=["another authority", "another name", "no TLS"],
)
def test_sends_nothing_to_a_server_that_does_not_prove_its_name(alerting, given, server):
    alerting.give(host=server)
    messages, calls = len(alerting.messages("EmailTest")), len(alerting.calls())
    alerting.alert("EmailTest", "info", 60)
    assert eventually(lambda: alerting.measure("alertmanager_notification_requests_failed_total"), 60)
    assert len(alerting.messages("EmailTest")) == messages
    # The server was called, and never got the password.
    new = alerting.calls()[calls:]
    assert any(line.startswith("connection") for line in new), new
    assert not any(line.startswith("password") for line in new), new
    logs = alerting.kubectl("logs deployment/alertmanager")
    assert "Notify attempt failed" in logs
    assert SETTINGS["password"] not in logs
