# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of Alloy: what it collects reaches Loki and Prometheus, and nothing is lost."""

import itertools
import json
import time
from urllib.parse import quote

import pytest
from served import eventually

FILES = "/root/goabonga-vps-alloy-test"
KUBECTL = "/usr/local/bin/k3s kubectl"
SUSPEND = '{"spec": {"suspend": true}}'
# Writes a line each second.
WRITER = """
apiVersion: v1
kind: Pod
metadata: {name: writer, namespace: default}
spec:
  terminationGracePeriodSeconds: 1
  containers:
    - name: writer
      image: docker.io/library/busybox:1.37.0
      command: [sh, -c, "i=0; while true; do i=$((i+1)); echo line-$i; sleep 1; done"]
"""
# Ends at once, as a copy of a small database does.
COPY = """
apiVersion: v1
kind: Pod
metadata: {name: copy, namespace: openbao}
spec:
  restartPolicy: Never
  automountServiceAccountToken: false
  securityContext: {runAsNonRoot: true, runAsUser: 1000, seccompProfile: {type: RuntimeDefault}}
  containers:
    - name: snapshot
      image: docker.io/library/busybox:1.37.0
      command: [echo, "copied bytes=12345"]
      securityContext: {allowPrivilegeEscalation: false, capabilities: {drop: [ALL]}}
"""
# Writes what ghostunnel does when the kubelet checks its port, then when it refuses a client.
PROBED = """
apiVersion: v1
kind: Pod
metadata: {name: probed, namespace: default}
spec:
  restartPolicy: Never
  containers:
    - name: mtls-probed
      image: docker.io/library/busybox:1.37.0
      command:
        - printf
        - '[1] 2026/12/27 18:49:35.654980 error on TLS handshake from 10.42.0.14:%s\\n'
        - '57780: EOF'
        - '57781: tls: failed to verify certificate: x509: certificate signed by unknown authority'
"""
# The test asks Loki and Prometheus what they have as grafana does.
READER = """
apiVersion: cert-manager.io/v1
kind: Certificate
metadata: {name: alloytest, namespace: monitoring}
spec:
  secretName: alloytest
  duration: 24h
  renewBefore: 8h
  commonName: grafana.monitoring.svc
  dnsNames: [grafana.monitoring.svc]
  usages: [client auth]
  privateKey: {algorithm: ECDSA, size: 256, rotationPolicy: Always}
  issuerRef: {group: certmanager.step.sm, kind: StepClusterIssuer, name: internal}
"""


class Monitoring:
    def __init__(self, cluster):
        self.cluster = cluster
        self.host = cluster.host

    def apply(self, manifest):
        self.host.check_output(f"{KUBECTL} apply -f - <<'YAML'\n{manifest}\nYAML")

    def show(self, name):
        """Gives Alloy the certificate of another name of the internal authority, or its own."""
        name = f"{name}.monitoring.svc"
        patch = json.dumps({"spec": {"commonName": name, "dnsNames": [name]}})
        self.cluster.kubectl(f"-n monitoring patch certificate alloy --type=merge -p '{patch}'")

    def ask(self, service, port, path):
        address = self.cluster.kubectl(f"-n monitoring get service {service} -o jsonpath='{{.spec.clusterIP}}'")
        target = f"{service}.monitoring.svc:{port}"
        run = self.host.run(
            f"curl -sS --fail --max-time 20 --cacert {FILES}/ca.crt --cert {FILES}/tls.crt --key {FILES}/tls.key"
            f" --resolve {target}:{address} 'https://{target}{path}'"
        )
        return json.loads(run.stdout)["data"] if run.rc == 0 else None

    def scale(self, replicas, *names):
        for name in names:
            self.cluster.kubectl(f"-n monitoring scale statefulset {name} --replicas={replicas}")
            self.cluster.kubectl(f"-n monitoring rollout status statefulset {name} --timeout=180s")

    def times(self, series, since):
        """When each measure of a series was taken, from a time on."""
        found = self.ask("prometheus", 9090, f"/api/v1/query?query={quote(series + '[30m]')}")
        return [at for at, _ in found["result"][0]["values"] if at >= since] if found and found["result"] else []

    def query(self, expression):
        """The last value of each series, with its labels."""
        found = self.ask("prometheus", 9090, f"/api/v1/query?query={quote(expression)}")
        return [(item["metric"], float(item["value"][1])) for item in (found or {}).get("result", [])]

    def lines(self, selector):
        path = f"/loki/api/v1/query_range?query={quote(selector)}&since=2h&limit=5000"
        found = self.ask("loki", 3100, path)
        return [line for stream in (found or {}).get("result", []) for _, line in stream["values"]]

    def numbers(self):
        """The numbers of the lines of the writer that Loki has."""
        return {int(line.removeprefix("line-")) for line in self.lines('{container="writer"}')}

    def written(self):
        return int(self.cluster.kubectl("logs writer --tail=1").removeprefix("line-"))

    def has_everything(self, seconds=180):
        """Waits for the last line, then looks for all those before it."""
        last = self.written()
        assert eventually(lambda: last in self.numbers(), seconds)
        return set(range(1, last + 1)) <= self.numbers()

    def alloy(self):
        pod = json.loads(self.cluster.kubectl("-n monitoring get pod alloy-0 -o json"))
        return pod["metadata"]["uid"], pod["status"]["containerStatuses"][0]["restartCount"]


