# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the issuer `internal`: what cert-manager gets from step-ca, for each namespace."""

import base64
import json

import pytest
from served import eventually

KUBECTL = "/usr/local/bin/k3s kubectl"
FILES = "/tmp/goabonga-vps-issuer-test"
ISSUER = {"group": "certmanager.step.sm", "kind": "StepClusterIssuer", "name": "internal"}


def certificate(name, namespace, **changes):
    """The Certificate of a service, as the README describes it."""
    spec = {
        "secretName": f"{name}-tls",
        "duration": "24h",
        "renewBefore": "8h",
        "commonName": f"{name}.{namespace}.svc",
        "dnsNames": [f"{name}.{namespace}.svc", f"{name}.{namespace}.svc.cluster.local"],
        "usages": ["server auth", "client auth"],
        "privateKey": {"algorithm": "ECDSA", "size": 256, "rotationPolicy": "Always"},
        "issuerRef": ISSUER,
        **changes,
    }
    metadata = {"name": name, "namespace": namespace}
    return {"apiVersion": "cert-manager.io/v1", "kind": "Certificate", "metadata": metadata, "spec": spec}


class Issuer:
    def __init__(self, cluster, root):
        self.cluster = cluster
        self.root = root

    def apply(self, *items):
        run = self.write(*items)
        assert run.rc == 0, run.stderr

    def write(self, *items, options=""):
        content = json.dumps({"apiVersion": "v1", "kind": "List", "items": items})
        return self.cluster.host.run(f"{KUBECTL} apply {options} -f - <<'JSON'\n{content}\nJSON")

    def secret(self, name, namespace):
        found = self.cluster.kubectl(f"-n {namespace} get secret {name} --ignore-not-found -o json")
        content = json.loads(found).get("data", {}) if found else {}
        return {key: base64.b64decode(value).decode() for key, value in content.items()}

    def signed(self, name, namespace="vps"):
        """The secret of a Certificate, once it holds one."""
        assert eventually(lambda: "tls.crt" in self.secret(f"{name}-tls", namespace)), self.describe(namespace)
        return self.secret(f"{name}-tls", namespace)

    def requests(self, name, namespace="vps"):
        """The conditions of the requests made for a Certificate: {type: (status, message)}."""
        key = "cert-manager.io/certificate-name"
        found = self.cluster.get(f"-n {namespace} certificaterequests")
        wanted = [item for item in found if item["metadata"].get("annotations", {}).get(key) == name]
        conditions = [c for item in wanted for c in item.get("status", {}).get("conditions", [])]
        return {c["type"]: (c["status"], c.get("message", "")) for c in conditions}

    def describe(self, namespace):
        return self.cluster.kubectl(f"-n {namespace} describe certificates,certificaterequests")

    def openssl(self, command, **files):
        """A command of openssl on the host, that reads the given contents."""
        host = self.cluster.host
        host.check_output(f"mkdir -m 700 {FILES}")
        try:
            for name, content in files.items():
                host.check_output(f"cat > {FILES}/{name} <<'PEM'\n{content}\nPEM")
            return host.run(f"cd {FILES} && openssl {command}")
        finally:
            host.check_output(f"rm -r {FILES}")


@pytest.fixture(scope="module")
def issuer(cluster, run_components, internal_authority):
    with run_components("step-issuer"):
        root = (internal_authority.directory / "root" / "root.crt").read_text()
        issuer = Issuer(cluster, root)
        names = ("vps", "openbao")
        issuer.apply(*({"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": name}} for name in names))
        issuer.apply(certificate("api", "vps"))
        yield issuer


def test_it_is_ready_once_it_signed_something(issuer):
    """What waits for step-issuer finds an issuer that works, and the root in its namespace."""
    assert issuer.secret("step-issuer-tls", "cert-manager")["ca.crt"].strip() == issuer.root.strip()
    read = "-n vps get configmap internal-ca --ignore-not-found -o jsonpath='{.data.ca\\.crt}'"
    assert eventually(lambda: issuer.cluster.kubectl(read).strip() == issuer.root.strip())


