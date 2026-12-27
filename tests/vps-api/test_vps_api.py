# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of the api in the cluster: only the gateway calls it, in TLS, and checks who answers."""

import base64
import json
import time

import pytest
from served import eventually

IMAGE = (
    "registry.k8s.io/e2e-test-images/agnhost:2.53"
    "@sha256:99c6b4bb4a1e1df3f0b3752168c89358794d02258ebebc26bf21c29399011a85"
)
KUBECTL = "/usr/local/bin/k3s kubectl"
NAME = "api.vps.test"
SERVICE = "api.vps.svc"
FILES = "/tmp/goabonga-vps-api-test"
# Another way to the pods of the api: what differs is what the gateway must check.
ROUTE = """
apiVersion: v1
kind: Service
metadata: {{name: {name}, namespace: vps}}
spec:
  selector: {{app.kubernetes.io/name: vps-api}}
  ports: [{{port: 8000, targetPort: https}}]
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata: {{name: {name}, namespace: vps}}
spec:
  parentRefs: [{{name: public, namespace: gateway}}]
  hostnames: [{name}.vps.test]
  rules: [{{backendRefs: [{{name: {name}, port: 8000}}]}}]
---
apiVersion: gateway.networking.k8s.io/v1
kind: BackendTLSPolicy
metadata: {{name: {name}, namespace: vps}}
spec:
  targetRefs: [{{group: "", kind: Service, name: {name}}}]
  validation:
    hostname: {hostname}
    caCertificateRefs: [{{group: "", kind: ConfigMap, name: {authority}}}]
"""
# A pod that may call anything: only the policy of the api can stop it.
CALLER = """
apiVersion: v1
kind: Pod
metadata: {{name: caller, namespace: {namespace}, labels: {{app: caller}}}}
spec:
  securityContext: {{runAsNonRoot: true, runAsUser: 65532, seccompProfile: {{type: RuntimeDefault}}}}
  containers:
    - name: caller
      image: {image}
      args: [pause]
      securityContext: {{allowPrivilegeEscalation: false, capabilities: {{drop: [ALL]}}}}
---
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: {{name: caller, namespace: {namespace}}}
spec:
  podSelector: {{matchLabels: {{app: caller}}}}
  policyTypes: [Egress]
  egress: [{{}}]
"""


class Api:
    def __init__(self, cluster):
        self.cluster = cluster
        self.host = cluster.host
        jsonpath = "jsonpath='{.items[0].status.addresses[?(@.type==\"InternalIP\")].address}'"
        self.address = cluster.kubectl(f"get nodes -o {jsonpath}").strip("'")

    def apply(self, objects):
        self.host.check_output(f"{KUBECTL} apply -f - <<'YAML'\n{objects}\nYAML")

    def call(self, path="/api/version", name=NAME, options=""):
        """The answer through the gateway, then its status."""
        url = f"https://{name}{path}"
        found = f"--resolve {name}:443:{self.address}"
        return self.host.run(f"curl -sk --max-time 5 {found} {options} -w '\\n%{{http_code}}' {url}").stdout.strip()

    def pod(self):
        pods = self.cluster.get("-n vps pods -l app.kubernetes.io/name=vps-api")
        return next(pod for pod in pods if "deletionTimestamp" not in pod["metadata"])

    def life(self):
        """Changes when the pod is replaced, or a container restarted."""
        pod = self.pod()
        return pod["metadata"]["uid"], [status["restartCount"] for status in pod["status"]["containerStatuses"]]

    def ready(self):
        return all(status["ready"] for status in self.pod()["status"]["containerStatuses"])

    def serial(self):
        """The serial number of the certificate that the pod serves, once checked."""
        command = (
            f"openssl s_client -connect {self.pod()['status']['podIP']}:8443 -servername {SERVICE}"
            f" -verify_hostname {SERVICE} -CAfile {FILES} -verify_return_error < /dev/null 2>/dev/null"
            " | openssl x509 -noout -serial"
        )
        return self.host.run(command).stdout.strip()

    def wanted(self):
        """The serial number of the certificate that cert-manager holds."""
        content = json.loads(self.cluster.kubectl("-n vps get secret api-tls -o json"))["data"]["tls.crt"]
        certificate = base64.b64decode(content).decode()
        return self.host.check_output(f"openssl x509 -noout -serial <<'PEM'\n{certificate}\nPEM")


@pytest.fixture(scope="module")
def api(cluster, run_components, internal_authority):
    with run_components("vps-api", seconds=900):
        root = (internal_authority.directory / "root" / "root.crt").read_text()
        cluster.host.check_output(f"cat > {FILES} <<'PEM'\n{root}\nPEM")
        api = Api(cluster)
        # The gateway follows its routes a little after they are accepted.
        assert eventually(lambda: api.call().endswith("200")), api.call()
        yield api
        cluster.host.check_output(f"rm {FILES}")


def test_it_answers_with_its_version(api):
    body, status = api.call().rsplit("\n", 1)
    labels = api.pod()["metadata"]["labels"]
    assert status == "200"
    assert json.loads(body) == {"name": "vps-api", "version": labels["app.kubernetes.io/version"]}