@pytest.fixture(scope="module")
def monitoring(cluster, run_components):
    monitoring = Monitoring(cluster)
    host = cluster.host
    try:
        with run_components("alloy", seconds=900):
            # The tests change what they applied: Flux must not put it back in the middle.
            for name in ("alloy", "loki", "prometheus"):
                cluster.kubectl(f"-n flux-system patch kustomization {name} --type=merge -p '{SUSPEND}'")
            monitoring.apply(WRITER)
            monitoring.apply(READER)
            host.check_output(f"mkdir -m 700 {FILES}")
            assert eventually(lambda: host.run(f"{KUBECTL} -n monitoring get secret alloytest").rc == 0, 120)
            for key in ("tls.crt", "tls.key"):
                jsonpath = "jsonpath='{.data." + key.replace(".", "\\.") + "}'"
                cluster.kubectl(f"-n monitoring get secret alloytest -o {jsonpath} | base64 -d > {FILES}/{key}")
            jsonpath = "jsonpath='{.data.ca\\.crt}'"
            cluster.kubectl(f"-n monitoring get configmap internal-ca -o {jsonpath} > {FILES}/ca.crt")
            yield monitoring
    finally:
        # Shown by pytest when a test fails.
        for command in (
            "get pods,pvc -o wide",
            "get events",
            "logs alloy-0 --tail=60",
            "exec alloy-0 -- grep -E '^(anon|file|inactive_file) ' /sys/fs/cgroup/memory.stat",
        ):
            print(host.run(f"{KUBECTL} -n monitoring {command}").stdout[-6000:])
        host.run(f"rm -r {FILES}")


def test_the_lines_of_a_pod_arrive(monitoring):
    assert eventually(lambda: 1 in monitoring.numbers(), 120)
    selector = '{container="writer"}'
    streams = monitoring.ask("loki", 3100, f"/loki/api/v1/series?since=1h&match%5B%5D={quote(selector)}")
    # Few labels: the name of the pod changes too often to be one, but it can be asked.
    assert [set(stream) - {"service_name"} for stream in streams] == [{"container", "job", "namespace"}]
    assert monitoring.lines(selector + ' | pod="writer"')


def test_only_the_refusals_of_ghostunnel_arrive(monitoring):
    monitoring.apply(PROBED)
    selector = '{container="mtls-probed"}'
    assert eventually(lambda: monitoring.lines(selector), 120)
    # Both are in one stream, in their order: the first one would be there too.
    (line,) = monitoring.lines(selector)
    assert "certificate signed by unknown authority" in line


def test_the_size_of_a_backup_is_measured(monitoring):
    monitoring.cluster.kubectl("get namespace openbao || /usr/local/bin/k3s kubectl create namespace openbao")
    monitoring.apply(COPY)
    name = "loki_process_custom_backup_size_bytes"
    assert eventually(lambda: [value for _, value in monitoring.query(name)] == [12345.0], 240)
    assert "pod" not in monitoring.query(name)[0][0]


def test_the_journal_of_the_system_arrives(monitoring):
    monitoring.host.check_output("logger --tag alloytest a line of the system")
    assert eventually(lambda: "a line of the system" in monitoring.lines('{job="journal"} |= "of the system"'), 60)
    assert monitoring.lines('{job="journal", unit="k3s"}')


