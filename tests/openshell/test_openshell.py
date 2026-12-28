# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of OpenShell and of the sandboxes: who commands it, and what leaves a sandbox."""

import json

import pytest
from served import eventually

KUBECTL = "/usr/local/bin/k3s kubectl"
WORK = "/root/goabonga-vps-openshell-test"
FORWARD = "goabonga-vps-openshell-test"
RELEASE = "https://github.com/ai-openshell/openshell/releases/download/v0.1.14"
CLI = f"{RELEASE}/openshell-x86_64-unknown-linux-musl.tar.gz"
CLI_SHA256 = "227cdf8cc2f02441002e8a4d5a85292acc2ee2dc83446233e6f14f57f64dbfbb"
PORT = 18080
GATEWAY = f"https://127.0.0.1:{PORT}"
TELEMETRY = "events.telemetry.data.nvidia.com"
IMAGE = (
    "registry.k8s.io/e2e-test-images/agnhost:2.53"
    "@sha256:99c6b4bb4a1e1df3f0b3752168c89358794d02258ebebc26bf21c29399011a85"
)


class OpenShell:
    def __init__(self, cluster):
        self.cluster = cluster
        self.host = cluster.host

    def run(self, command):
        """A command of the owner, from the server."""
        self.wait()
        done = self.host.run(f"HOME={WORK} XDG_CONFIG_HOME={WORK}/config {WORK}/openshell {command}")
        print(f"$ openshell {command}\n{done.stdout}{done.stderr}")
        return done

    def call(self, client, method="GetCurrentUser"):
        """Calls the API with a certificate, or without any: the status of gRPC, None when nothing answers."""
        certificate = f"--cert {WORK}/{client}/tls.crt --key {WORK}/{client}/tls.key" if client else ""
        done = self.host.run(
            f"head -c 5 /dev/zero | curl -sS --http2 --max-time 10 --cacert {WORK}/owner/ca.crt {certificate}"
            " -H 'content-type: application/grpc' -H 'te: trailers' --data-binary @- -o /dev/null -D -"
            f" {GATEWAY}/openshell.v1.OpenShell/{method}"
        )
        lines = done.stdout.lower().splitlines()
        status = [line.split(":")[1].strip() for line in lines if line.startswith("grpc-status:")]
        return int(status[0]) if status else None

    def wait(self):
        """The port-forward stops when a connection is refused, and systemd starts it again."""
        assert eventually(lambda: self.call("owner") == 0, 60), "the gateway does not answer"

    def pods(self, role):
        return self.cluster.get(f"-n sandboxes pods -l openshell.ai/boundary-role={role}")

    def probe(self, namespace, name, labels):
        """A pod with these labels, as strict as its namespace wants."""
        container = {
            "name": "probe",
            "image": IMAGE,
            "args": ["pause"],
            "securityContext": {
                "allowPrivilegeEscalation": False,
                "capabilities": {"drop": ["ALL"]},
            },
            "resources": {"requests": {"memory": "16Mi"}, "limits": {"memory": "64Mi"}},
        }
        spec = {
            "terminationGracePeriodSeconds": 0,
            "automountServiceAccountToken": False,
            "securityContext": {
                "runAsNonRoot": True,
                "runAsUser": 1000,
                "seccompProfile": {"type": "RuntimeDefault"},
            },
            # As the gateway: a name is asked as it is written.
            "dnsConfig": {"options": [{"name": "ndots", "value": "1"}]},
            "containers": [container],
        }
        pod = {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {"name": name, "labels": labels},
            "spec": spec,
        }
        self.host.check_output(f"echo '{json.dumps(pod)}' | {KUBECTL} -n {namespace} apply -f -")
        self.cluster.kubectl(f"-n {namespace} wait pod/{name} --for=condition=Ready --timeout=120s")

    def reaches(self, namespace, name, address):
        done = self.host.run(f"{KUBECTL} -n {namespace} exec {name} -- /agnhost connect {address} --timeout=4s")
        print(f"{namespace}/{name} -> {address}: {done.stdout}{done.stderr or 'reached'}")
        return done.rc == 0

    def memory(self):
        """What the pods of both components really use, in MiB."""
        (node,) = self.cluster.get("nodes")
        path = f"/api/v1/nodes/{node['metadata']['name']}/proxy/stats/summary"
        return {
            f"{pod['podRef']['namespace']}/{pod['podRef']['name']}": round(pod["memory"]["workingSetBytes"] / 2**20, 1)
            for pod in json.loads(self.cluster.kubectl(f"get --raw {path}"))["pods"]
            if pod["podRef"]["namespace"] in ("agent-sandbox", "openshell", "sandboxes") and "memory" in pod
        }


