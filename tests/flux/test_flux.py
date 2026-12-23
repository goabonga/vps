# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the flux role, in a real cluster that the k3s and cilium roles run.

Flux follows a repository that the host serves, with commits signed by keys made here.
"""

import json
import time

import pytest

WORK = "/root/goabonga-vps-flux-test"
PORT = 18083
GIT = f"GNUPGHOME={WORK}/gpg git -C {WORK}/repository"
NAMESPACE = "-n flux-system"

# Serves the repositories of a directory over HTTP, with the program of git.
SERVER = """
import http.server, os, subprocess, sys
class Handler(http.server.BaseHTTPRequestHandler):
    def answer(self):
        path, _, query = self.path.partition("?")
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        env = dict(os.environ, GIT_PROJECT_ROOT=sys.argv[2], GIT_HTTP_EXPORT_ALL="1", PATH_INFO=path,
                   QUERY_STRING=query, REQUEST_METHOD=self.command,
                   CONTENT_TYPE=self.headers.get("Content-Type", ""), CONTENT_LENGTH=str(len(body)),
                   HTTP_CONTENT_ENCODING=self.headers.get("Content-Encoding", ""),
                   GIT_PROTOCOL=self.headers.get("Git-Protocol", ""))
        out = subprocess.run(["git", "http-backend"], input=body, env=env, stdout=subprocess.PIPE).stdout
        head, _, content = out.partition(b"\\r\\n\\r\\n")
        fields = dict(line.split(": ", 1) for line in head.decode().split("\\r\\n"))
        self.send_response(int(fields.pop("Status", "200").split()[0]))
        for name, value in fields.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)
    do_GET = do_POST = answer