def test_a_service_gets_its_certificate(issuer):
    secret = issuer.signed("api")
    assert secret["ca.crt"].strip() == issuer.root.strip(), "ca.crt is not the root"
    # The service sends its certificate and the intermediate: its callers only have the root.
    files = {"root": issuer.root, "chain": secret["tls.crt"]}
    verified = issuer.openssl("verify -purpose sslserver -CAfile root -untrusted chain chain", **files)
    assert verified.rc == 0, verified.stderr
    assert issuer.openssl("verify -purpose sslclient -CAfile root -untrusted chain chain", **files).rc == 0
    shown = issuer.openssl("x509 -in chain -noout -subject -ext subjectAltName,extendedKeyUsage", **files).stdout
    assert "CN=api.vps.svc" in shown.replace(" ", "")
    assert "DNS:api.vps.svc, DNS:api.vps.svc.cluster.local" in shown
    assert "TLS Web Server Authentication, TLS Web Client Authentication" in shown
    assert issuer.openssl("x509 -in chain -noout -checkend 86700", **files).rc != 0, "it lasts more than a day"


def test_a_renewed_certificate_has_a_new_key(issuer):
    before = issuer.signed("api")
    status = json.dumps({"status": {"conditions": [{"type": "Issuing", "status": "True", "reason": "Test"}]}})
    issuer.cluster.kubectl(f"-n vps patch certificate api --subresource=status --type=merge -p '{status}'")
    assert eventually(lambda: issuer.secret("api-tls", "vps")["tls.crt"] != before["tls.crt"]), issuer.describe("vps")
    after = issuer.secret("api-tls", "vps")
    assert after["tls.key"] != before["tls.key"]
    assert after["ca.crt"] == before["ca.crt"]


@pytest.mark.parametrize(
    ("name", "changes"),
    [
        ("another-namespace", {"commonName": None, "dnsNames": ["openbao.openbao.svc"]}),
        ("another-common-name", {"commonName": "openbao.openbao.svc", "dnsNames": ["api.vps.svc"]}),
        ("replication", {"commonName": "streaming_replica", "dnsNames": ["api.vps.svc"]}),
        ("replication-name", {"commonName": None, "dnsNames": ["streaming_replica"]}),
        ("no-namespace", {"commonName": None, "dnsNames": ["vps.svc"]}),
        ("under-a-service", {"commonName": None, "dnsNames": ["a.api.vps.svc"]}),
        ("wildcard", {"commonName": None, "dnsNames": ["*.vps.svc"]}),
        ("public", {"commonName": None, "dnsNames": ["goabonga.com"]}),
        ("address", {"ipAddresses": ["10.43.0.1"]}),
        ("identity", {"uris": ["spiffe://cluster.local/ns/openbao/sa/openbao"]}),
        ("organization", {"subject": {"organizations": ["system:masters"]}}),
        ("authority", {"isCA": True}),
        ("signature", {"usages": ["code signing"]}),
        ("long", {"duration": "48h"}),
        ("rsa", {"privateKey": {"algorithm": "RSA", "size": 2048}}),
    ],
)
def test_a_namespace_only_gets_its_own_names(issuer, name, changes):
    wanted = certificate(name, "vps", **changes)
    wanted["spec"] = {key: value for key, value in wanted["spec"].items() if value is not None}
    issuer.apply(wanted)
    assert eventually(lambda: "Denied" in issuer.requests(name)), issuer.describe("vps")
    status, message = issuer.requests(name)["Denied"]
    assert status == "True"
    assert "No policy approved this request" in message
    assert not issuer.secret(f"{name}-tls", "vps").get("tls.crt")


def test_the_same_name_is_signed_in_its_namespace(issuer):
    issuer.apply(certificate("openbao", "openbao"))
    assert issuer.signed("openbao", "openbao")["tls.crt"]


