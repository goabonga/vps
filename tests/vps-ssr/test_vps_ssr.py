# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of the page in the cluster: a browser opens it through the gateway, and finds the api.

The browser is the Chrome or the Chromium of the machine that runs the tests.
"""

import base64
import json
import re
import shutil
import subprocess

import pytest
from served import eventually

IMAGE = (
    "registry.k8s.io/e2e-test-images/agnhost:2.53"
    "@sha256:99c6b4bb4a1e1df3f0b3752168c89358794d02258ebebc26bf21c29399011a85"
)
KUBECTL = "/usr/local/bin/k3s kubectl"
NAME = "vps.test"
OTHER_NAME = "www.vps.test"
API = "api.vps.test"
SERVICE = "ssr.vps.svc"
FILES = "/tmp/goabonga-vps-ssr-test"
# Another way to the pods of the ssr: what differs is what the gateway must check.
ROUTE = """
apiVersion: v1
kind: Service
metadata: {{name: {name}, namespace: vps}}
spec:
  selector: {{app.kubernetes.io/name: vps-ssr}}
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
# A pod that may call anything: only the policy of the ssr can stop it.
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


class Page:
    def __init__(self, cluster, directory):
        self.directory = directory
        self.cluster = cluster
        self.host = cluster.host
        jsonpath = "jsonpath='{.items[0].status.addresses[?(@.type==\"InternalIP\")].address}'"
        self.address = cluster.kubectl(f"get nodes -o {jsonpath}").strip("'")

    def apply(self, objects):
        self.host.check_output(f"{KUBECTL} apply -f - <<'YAML'\n{objects}\nYAML")

    def call(self, path="/", name=NAME, options=""):
        """The answer through the gateway, then its status."""
        url = f"https://{name}{path}"
        found = f"--resolve {name}:443:{self.address}"
        return self.host.run(f"curl -sk --max-time 5 {found} {options} -w '\\n%{{http_code}}' '{url}'").stdout.strip()

    def browse(self, name=NAME, scheme="https"):
        """The text that the script of the page shows in a browser, and what the browser says."""
        found = [shutil.which(program) for program in ("google-chrome", "chromium")]
        assert any(found), "this test needs Chrome or Chromium"
        command = [
            next(filter(None, found)),
            "--headless=new",
            "--disable-gpu",
            "--ignore-certificate-errors",
            f"--host-resolver-rules=MAP *.vps.test {self.address}, MAP vps.test {self.address}",
            f"--user-data-dir={self.directory}",
            "--enable-logging=stderr",
            # The time that the page has to call the api.
            "--virtual-time-budget=10000",
            "--dump-dom",
            f"{scheme}://{name}/",
        ]
        run = subprocess.run(command, capture_output=True, text=True, check=False, timeout=60)
        said = "\n".join(line for line in run.stderr.splitlines() if "CONSOLE" in line)
        print(run.stdout, said)
        shown = re.search(r'(?s)<div id="root">(.*?)<script', run.stdout)
        return re.sub(r"<[^>]*>", "", shown[1]).strip() if shown else "", said

    def pod(self):
        pods = self.cluster.get("-n vps pods -l app.kubernetes.io/name=vps-ssr")
        return next(pod for pod in pods if "deletionTimestamp" not in pod["metadata"])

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
        content = json.loads(self.cluster.kubectl("-n vps get secret ssr-tls -o json"))["data"]["tls.crt"]
        certificate = base64.b64decode(content).decode()
        return self.host.check_output(f"openssl x509 -noout -serial <<'PEM'\n{certificate}\nPEM")


@pytest.fixture(scope="module")
def page(cluster, run_components, internal_authority, tmp_path_factory):
    with run_components("vps-ssr", "vps-api", seconds=600):
        root = (internal_authority.directory / "root" / "root.crt").read_text()
        cluster.host.check_output(f"cat > {FILES} <<'PEM'\n{root}\nPEM")
        page = Page(cluster, tmp_path_factory.mktemp("browser"))
        # The gateway follows its routes a little after they are accepted.
        assert eventually(lambda: page.call().endswith("200")), page.call()
        assert eventually(lambda: page.call("/api/health", API).endswith("200")), page.call("/api/health", API)
        yield page
        cluster.host.check_output(f"rm {FILES}")


def test_the_page_only_calls_its_own_server(page):
    answer = page.call(options="-D -")
    assert answer.endswith("200")
    policy = re.search(r"(?im)^content-security-policy: (.*?)\r?$", answer)[1]
    assert re.match(r"default-src '(self|none)';", policy)
    assert policy.rstrip().endswith("connect-src 'self'")
    config = json.loads(re.search(r'<script id="app-config"[^>]*>(.*?)</script>', answer)[1])
    assert config["apiUrl"] == ""