def test_the_measures_arrive(monitoring):
    wanted = {
        ("server", "node_memory_MemAvailable_bytes"),
        ("server", "node_filesystem_avail_bytes"),
        ("containers", "container_memory_working_set_bytes"),
        ("containers", "container_network_receive_bytes_total"),
        ("containers", "node_network_receive_bytes_total"),
        ("kubelet", "kubelet_running_pods"),
        ("kustomize-controller", "controller_runtime_reconcile_total"),
        ("kustomize-controller", "gotk_reconcile_duration_seconds_bucket"),
        ("kustomize-controller", "workqueue_depth"),
        ("cilium-agent", "cilium_endpoint_state"),
        ("cert-manager-controller", "certmanager_certificate_renewal_timestamp_seconds"),
        ("cert-manager-approver-policy", "certmanager_approverpolicy_certificaterequests_approval"),
        ("cilium-envoy", "envoy_http_downstream_rq_xx"),
        ("coredns", "coredns_dns_responses_total"),
        # These ask for the certificate of Alloy.
        ("prometheus", "prometheus_tsdb_head_series"),
        ("kube-state-metrics", "gotk_resource_info"),
        ("loki", "loki_ingester_memory_streams"),
        ("alloy", "loki_write_sent_entries_total"),
    }

    def found():
        counts = monitoring.query('count by (job, __name__) ({__name__=~".+"})')
        return {(labels.get("job"), labels.get("__name__")): int(count) for labels, count in counts}

    eventually(lambda: wanted <= found().keys(), 240)
    series = found()
    for (job, name), count in sorted(series.items(), key=str):
        print(count, job, name)
    print("series:", sum(series.values()))
    assert wanted <= series.keys()
    # Every target answers.
    assert monitoring.query("up == 0") == []
    assert sum(series.values()) < 1500


def test_only_alloy_reads_the_measures_of_cert_manager(monitoring):
    """They are in clear: a policy keeps the others out."""
    selector = "-l app.kubernetes.io/name=cert-manager -o jsonpath='{.items[0].status.podIP}'"
    address = monitoring.cluster.kubectl(f"-n cert-manager get pods {selector}")
    read = f"{KUBECTL} exec writer -- wget -q -T 10 -O /dev/null"
    assert monitoring.host.run(f"{read} http://kube-dns.kube-system.svc.cluster.local:9153/metrics").rc == 0
    assert monitoring.host.run(f"{read} http://{address}:9402/metrics").rc != 0

    def answers():
        return {labels["job"]: value for labels, value in monitoring.query('up{namespace="cert-manager"}')}

    # Alloy may not have read all of them yet.
    eventually(lambda: len(found := answers()) == 5 and set(found.values()) == {1}, 240)
    found = answers()
    assert len(found) == 5 and set(found.values()) == {1}, found


def test_measures_the_whole_server(monitoring):
    """Alloy is in a container: what it reads there must be what the server has."""
    memory = int(monitoring.host.check_output("awk '/^MemTotal/ {print $2 * 1024}' /proc/meminfo"))
    disk = int(monitoring.host.check_output("df --block-size=1 --output=size / | tail -1"))
    assert [value for _, value in monitoring.query("node_memory_MemTotal_bytes")] == [memory]
    assert [value for _, value in monitoring.query("node_filesystem_size_bytes")] == [disk]


def test_nothing_arrives_with_another_name_nor_is_lost(monitoring):
    """Alloy also uses the files of a new certificate each time, without a restart."""
    pod = monitoring.alloy()
    monitoring.show("stranger")

    def stopped():
        before = max(monitoring.numbers())
        time.sleep(15)
        return max(monitoring.numbers()) == before

    assert eventually(stopped, 300)
    monitoring.show("alloy")
    assert monitoring.has_everything(300)
    assert eventually(lambda: monitoring.query("time() - timestamp(node_load1) < 90"), 180)
    assert monitoring.alloy() == pod


def test_nothing_is_lost_when_a_receiver_or_alloy_restarts(monitoring):
    start = time.time()
    monitoring.scale(0, "loki", "prometheus")
    # Longer than what Alloy keeps in its memory, and two measures at least.
    time.sleep(150)
    monitoring.scale(1, "loki", "prometheus")
    assert monitoring.has_everything()
    back = time.time()
    assert eventually(lambda: monitoring.times("node_load1", back), 180)
    times = monitoring.times("node_load1", start)
    # One measure every 60 seconds, also while Prometheus was away.
    assert max(after - before for before, after in itertools.pairwise(times)) < 90
    monitoring.cluster.kubectl("-n monitoring delete pod alloy-0")
    monitoring.cluster.kubectl("-n monitoring rollout status statefulset alloy --timeout=120s")
    assert monitoring.has_everything()


def test_stays_within_its_memory(monitoring):
    used = monitoring.query('max_over_time(container_memory_working_set_bytes{container!=""}[30m])')
    for labels, value in sorted(used, key=lambda item: item[0]["container"]):
        print(int(value) >> 20, "MiB", labels["namespace"], labels["container"])
    alloy = [value for labels, value in used if labels["container"] == "alloy"]
    # Its data (GOMEMLIMIT) and a part of its program: far from its limit of 512 MiB.
    assert alloy and max(alloy) < 400 << 20
    assert monitoring.alloy()[1] == 0