@pytest.fixture(scope="module")
def openshell(cluster, run_components):
    host = cluster.host
    host.check_output(f"mkdir -m 700 {WORK}")
    try:
        with run_components("openshell", seconds=900):
            clients = (
                ("openshell", "owner-tls", "owner"),
                ("sandboxes", "openshell-client-tls", "sandbox"),
            )
            for namespace, secret, name in clients:
                host.check_output(f"mkdir {WORK}/{name}")
                for file in ("ca.crt", "tls.crt", "tls.key"):
                    path = file.replace(".", "\\.")
                    read = f"{KUBECTL} -n {namespace} get secret {secret} -o jsonpath='{{.data.{path}}}'"
                    host.check_output(f"{read} | base64 -d > {WORK}/{name}/{file}")
            # What the documentation tells the owner to do.
            place = f"{WORK}/config/openshell/gateways/test"
            host.check_output(f"mkdir -p {place} && cp -r {WORK}/owner {place}/mtls")
            host.check_output(f"curl -sSfL --retry 3 -o {WORK}/cli.tar.gz {CLI}")
            host.check_output(f"echo '{CLI_SHA256}  {WORK}/cli.tar.gz' | sha256sum --check")
            host.check_output(f"tar -xzf {WORK}/cli.tar.gz -C {WORK} openshell")
            host.check_output(
                f"systemd-run --quiet --collect --unit={FORWARD} -p Restart=always -p RestartSec=1"
                f" {KUBECTL} -n openshell port-forward service/openshell {PORT}:8080"
            )
            openshell = OpenShell(cluster)
            added = openshell.run(f"gateway add {GATEWAY} --local --name test")
            assert added.rc == 0, added.stderr
            yield openshell
    finally:
        # Shown by pytest when a test fails.
        for command in (
            "-n sandboxes describe pods,resourcequota",
            "-n sandboxes get events --sort-by .lastTimestamp",
            "-n sandboxes get sandboxes.agents.x-k8s.io,networkpolicies,pvc -o wide",
            "-n agent-sandbox logs deployment/agent-sandbox-controller --tail=40",
            "-n openshell describe pods",
            "-n openshell logs statefulset/openshell --tail=80",
            "-n sandboxes logs -l openshell.ai/boundary-role --all-containers --prefix --tail=40",
        ):
            print(host.run(f"{KUBECTL} {command}").stdout)
        host.run(f"systemctl stop {FORWARD}")
        host.check_output(f"rm -r {WORK}")


@pytest.fixture(scope="module")
def sandbox(openshell):
    """A sandbox with the image and the policy that it gets when nobody chooses."""
    done = openshell.run("sandbox create --name first --no-tty --detach -- sleep infinity")
    assert done.rc == 0, done.stderr
    assert eventually(lambda: openshell.run("sandbox exec -n first --no-tty -- true").rc == 0, 180)
    return "first"


@pytest.fixture(scope="module")
def probes(openshell, sandbox):
    """Pods that try the network: the image of a sandbox has no tool for this."""
    openshell.probe("sandboxes", "supervisor", {"openshell.ai/component": "supervisor"})
    openshell.probe("sandboxes", "other", {})
    openshell.probe("openshell", "gateway", {"app.kubernetes.io/name": "openshell"})
    return openshell


def test_a_caller_without_a_certificate_is_refused(openshell):
    """16 is the status "unauthenticated" of gRPC."""
    openshell.wait()
    assert openshell.call(None) == 16
    assert openshell.call(None, "ListSandboxes") == 16
    assert openshell.call("owner") == 0


def test_the_certificate_next_to_the_sandboxes_commands_nothing(openshell):
    openshell.wait()
    assert openshell.call("sandbox") != 0


def test_a_sandbox_runs_a_command(openshell, sandbox):
    done = openshell.run(f"sandbox exec -n {sandbox} --no-tty -- sh -c 'echo $((40 + 2)) && id -u'")
    assert done.rc == 0
    # The user that OpenShell gives to the agents in Kubernetes, when nobody chooses.
    assert done.stdout.split() == ["42", "10001"]


