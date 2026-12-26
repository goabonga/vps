# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of Prometheus and of kube-state-metrics, as alloy and grafana call them."""

import json
from pathlib import Path
from urllib.parse import quote

import pytest
from served import eventually

FILES = "/root/goabonga-vps-prometheus-test"
RULES = Path(__file__).parent / "rules.yaml"
PROMTOOL = "-n monitoring exec -i prometheus-0 -- /bin/promtool"
CONFIG = "--http.config.file=/etc/prometheus/probe.yaml"
# What the component of a caller allows: to call Prometheus.
EGRESS = """
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: {name: test, namespace: monitoring}
spec:
  podSelector: {matchLabels: {test: prometheus}}
  policyTypes: [Egress]
  egress: [{to: [{podSelector: {matchLabels: {app.kubernetes.io/name: prometheus}}}], ports: [{port: 9090}]}]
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

SCHEDULED = """
apiVersion: batch/v1
kind: CronJob
metadata: {name: scheduled, namespace: monitoring}
spec:
  schedule: "0 0 1 1 *"
  suspend: true
  jobTemplate:
    spec:
      template:
        spec:
          restartPolicy: Never
          containers: [{name: scheduled, image: none}]
"""


class Monitoring:
    def __init__(self, cluster):
        self.cluster = cluster
        self.host = cluster.host

    def apply(self, manifest):
        self.host.check_output(f"/usr/local/bin/k3s kubectl -n monitoring apply -f - <<'YAML'\n{manifest}\nYAML")

    def promtool(self, name, arguments, files=()):
        """Runs promtool in a pod of its own, with the config maps mounted in /files, until it ends."""
        sources = [{"configMap": {"name": file}} for file in files]
        spec = {
            "restartPolicy": "Never",
            "securityContext": {"runAsNonRoot": True, "seccompProfile": {"type": "RuntimeDefault"}},
            "containers": [
                {
                    "name": "test",
                    "image": self.cluster.kubectl(
                        "-n monitoring get statefulset prometheus -o jsonpath='{.spec.template.spec.containers[0].image}'"
                    ),
                    "command": ["/bin/promtool", *arguments],
                    "securityContext": {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}},
                    "volumeMounts": [{"name": "files", "mountPath": "/files"}],
                }
            ],
            "volumes": [{"name": "files", "projected": {"sources": sources}}],
        }
        labels = {"app.kubernetes.io/name": name, "test": "prometheus"}
        pod = {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": f"test-{name}", "labels": labels}, "spec": spec}
        self.apply(json.dumps(pod))
        read = f"-n monitoring get pod test-{name} -o jsonpath='{{.status.phase}}'"
        assert eventually(lambda: self.cluster.kubectl(read) in ("Succeeded", "Failed"), 120)
        succeeded = self.cluster.kubectl(read) == "Succeeded"
        said = self.cluster.kubectl(f"-n monitoring logs test-{name}")
        self.cluster.kubectl(f"-n monitoring delete pod test-{name}")
        return succeeded, said

    def certificate(self, name):
        """Gets a certificate of the internal authority for a caller."""
        self.apply(CERTIFICATE.format(name=name))
        self.cluster.kubectl(f"-n monitoring wait certificate/test-{name} --for=condition=Ready --timeout=120s")
        for key in ("tls.crt", "tls.key"):
            jsonpath = "jsonpath='{.data." + key.replace(".", "\\.") + "}'"
            self.cluster.kubectl(
                f"-n monitoring get secret test-{name} -o {jsonpath} | base64 -d > {FILES}/{name}.{key[4:]}"
            )

    def renew(self):
        """Without its secret, cert-manager asks for another certificate."""
        self.cluster.kubectl("-n monitoring delete secret prometheus-tls")

    def call(self, name, path, service="prometheus", port=9090):
        """Calls a service with the certificate of a name, or without any."""
        address = self.cluster.kubectl(f"-n monitoring get service {service} -o jsonpath='{{.spec.clusterIP}}'")
        target = f"{service}.monitoring.svc:{port}"
        shown = f"--cert {FILES}/{name}.crt --key {FILES}/{name}.key" if name else ""
        return self.host.run(
            f"curl -sS --max-time 20 --cacert {FILES}/ca.crt {shown} --resolve {target}:{address} 'https://{target}{path}'"
        )

    def query(self, expression):
        run = self.call("grafana", f"/api/v1/query?query={quote(expression)}")
        return [item["value"][1] for item in json.loads(run.stdout)["data"]["result"]] if run.rc == 0 else []

    def push(self, name, value):
        """Writes a measure as alloy does, from the pod of Prometheus."""
        text = f"# TYPE {name} gauge\\n{name} {value}\\n"
        run = self.host.run(
            f"printf '{text}' | /usr/local/bin/k3s kubectl {PROMTOOL} push metrics {CONFIG} https://localhost:9090"
        )
        assert run.rc == 0, run.stdout + run.stderr

    def served(self):
        """The serial number of the certificate that Prometheus shows."""
        address = self.cluster.kubectl("-n monitoring get service prometheus -o jsonpath='{.spec.clusterIP}'")
        return self.host.check_output(
            f"openssl s_client -connect {address}:9090 </dev/null 2>/dev/null | openssl x509 -noout -serial"
        )

    def pod(self):
        pod = json.loads(self.cluster.kubectl("-n monitoring get pod prometheus-0 -o json"))
        return pod["metadata"]["uid"], pod["status"]["containerStatuses"][0]["restartCount"]


@pytest.fixture(scope="module")
def monitoring(cluster, run_components):
    monitoring = Monitoring(cluster)
    with run_components("prometheus"):
        cluster.host.check_output(f"mkdir -m 700 {FILES}")
        jsonpath = "jsonpath='{.data.ca\\.crt}'"
        cluster.kubectl(f"-n monitoring get configmap internal-ca -o {jsonpath} > {FILES}/ca.crt")
        for name in ("alloy", "grafana", "stranger"):
            monitoring.certificate(name)
        yield monitoring
        cluster.host.check_output(f"rm -r {FILES}")


def test_answers_only_to_the_names_it_knows(monitoring):
    assert monitoring.call("grafana", "/-/ready").rc == 0
    assert monitoring.call("alloy", "/-/ready").rc == 0
    assert monitoring.call(None, "/-/ready").rc != 0
    assert monitoring.call("stranger", "/-/ready").rc != 0


def test_only_alloy_and_grafana_reach_it(monitoring):
    """The network refuses the others before any certificate is looked at."""
    monitoring.apply(EGRESS)
    arguments = ["check", "healthy", "--url=https://prometheus.monitoring.svc:9090"]
    # It is reached, then this program does not trust the certificate that it is shown.
    assert "certificate" in monitoring.promtool("grafana", arguments)[1]
    assert "certificate" not in monitoring.promtool("stranger", arguments)[1]


def test_keeps_what_is_written_after_a_restart(monitoring):
    monitoring.push("test_written", 42)
    assert eventually(lambda: monitoring.query("test_written") == ["42"])
    before, _ = monitoring.pod()
    monitoring.cluster.kubectl("-n monitoring delete pod prometheus-0")
    monitoring.cluster.kubectl("-n monitoring rollout status statefulset/prometheus --timeout=180s")
    assert monitoring.pod()[0] != before
    assert eventually(lambda: monitoring.query("last_over_time(test_written[1h])") == ["42"], 60)


def test_the_rules_are_read(monitoring):
    def groups():
        return json.loads(monitoring.call("grafana", "/api/v1/rules").stdout)["data"]["groups"]

    def health():
        return {rule["name"]: rule["health"] for group in groups() for rule in group["rules"]}

    assert eventually(lambda: set(health().values()) == {"ok"}, 120), health()
    assert {"MeasuresMissing", "DiskAlmostFull", "CertificateNotRenewed", "FluxNotReady"} <= health().keys()


def test_the_rules_say_what_they_must(monitoring):
    """Plays the measures of rules.yaml, with the rules that the cluster runs."""
    monitoring.host.check_output(
        f"/usr/local/bin/k3s kubectl -n monitoring create configmap test --from-file=test.yaml=/dev/stdin <<'YAML'\n"
        f"{RULES.read_text()}\nYAML"
    )
    volumes = "jsonpath='{.spec.template.spec.volumes[?(@.name==\"config\")].configMap.name}'"
    config = monitoring.cluster.kubectl(f"-n monitoring get statefulset prometheus -o {volumes}")
    succeeded, said = monitoring.promtool("rules", ["test", "rules", "/files/test.yaml"], [config, "test"])
    assert succeeded, said


def test_the_state_of_flux_is_measured_for_alloy_only(monitoring):
    def measure(name):
        return monitoring.call(name, "/metrics", "kube-state-metrics", 8443)

    def ready():
        return [line for line in measure("alloy").stdout.splitlines() if 'name="prometheus"' in line]

    assert eventually(lambda: len(ready()) == 1 and 'ready="True"' in ready()[0], 60), measure("alloy")
    assert measure("grafana").rc != 0
    assert measure(None).rc != 0


def test_the_scheduled_jobs_are_measured(monitoring):
    monitoring.apply(SCHEDULED)

    def measures():
        lines = monitoring.call("alloy", "/metrics", "kube-state-metrics", 8443).stdout.splitlines()
        return {line.split("{")[0]: line.split()[-1] for line in lines if 'cronjob="scheduled"' in line}

    assert eventually(lambda: measures().get("kube_cronjob_spec_suspend") == "1", 60), measures()
    # Only what an alert uses.
    assert measures().keys() == {"kube_cronjob_created", "kube_cronjob_spec_suspend"}


def test_a_renewed_certificate_is_served_without_a_restart(monitoring):
    before, pod = monitoring.served(), monitoring.pod()
    monitoring.renew()
    # The kubelet takes up to two minutes to give a new secret to a running pod.
    assert eventually(lambda: monitoring.served() != before, 240)
    assert monitoring.call("grafana", "/-/ready").rc == 0
    assert monitoring.pod() == pod