def test_only_the_page_may_call_it_from_a_browser(api):
    def allowed(origin):
        answer = api.call(options=f"-H 'Origin: {origin}' -D - -o /dev/null").lower()
        return f"access-control-allow-origin: {origin}" in answer

    assert allowed("https://vps.test")
    assert not allowed("https://example.com")


def test_the_gateway_checks_who_answers(api):
    """The same pod is refused under another name, and when another authority is expected."""
    api.host.check_output(
        f"openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -noenc -keyout /dev/null"
        f" -out {FILES}.other -days 2 -subj /CN=other 2>&1"
    )
    api.cluster.kubectl(f"-n vps create configmap other-ca --from-file=ca.crt={FILES}.other")
    api.host.check_output(f"rm {FILES}.other")
    routes = {
        "same": (SERVICE, "internal-ca"),
        "other-name": ("other.vps.svc", "internal-ca"),
        "other-authority": (SERVICE, "other-ca"),
    }
    for name, (hostname, authority) in routes.items():
        api.apply(ROUTE.format(name=name, hostname=hostname, authority=authority))

    def answers():
        return {name: api.call(name=f"{name}.vps.test").rsplit("\n", 1)[-1] for name in routes}

    wanted = {"same": "200", "other-name": "503", "other-authority": "503"}
    assert eventually(lambda: answers() == wanted), answers()


@pytest.mark.parametrize("namespace", ["vps", "default"])
def test_no_pod_calls_it_around_the_gateway(api, namespace):
    api.apply(CALLER.format(namespace=namespace, image=IMAGE))
    api.cluster.kubectl(f"-n {namespace} wait --for=condition=Ready pod/caller --timeout=120s")

    def connect(target):
        command = f"-n {namespace} exec caller -- /agnhost connect --timeout=5s {target}"
        run = api.host.run(f"{KUBECTL} {command}")
        return "open" if run.rc == 0 else run.stderr.split()[0]

    # The caller itself works: it reaches the API of Kubernetes.
    assert eventually(lambda: connect("kubernetes.default.svc:443") == "open", 30)
    address = api.pod()["status"]["podIP"]
    targets = ["api.vps.svc:8000", "api.vps.svc:8001", *(f"{address}:{port}" for port in (8443, 8444, 8000, 6060, 6061))]
    assert {target: connect(target) for target in targets} == dict.fromkeys(targets, "TIMEOUT")


def test_nothing_answers_in_clear(api):
    """Asked from the node, which no network policy stops."""
    address = api.pod()["status"]["podIP"]
    assert api.serial(), "the node does not reach the pod"
    assert api.host.run(f"curl -s --max-time 5 http://{address}:8000/api/health").rc == 7  # refused
    assert "ok" not in api.host.run(f"curl -s --max-time 5 http://{address}:8443/api/health").stdout


def test_a_renewed_certificate_is_served(api):
    before, pod = api.serial(), api.pod()["metadata"]["uid"]
    assert before == api.wanted()
    status = json.dumps({"status": {"conditions": [{"type": "Issuing", "status": "True", "reason": "Test"}]}})
    api.cluster.kubectl(f"-n vps patch certificate api --subresource=status --type=merge -p '{status}'")
    assert eventually(lambda: api.wanted() != before)
    lost = []

    def served():
        answer = api.call()
        if not answer.endswith("200"):
            lost.append(answer)
        return api.serial() == api.wanted()

    # The kubelet writes the new files within two minutes, the sidecar reads them every minute.
    assert eventually(served, 240)
    assert not lost
    assert api.call().endswith("200")
    assert api.pod()["metadata"]["uid"] == pod, "the pod was replaced"


def test_it_waits_for_its_database_without_a_restart(api):
    """It is not ready, but the gateway still calls it: Cilium keeps the last pod of a service."""
    before = api.life()
    assert json.loads(api.call("/api/ready").rsplit("\n", 1)[0]) == {"status": "ok"}
    # Flux would start it again.
    suspend = "-n flux-system patch kustomization {} --type=merge -p '{{\"spec\": {{\"suspend\": {}}}}}'"
    hibernate = "-n postgresql annotate --overwrite cluster postgresql cnpg.io/hibernation={}"
    for name in ("cluster", "postgresql"):
        api.cluster.kubectl(suspend.format(name, "true"))
    api.cluster.kubectl(hibernate.format("on"))
    try:
        assert eventually(lambda: not api.ready(), 180)
        assert api.call("/api/ready").endswith("503")
        assert api.call().endswith("200")
        # Longer than what the liveness probe takes to restart a container: 3 times 30 s.
        time.sleep(120)
        assert api.life() == before
    finally:
        api.cluster.kubectl(hibernate.format("off"))
        for name in ("cluster", "postgresql"):
            api.cluster.kubectl(suspend.format(name, "false"))
    assert eventually(lambda: api.call("/api/ready").endswith("200"), 240), api.call("/api/ready")
    assert api.life() == before