http.server.ThreadingHTTPServer(("0.0.0.0", int(sys.argv[1])), Handler).serve_forever()
"""


class Cluster:
    def __init__(self, host):
        self.host = host

    def run(self, command):
        return self.host.run(f"/usr/local/bin/k3s kubectl {command}")

    def kubectl(self, command):
        return self.host.check_output(f"/usr/local/bin/k3s kubectl {command}")

    def get(self, what):
        return json.loads(self.kubectl(f"get {what} -o json"))

    def value(self):
        """What the cluster has from the repository, nothing when it has nothing."""
        found = self.kubectl("-n default get configmap fluxtest --ignore-not-found -o jsonpath='{.data.value}'")
        return found.strip("'")

    def reason(self):
        """Why the repository is refused, nothing when it is accepted."""
        conditions = self.get(f"{NAMESPACE} gitrepository cluster").get("status", {}).get("conditions", [])
        return next((c["message"] for c in conditions if c["type"] == "Ready" and c["status"] == "False"), "")

    def refresh(self):
        """Looks at the repository now instead of at the next interval."""
        now = time.time_ns()
        for kind in ("gitrepository", "kustomization"):
            self.kubectl(f"{NAMESPACE} annotate {kind} cluster reconcile.fluxcd.io/requestedAt={now} --overwrite")


class Repository:
    """The repository that Flux follows."""

    def __init__(self, host):
        self.host = host

    def key(self, name):
        gpg = f"GNUPGHOME={WORK}/gpg gpg --batch --quiet"
        self.host.check_output(f"{gpg} --passphrase '' --quick-gen-key {name}@example.com ed25519 sign never")
        return self.host.check_output(f"{gpg} --armor --export {name}@example.com")

    def commit(self, value, signer="trusted", directory="wanted"):
        """Changes the value, or removes it, in a commit signed by the given key, or not signed."""
        path = f"{WORK}/repository/{directory}"
        manifest = (
            "apiVersion: v1\nkind: ConfigMap\n"
            f"metadata: {{name: fluxtest, namespace: default}}\ndata: {{value: {value}}}"
        )
        content = f"cat > {path}/value.yaml <<'YAML'\n{manifest}\nYAML"
        self.host.check_output(f"mkdir -p {path} && touch {path}/.keep")
        self.host.check_output(content if value else f"rm {path}/value.yaml")
        sign = f"-S{signer}@example.com" if signer else "--no-gpg-sign"
        self.host.check_output(f"{GIT} add -A && {GIT} commit -q {sign} -m 'a test'")

    def tag(self, name):
        self.host.check_output(f"{GIT} tag {name}")


def eventually(check, timeout=90):
    deadline = time.monotonic() + timeout
    while not check() and time.monotonic() < deadline:
        time.sleep(1)
    return check()


@pytest.fixture(scope="module")
def flux(run_role, without_cluster):
    def run(check=False, **options):
        return run_role("flux", {"flux_enabled": True, **options}, check=check)

    return run


@pytest.fixture(scope="module")
def cluster(run_role, without_cluster, flux):
    assert not run_role("k3s", {"k3s_enabled": True}).failed
    assert not run_role("cilium", {"cilium_enabled": True, "cilium_interfaces": []}).failed
    run = flux()
    assert not run.failed
    assert run.changed == 1
    return Cluster(without_cluster)


@pytest.fixture(scope="module")
def repository(cluster):
    host = cluster.host
    host.check_output(f"mkdir -m 700 {WORK} {WORK}/gpg && git init -q -b main {WORK}/repository")
    host.check_output(f"{GIT} config user.name test && {GIT} config user.email trusted@example.com")
    host.check_output(f"cat > {WORK}/server.py <<'PYTHON'\n{SERVER}\nPYTHON")
    host.check_output(
        f"systemd-run --quiet --collect --unit=fluxtest-git --setenv=HOME=/root python3 {WORK}/server.py {PORT} {WORK}"
    )
    yield Repository(host)
    host.run("systemctl stop fluxtest-git")
    host.run(f"GNUPGHOME={WORK}/gpg gpgconf --kill all; rm -r {WORK}")


@pytest.fixture(scope="module")
def followed(cluster, repository, flux):
    """The options that make Flux follow the repository, once it does."""
    keys = [repository.key("trusted")]
    repository.key("stranger")
    repository.commit("first")
    repository.commit("elsewhere", directory="other")
    jsonpath = "jsonpath='{.items[0].status.addresses[?(@.type==\"InternalIP\")].address}'"
    address = cluster.kubectl(f"get nodes -o {jsonpath}").strip("'")
    options = {
        "flux_repository": f"http://{address}:{PORT}/repository/.git",
        "flux_path": "wanted",
        "flux_public_keys": keys,
    }
    run = flux(**options)
    assert not run.failed
    assert run.changed == 1
    assert eventually(lambda: cluster.value() == "first"), cluster.reason()
    return options


# The tests that need a host without a cluster come first.


def test_does_nothing_unless_enabled(flux):
    run = flux(flux_enabled=False)
    assert not run.failed
    assert run.changed == 0


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"flux_version": "latest"}, "flux_version must look like"),
        ({"flux_repository": "https://user:password@example.com/a"}, "without credentials"),
        ({"flux_repository": "https://example.com/a", "flux_path": "../a"}, "flux_path a directory"),
        ({"flux_repository": "https://example.com/a", "flux_path": "a"}, "must hold the public PGP keys"),
        (
            {
                "flux_repository": "https://example.com/a",
                "flux_path": "a",
                "flux_public_keys": ["-----BEGIN PGP PRIVATE KEY BLOCK-----"],
            },
            "must hold the public PGP keys",
        ),
    ],
    ids=["version", "credentials", "path", "no key", "private key"],
)
def test_refuses_an_invalid_variable(flux, options, message):
    run = flux(**options)
    assert run.failed
    assert run.changed == 0
    assert run.says(message)


def test_check_mode_works_before_the_cluster_exists(flux):
    options = {
        "flux_repository": "https://example.com/a",
        "flux_path": "a",
        "flux_public_keys": ["-----BEGIN PGP PUBLIC KEY BLOCK-----"],
    }
    run = flux(check=True, **options)
    assert not run.failed
    # Flux, and what it follows.
    assert run.changed == 2


def test_runs_only_what_is_needed(cluster, flux):
    names = {item["metadata"]["name"] for item in cluster.get(f"{NAMESPACE} deployments")["items"]}
    assert names == {"source-controller", "kustomize-controller", "helm-controller"}
    run = flux()
    assert not run.failed
    assert run.changed == 0
    assert cluster.host.run("ls -d /tmp/*.flux /root/.ansible/tmp/*.flux").stdout == ""


def test_an_interrupted_installation_starts_again(cluster, flux):
    cluster.kubectl("annotate namespace flux-system goabonga.vps/flux-")
    cluster.kubectl(f"{NAMESPACE} delete deployment helm-controller")
    assert flux(check=True).changed == 1
    assert not flux().failed
    assert cluster.run(f"{NAMESPACE} get deployment helm-controller").rc == 0


def test_applies_the_directory_and_follows_its_changes(cluster, repository, followed):
    repository.commit("second")
    cluster.refresh()
    assert eventually(lambda: cluster.value() == "second"), cluster.reason()
    # What nobody asked for in the cluster is undone.
    cluster.kubectl('-n default patch configmap fluxtest -p \'{"data":{"value":"by-hand"}}\'')
    cluster.refresh()
    assert eventually(lambda: cluster.value() == "second")
    repository.commit(None)
    cluster.refresh()
    assert eventually(lambda: cluster.value() == "")


@pytest.mark.parametrize("signer", [None, "stranger"], ids=["not signed", "another key"])
def test_refuses_a_commit_that_no_given_key_signed(cluster, repository, followed, signer):
    repository.commit("trusted")
    cluster.refresh()
    assert eventually(lambda: cluster.value() == "trusted")
    repository.commit("refused", signer=signer)
    cluster.refresh()
    assert eventually(lambda: cluster.reason() != "")
    assert "signature" in cluster.reason()
    assert cluster.value() == "trusted"
    repository.commit("trusted-again")
    cluster.refresh()
    assert eventually(lambda: cluster.value() == "trusted-again")


def test_stays_at_the_given_tag(cluster, repository, followed, flux):
    repository.commit("version-1")
    repository.tag("test-v1")
    repository.commit("version-2")
    repository.tag("test-v2")
    try:
        for version in ("1", "2", "1"):
            assert flux(**followed, flux_tag=f"test-v{version}").changed == 1
            cluster.refresh()
            assert eventually(lambda version=version: cluster.value() == f"version-{version}"), cluster.reason()
    finally:
        assert not flux(**followed).failed


def test_puts_back_what_somebody_changed(cluster, followed, flux):
    run = flux(**followed)
    assert not run.failed
    assert run.changed == 0
    cluster.kubectl(
        f'{NAMESPACE} patch gitrepository cluster --type=json -p \'[{{"op":"remove","path":"/spec/verify"}}]\''
    )
    assert flux(check=True, **followed).changed == 1
    assert flux(**followed).changed == 1
    assert cluster.get(f"{NAMESPACE} gitrepository cluster")["spec"]["verify"]["mode"] == "HEAD"