def test_no_other_issuer_goes_around_the_policy(issuer):
    """No request that names step-ca in another way, or another authority, is approved."""
    alone = {"apiVersion": "cert-manager.io/v1", "kind": "Issuer", "spec": {"selfSigned": {}}}
    issuer.apply({**alone, "metadata": {"name": "own", "namespace": "vps"}})
    names = {"commonName": "openbao.openbao.svc", "dnsNames": ["openbao.openbao.svc"]}
    others = {
        "own-issuer": {"kind": "Issuer", "name": "own"},
        "namespaced": {**ISSUER, "kind": "StepIssuer"},
    }
    for name, reference in others.items():
        issuer.apply(certificate(name, "vps", **names, issuerRef=reference))
    # step-issuer also takes the requests without a group: cert-manager refuses to write them.
    without = issuer.write(certificate("no-group", "vps", issuerRef={"kind": "StepClusterIssuer", "name": "internal"}))
    assert "must be one of Issuer or ClusterIssuer" in without.stderr
    # A denied request shows that the approver saw the ones before it.
    issuer.apply(certificate("last", "vps", **names))
    assert eventually(lambda: "Denied" in issuer.requests("last")), issuer.describe("vps")
    for name in others:
        assert "Approved" not in issuer.requests(name), issuer.describe("vps")
        assert not issuer.secret(f"{name}-tls", "vps").get("tls.crt")


def test_a_request_that_cert_manager_did_not_write_is_not_approved(issuer):
    """The policy is only for cert-manager: what a service would write itself waits."""
    account = "system:serviceaccount:vps:default"
    issuer.cluster.kubectl(
        "-n vps create role requests --verb=get,create,patch --resource=certificaterequests.cert-manager.io"
    )
    issuer.cluster.kubectl(f"-n vps create rolebinding requests --role=requests --user={account}")
    subject = "req -new -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -noenc -keyout key -subj /CN=api.vps.svc"
    request = issuer.openssl(f"{subject} -addext subjectAltName=DNS:api.vps.svc 2>/dev/null").stdout
    spec = {"request": base64.b64encode(request.encode()).decode(), "issuerRef": ISSUER, "duration": "24h"}
    spec["usages"] = ["server auth", "client auth"]
    metadata = {"name": "by-hand", "namespace": "vps"}
    written = {"apiVersion": "cert-manager.io/v1", "kind": "CertificateRequest", "metadata": metadata, "spec": spec}
    run = issuer.write(written, options=f"--as={account}")
    assert run.rc == 0, run.stderr
    issuer.apply(certificate("after", "vps", commonName="openbao.openbao.svc"))
    assert eventually(lambda: "Denied" in issuer.requests("after")), issuer.describe("vps")
    found = json.loads(issuer.cluster.kubectl("-n vps get certificaterequest by-hand -o json"))
    assert found["spec"]["username"] == account
    assert "certificate" not in found.get("status", {})
    assert "Approved" not in {c["type"] for c in found.get("status", {}).get("conditions", [])}


def test_it_reads_no_secret_of_the_cluster(issuer):
    account = "--as=system:serviceaccount:cert-manager:step-issuer"
    for verb in ("get", "list"):
        assert issuer.cluster.host.run(f"{KUBECTL} auth can-i {verb} secrets -A {account}").stdout.strip() == "no"
    approve = f"approve signers.cert-manager.io/stepclusterissuers.certmanager.step.sm/internal {account}"
    assert issuer.cluster.host.run(f"{KUBECTL} auth can-i {approve}").stdout.strip() == "no"


def test_works_again_after_a_restart(issuer):
    issuer.cluster.kubectl("-n cert-manager rollout restart deployment/step-issuer")
    issuer.cluster.kubectl("-n cert-manager rollout status deployment/step-issuer --timeout=120s")
    issuer.apply(certificate("run", "vps"))
    assert issuer.signed("run")["tls.crt"]


def test_uses_little_memory(issuer):
    host = issuer.cluster.host
    for name, limit in (("step-issuer", 80), ("cert-manager-approver-policy", 110)):
        pod = issuer.cluster.get(f"-n cert-manager pods -l app.kubernetes.io/name={name}")[0]["metadata"]["uid"]
        path = f"/sys/fs/cgroup/kubepods.slice/kubepods-burstable.slice/*{pod.replace('-', '_')}*/memory.peak"
        peak = int(host.check_output(f"cat {path}")) // 2**20
        print(f"{name}: {peak} MiB at most")
        assert peak < limit