def test_what_a_sandbox_uses_is_known(openshell, sandbox, pytestconfig):
    """Shown in the log of the ci, also when the test passes: the server has little memory left."""

    def used():
        found = openshell.memory()
        return found if len(found) >= 4 and all(found.values()) else None

    assert eventually(used, 120), openshell.memory()
    terminal = pytestconfig.pluginmanager.get_plugin("terminalreporter")
    terminal.write_line("\nMEASURED memory with one idle sandbox, in MiB: " + json.dumps(openshell.memory()))


def test_a_sandbox_has_limits_and_no_access_to_the_cluster(openshell, sandbox):
    for role in ("workload", "supervisor"):
        (pod,) = openshell.pods(role)
        assert pod["spec"]["automountServiceAccountToken"] is False
        assert all("memory" in container["resources"]["limits"] for container in pod["spec"]["containers"])
    # The gateway and its keys are in another namespace.
    names = {item["metadata"]["name"] for item in openshell.cluster.get("-n sandboxes secrets")}
    assert not {name for name in names if "jwt" in name or "encryption" in name or "owner" in name}


def test_a_sandbox_has_no_direct_way_out(openshell, sandbox):
    """From the container of the agent, without the programs of OpenShell in between."""
    (pod,) = openshell.pods("workload")
    inside = f"{KUBECTL} -n sandboxes exec {pod['metadata']['name']} -c agent --"
    service = openshell.cluster.kubectl("-n openshell get service openshell -o jsonpath={.spec.clusterIP}")
    assert openshell.host.run(f"{inside} bash -c true").rc == 0
    for address, port in (
        ("1.1.1.1", 443),
        ("8.8.8.8", 53),
        ("10.43.0.1", 443),
        (service, 8080),
    ):
        assert openshell.host.run(f"{inside} timeout 4 bash -c 'exec 3<>/dev/tcp/{address}/{port}'").rc != 0, address


def test_a_supervisor_reaches_the_web_and_the_gateway_only(probes):
    node = probes.cluster.get("nodes")[0]["status"]["addresses"][0]["address"]
    source = probes.cluster.kubectl("-n flux-system get service source-controller -o jsonpath={.spec.clusterIP}")
    assert eventually(lambda: probes.reaches("sandboxes", "supervisor", "github.com:443"), 30)
    assert probes.reaches("sandboxes", "supervisor", "openshell.openshell.svc.cluster.local:8080")
    for address in (
        "10.43.0.1:443",
        f"{node}:6443",
        f"{node}:22",
        f"{source}:80",
        "github.com:22",
    ):
        assert not probes.reaches("sandboxes", "supervisor", address), address


def test_any_other_pod_of_the_sandboxes_reaches_nothing(probes):
    for address in ("1.1.1.1:443", "10.43.0.1:443", "10.43.0.10:53"):
        assert not probes.reaches("sandboxes", "other", address), address


def test_the_telemetry_has_its_way_out_and_only_this_one(probes):
    """Only a connection: this sends nothing."""
    (gateway,) = probes.cluster.get("-n openshell statefulsets")
    variables = {one["name"]: one.get("value") for one in gateway["spec"]["template"]["spec"]["containers"][0]["env"]}
    assert variables["OPENSHELL_TELEMETRY_ENABLED"] == "true"
    assert eventually(lambda: probes.reaches("openshell", "gateway", f"{TELEMETRY}:443"), 30)
    for address in (f"{TELEMETRY}:80", "github.com:443", "1.1.1.1:443"):
        assert not probes.reaches("openshell", "gateway", address), address


def test_the_gateway_finds_the_telemetry(openshell, sandbox):
    """It made a sandbox, and counts it: the network gave it the address of the only name that it may ask for."""
    labels = "app.kubernetes.io/instance=openshell,app.kubernetes.io/name=openshell"
    (pod,) = openshell.cluster.get(f"-n openshell pods -l {labels}")
    name = pod["metadata"]["name"]
    endpoint = openshell.cluster.kubectl(f"-n openshell get ciliumendpoint {name} -o jsonpath={{.status.id}}")
    listed = "-n kube-system exec daemonset/cilium -c cilium-agent -- cilium-dbg fqdn cache list -o json"

    def asked():
        cache = json.loads(openshell.cluster.kubectl(listed))
        return {one["fqdn"].rstrip(".") for one in cache if str(one["endpoint-id"]) == endpoint}

    assert eventually(lambda: TELEMETRY in asked(), 60), asked()


def test_a_sandbox_goes_away_with_its_pods(openshell, sandbox):
    assert openshell.run(f"sandbox delete {sandbox}").rc == 0
    assert eventually(lambda: not openshell.pods("workload") + openshell.pods("supervisor"), 120)
