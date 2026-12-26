# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of the webhook of the dns role alone: what the cluster may write, and who may call.

They need no host. The messages are the ones of external-dns 0.24.0, whose sources are in
provider/webhook. Its real program calls the webhook in tests/external-dns.
"""

import http.client
import json
import re
import socket
import ssl
import subprocess
import threading
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

import pytest

PROGRAM = Path(__file__).resolve().parents[2] / "roles" / "dns" / "files" / "dns-webhook"
CALLER = "external-dns.external-dns.svc"
DOMAIN, DEVICES, TARGET = "example.com", "vpn.example.com", "10.8.0.254"
GRAFANA, AUTH = f"grafana.{DOMAIN}", f"auth.admin.{DOMAIN}"
MEDIA_TYPE = "application/external.dns.webhook+json;version=1"


def load():
    loader = SourceFileLoader("dns_webhook", str(PROGRAM))
    module = module_from_spec(spec_from_loader("dns_webhook", loader))
    loader.exec_module(module)
    return module


def record(name, kind="A", targets=(TARGET,), **more):
    return {"dnsName": name, "recordType": kind, "targets": list(targets), **more}


@pytest.fixture(scope="module")
def certificates(tmp_path_factory):
    """An authority, the certificates that it signed, and one of another authority."""
    directory = tmp_path_factory.mktemp("certificates")

    def sign(file, name, issuer=None, authority=False):
        command = ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-noenc"]
        command += ["-subj", f"/CN={name}", "-addext", f"subjectAltName=DNS:{name}", "-days", "2"]
        command += ["-addext", f"basicConstraints=critical,CA:{str(authority).upper()}"]
        command += ["-keyout", directory / f"{file}.key", "-out", directory / f"{file}.crt"]
        if issuer:
            command += ["-CA", directory / f"{issuer}.crt", "-CAkey", directory / f"{issuer}.key"]
        subprocess.run(command, check=True, capture_output=True)

    sign("ca", "ca", authority=True)
    sign("other-ca", "ca", authority=True)
    sign("server", "webhook.external-dns.svc", "ca")
    sign("caller", CALLER, "ca")
    sign("service", "redis.redis.svc", "ca")
    sign("stranger", CALLER, "other-ca")
    (directory / "ca.pem").write_text((directory / "ca.crt").read_text())
    (directory / "webhook.pem").write_text((directory / "server.key").read_text() + (directory / "server.crt").read_text())
    return directory


class Webhook:
    def __init__(self, certificates, directory):
        self.certificates = certificates
        self.directory = directory
        self.server = None

    def start(self, **changes):
        self.stop()
        settings = {"address": "127.0.0.1", "port": 0, "caller": CALLER, "directory": str(self.directory)}
        settings |= {"domain": DOMAIN, "kept": [DEVICES], "target": TARGET, "most": 3, **changes}
        self.server = load().Server(settings, self.certificates)
        self.port = self.server.socket.getsockname()[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()

    def call(self, method, path, content=None, caller="caller", body=None):
        """The status and the content of an answer."""
        context = ssl.create_default_context(cafile=self.certificates / "ca.crt")
        context.check_hostname = False
        if caller:
            context.load_cert_chain(self.certificates / f"{caller}.crt", self.certificates / f"{caller}.key")
        connection = http.client.HTTPSConnection("127.0.0.1", self.port, timeout=5, context=context)
        try:
            connection.request(method, path, json.dumps(content) if body is None else body)
            answer = connection.getresponse()
            text = answer.read()
            if answer.status == 200:
                assert answer.headers["Content-Type"] == MEDIA_TYPE
            return answer.status, json.loads(text) if text else None
        finally:
            connection.close()

    def published(self):
        return (self.directory / "names" / "published").read_text()

    def kept_here(self):
        """The names whose questions dnsmasq does not forward."""
        return re.findall(r"^server=/(\S+)/$", (self.directory / "servers").read_text(), re.MULTILINE)


@pytest.fixture
def webhook(certificates, tmp_path):
    (tmp_path / "names").mkdir()
    webhook = Webhook(certificates, tmp_path)
    webhook.start()
    yield webhook
    webhook.stop()


def test_it_tells_which_domain_it_accepts(webhook):
    assert webhook.call("GET", "/") == (200, {"include": [DOMAIN], "exclude": [DEVICES]})
    assert webhook.call("GET", "/records") == (200, [])


def test_a_name_comes_and_goes(webhook):
    # As external-dns sends it, with what it knows of the route.
    wanted = record(GRAFANA, recordTTL=60, labels={"resource": "httproute/monitoring/grafana"})
    assert webhook.call("POST", "/adjustendpoints", [wanted]) == (200, [record(GRAFANA)])
    assert webhook.call("POST", "/records", {"create": [record(GRAFANA)]}) == (204, None)
    assert webhook.call("GET", "/records") == (200, [record(GRAFANA)])
    assert webhook.published() == f"{TARGET} {GRAFANA}\n"
    changes = {"create": [record(AUTH)], "updateOld": [record(GRAFANA)], "updateNew": [record(GRAFANA)]}
    assert webhook.call("POST", "/records", changes) == (204, None)
    assert webhook.published() == f"{TARGET} {AUTH}\n{TARGET} {GRAFANA}\n"
    assert webhook.kept_here() == [AUTH, GRAFANA]
    assert webhook.call("POST", "/records", {"delete": [record(GRAFANA)]}) == (204, None)
    assert webhook.published() == f"{TARGET} {AUTH}\n"
    assert webhook.kept_here() == [AUTH]


def test_any_name_of_the_domain_is_accepted(webhook):
    """The owner chose it: a new service needs no change here, and a public name can be taken."""
    names = [DOMAIN, f"new.{DOMAIN}", f"www.{DOMAIN}"]
    wanted = [record(name) for name in names]
    assert webhook.call("POST", "/adjustendpoints", wanted) == (200, wanted)
    assert webhook.call("POST", "/records", {"create": wanted}) == (204, None)
    assert webhook.published().split()[1::2] == names
    # The other public names must still be found.
    assert webhook.kept_here() == names[1:]


def test_too_many_names_do_not_push_out_the_published_ones(webhook):
    assert webhook.call("POST", "/records", {"create": [record(GRAFANA)]})[0] == 204
    many = [record(f"a{number}.{DOMAIN}") for number in range(5)]
    kept = webhook.call("POST", "/adjustendpoints", [*many, record(GRAFANA)])[1]
    assert kept == [record(GRAFANA), *many[:2]]
    assert webhook.call("POST", "/records", {"create": many})[0] == 400
    assert webhook.published() == f"{TARGET} {GRAFANA}\n"


REFUSED = {
    "another domain": record("www.example.org"),
    "a domain with the same end": record(f"bad{DOMAIN}"),
    "a device": record(f"nas.{DEVICES}"),
    "the domain of the devices": record(DEVICES),
    "an empty word": record(f"a..{DOMAIN}"),
    "a long word": record(f"{'a' * 64}.{DOMAIN}"),
    "a long name": record(f"{'a.' * 125}{DOMAIN}"),
    "another setting": record(f"a/1.2.3.4.{DOMAIN}"),
    "every name": record("*.example.com"),
    "another address": record(GRAFANA, targets=["192.0.2.7"]),
    "two addresses": record(GRAFANA, targets=[TARGET, "192.0.2.7"]),
    "no address": record(GRAFANA, targets=[]),
    "another name": record(GRAFANA, "CNAME", ["www.example.org"]),
    "a text": record(GRAFANA, "TXT", ["heritage=external-dns"]),
    "an IPv6 address": record(GRAFANA, "AAAA", ["2001:db8::1"]),
    "two lines": record(f"{GRAFANA}\n192.0.2.7 www.example.com"),
}


@pytest.mark.parametrize("bad", REFUSED.values(), ids=REFUSED)
def test_anything_else_is_refused_with_the_whole_change(webhook, bad):
    assert webhook.call("POST", "/adjustendpoints", [bad, record(AUTH)]) == (200, [record(AUTH)])
    for key in ("create", "updateNew"):
        assert webhook.call("POST", "/records", {"create": [record(AUTH)], key: [record(AUTH), bad]})[0] == 400
        assert webhook.published() == ""


@pytest.mark.parametrize("name", ["www.example.org", f"nas.{DEVICES}"])
def test_a_name_that_is_not_accepted_cannot_be_taken_away(webhook, name):
    assert webhook.call("POST", "/records", {"delete": [record(name)]})[0] == 400


@pytest.mark.parametrize("body", ["", "{", "[]", "3", '{"create": 3}', '{"create": [{}]}', '{"create": [{"dnsName": 3}]}'])
def test_what_is_not_understood_changes_nothing(webhook, body):
    assert webhook.call("POST", "/records", {"create": [record(GRAFANA)]})[0] == 204
    assert webhook.call("POST", "/records", body=body)[0] == 400
    assert webhook.published() == f"{TARGET} {GRAFANA}\n"


def test_no_endpoint_is_an_empty_list(webhook):
    """Go writes null for a list that has nothing."""
    assert webhook.call("POST", "/adjustendpoints", None) == (200, [])


def test_a_large_request_is_not_read(webhook):
    assert webhook.call("POST", "/records", body=" " * (256 * 1024 + 1))[0] == 413


def test_another_service_of_the_cluster_is_refused(webhook):
    for method, path in (("GET", "/"), ("GET", "/records"), ("POST", "/records")):
        assert webhook.call(method, path, {"create": [record(GRAFANA)]}, caller="service") == (403, None)
    assert webhook.published() == ""


@pytest.mark.parametrize("caller", [None, "stranger"], ids=["no certificate", "another authority"])
def test_a_stranger_does_not_reach_it(webhook, caller):
    # In TLS 1.3, the client learns it when it reads the answer.
    with pytest.raises((ssl.SSLError, ConnectionError, http.client.RemoteDisconnected)):
        webhook.call("GET", "/", caller=caller)
    assert webhook.call("GET", "/")[0] == 200


def test_a_silent_caller_does_not_stop_the_others(webhook):
    with socket.create_connection(("127.0.0.1", webhook.port)):
        assert webhook.call("GET", "/")[0] == 200


def test_the_names_are_kept_after_a_restart(webhook):
    assert webhook.call("POST", "/records", {"create": [record(GRAFANA), record(AUTH)]})[0] == 204
    webhook.start()
    assert webhook.published() == f"{TARGET} {AUTH}\n{TARGET} {GRAFANA}\n"
    # A change of the settings does not wait for the cluster.
    webhook.start(kept=[DEVICES, f"admin.{DOMAIN}"], target="10.8.0.253")
    assert webhook.published() == f"10.8.0.253 {GRAFANA}\n"
    assert webhook.kept_here() == [GRAFANA]


def test_no_half_written_file_is_left(webhook):
    assert webhook.call("POST", "/records", {"create": [record(GRAFANA)]})[0] == 204
    files = {str(path.relative_to(webhook.directory)): path for path in webhook.directory.rglob("*") if path.is_file()}
    assert files.keys() == {"names/published", "servers"}
    assert {path.stat().st_mode & 0o777 for path in files.values()} == {0o644}