def test_the_page_reaches_the_api_through_its_server(page):
    """The ssr asks the api, in mutual TLS, on the port that is for it."""
    for path in ("/api/version", "/api/health"):
        answer = page.call(path)
        assert answer.endswith("200")
        assert answer == page.call(path, API)


def test_a_browser_runs_the_page(page):
    shown, said = page.browse()
    assert shown, said
    assert "Refused" not in said and "blocked" not in said


def test_nobody_signs_in_before_the_owner_makes_the_secrets(page):
    """The page answers all the same."""
    ours = "-H 'Sec-Fetch-Site: same-origin' -H 'X-Vps-Page: 1'"
    assert page.call("/api/me", options=ours).endswith("401")
    assert page.call("/sign-in", options=ours).endswith("503")
    assert page.call().endswith("200")


def test_the_other_name_leads_to_the_page(page):
    answer = page.call("/a?b=c", OTHER_NAME, "-D - -o /dev/null")
    assert f"location: https://{NAME}:443/a?b=c" in answer
    assert answer.endswith("301")
    # A browser ends at the only address of the page, without the port.
    shown, said = page.browse(OTHER_NAME, scheme="http")
    assert shown, said


def test_the_gateway_checks_who_answers(page):
    """The same pod is refused under another name, and when another authority is expected."""
    page.host.check_output(
        f"openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -noenc -keyout /dev/null"
        f" -out {FILES}.other -days 2 -subj /CN=other 2>&1"
    )
    page.cluster.kubectl(f"-n vps create configmap other-ca --from-file=ca.crt={FILES}.other")
    page.host.check_output(f"rm {FILES}.other")
    routes = {
        "same": (SERVICE, "internal-ca"),
        "other-name": ("other.vps.svc", "internal-ca"),
        "other-authority": (SERVICE, "other-ca"),
    }
    for name, (hostname, authority) in routes.items():
        page.apply(ROUTE.format(name=name, hostname=hostname, authority=authority))

    def answers():
        return {name: page.call(name=f"{name}.vps.test").rsplit("\n", 1)[-1] for name in routes}

    wanted = {"same": "200", "other-name": "503", "other-authority": "503"}
    assert eventually(lambda: answers() == wanted), answers()


@pytest.mark.parametrize("namespace", ["vps", "default"])
def test_no_pod_calls_it_around_the_gateway(page, namespace):
    page.apply(CALLER.format(namespace=namespace, image=IMAGE))
    page.cluster.kubectl(f"-n {namespace} wait --for=condition=Ready pod/caller --timeout=120s")

    def connect(target):
        command = f"-n {namespace} exec caller -- /agnhost connect --timeout=5s {target}"
        run = page.host.run(f"{KUBECTL} {command}")
        return "open" if run.rc == 0 else run.stderr.split()[0]

    # The caller itself works: it reaches the API of Kubernetes.
    assert eventually(lambda: connect("kubernetes.default.svc:443") == "open", 30)
    address = page.pod()["status"]["podIP"]
    targets = [f"{SERVICE}:8000", f"{SERVICE}:8001", *(f"{address}:{port}" for port in (8443, 8444, 8000, 6060, 6061))]
    assert {target: connect(target) for target in targets} == dict.fromkeys(targets, "TIMEOUT")


def test_nothing_answers_in_clear(page):
    """Asked from the node, which no network policy stops."""
    address = page.pod()["status"]["podIP"]
    assert page.serial(), "the node does not reach the pod"
    assert page.host.run(f"curl -s --max-time 5 http://{address}:8000/health").rc == 7  # refused
    assert "ok" not in page.host.run(f"curl -s --max-time 5 http://{address}:8443/health").stdout


def test_a_renewed_certificate_is_served(page):
    before, pod = page.serial(), page.pod()["metadata"]["uid"]
    assert before == page.wanted()
    status = json.dumps({"status": {"conditions": [{"type": "Issuing", "status": "True", "reason": "Test"}]}})
    page.cluster.kubectl(f"-n vps patch certificate ssr --subresource=status --type=merge -p '{status}'")
    assert eventually(lambda: page.wanted() != before)
    lost = []

    def served():
        answer = page.call()
        if not answer.endswith("200"):
            lost.append(answer)
        return page.serial() == page.wanted()

    # The kubelet writes the new files within two minutes, the sidecar reads them every minute.
    assert eventually(served, 240)
    assert not lost
    assert page.call().endswith("200")
    assert page.pod()["metadata"]["uid"] == pod, "the pod was replaced"
