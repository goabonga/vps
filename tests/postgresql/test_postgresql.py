# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of PostgreSQL, called by the pods that the application would have."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml
from served import eventually

COMPONENT = Path(__file__).resolve().parents[2] / "kubernetes" / "components" / "postgresql"
SERVER = "postgresql.postgresql.svc"
# The clients: the labels of their pod, and the name of their certificate.
CLIENTS = {
    "api": ("vps-api", "api.vps.svc"),
    # Reaches the port, but has the certificate of somebody else.
    "stranger": ("vps-api", "stranger.vps.svc"),
    # Has the right certificate, but is not a pod of the application.
    "outside": ("outside", "api.vps.svc"),
}


def specification(path, kind):
    return next(item["spec"] for item in yaml.safe_load_all((COMPONENT / path).read_text()) if item["kind"] == kind)


def apply(cluster, *items):
    cluster.host.check_output(
        f"/usr/local/bin/k3s kubectl apply -f - <<'YAML'\n{yaml.safe_dump_all(items, sort_keys=False)}\nYAML"
    )


def certify(cluster, client, name):
    """Asks for the certificate of a client, as its component would."""
    wanted = {
        **specification("certificate.yaml", "Certificate"),
        "secretName": f"{client}-tls",
        "commonName": name,
        "dnsNames": [name],
    }
    metadata = {"name": client, "namespace": "vps"}
    apply(cluster, {"apiVersion": "cert-manager.io/v1", "kind": "Certificate", "metadata": metadata, "spec": wanted})
    cluster.kubectl(f"-n vps wait certificate/{client} --for=condition=Ready --timeout=120s")


def renew(cluster):
    """Renews the certificate of the server now, as `cmctl renew` does."""
    condition = {
        "type": "Issuing",
        "status": "True",
        "reason": "ManuallyTriggered",
        "message": "a test",
        "lastTransitionTime": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    patch = json.dumps({"status": {"conditions": [condition]}})
    cluster.kubectl(
        f"-n postgresql patch certificate postgresql --subresource=status --type=merge -p '{patch}'",
    )


def client_pod(name, application):
    """A pod with the rights of the application, that waits for commands."""
    return {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {"name": name, "namespace": "vps", "labels": {"app.kubernetes.io/name": application}},
        "spec": {
            "automountServiceAccountToken": False,
            "terminationGracePeriodSeconds": 0,
            "securityContext": {
                "runAsNonRoot": True,
                "runAsUser": 1000,
                "fsGroup": 1000,
                "seccompProfile": {"type": "RuntimeDefault"},
            },
            "containers": [
                {
                    "name": "psql",
                    "image": specification("cluster.yaml", "Cluster")["imageName"],
                    "command": ["sleep", "infinity"],
                    "securityContext": {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}},
                    "volumeMounts": [{"name": "tls", "mountPath": "/tls"}],
                }
            ],
            "volumes": [{"name": "tls", "secret": {"secretName": f"{name}-tls", "defaultMode": 0o440}}],
        },
    }


def upgraded(cluster):
    """Whether the database runs with its image and the one of the operator.

    The operator replaces the pod after Flux is done: until then, the old one is still ready.
    """
    (operator,) = cluster.get("-n postgresql deployments")
    pods = cluster.get("-n postgresql pods -l cnpg.io/cluster=postgresql,cnpg.io/podRole=instance")
    wanted = {operator["spec"]["template"]["spec"]["containers"][0]["image"], specification("cluster.yaml", "Cluster")["imageName"]}
    running = [
        {container["image"] for container in pod["spec"]["initContainers"] + pod["spec"]["containers"]}
        for pod in pods
        if any(c["type"] == "Ready" and c["status"] == "True" for c in pod["status"].get("conditions", []))
    ]
    return running == [wanted]


@pytest.fixture(scope="module")
def database(cluster, run_components, psql):
    def prepare():
        """The clients, and what the application wrote before an upgrade."""
        apply(cluster, {"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": "vps"}})
        for name, (application, identity) in CLIENTS.items():
            certify(cluster, name, identity)
            apply(cluster, client_pod(name, application))
        cluster.kubectl("-n vps wait pods --all --for=condition=Ready --timeout=120s")
        run = psql("api", "create table before (value text); insert into before values ('kept')")
        assert run.rc == 0, run.stderr

    with run_components("postgresql", seconds=600, started=prepare):
        assert eventually(lambda: upgraded(cluster), 600), cluster.kubectl("-n postgresql describe pods,clusters")
        yield cluster


@pytest.fixture(scope="module")
def psql(cluster):
    """Runs SQL from the pod of a client: psql("api", "select 1", sslmode="disable")."""

    def run(client, sql, certificate=True, user="vps", dbname="vps", **options):
        options = {"sslmode": "verify-full", "sslrootcert": "/tls/ca.crt", "connect_timeout": 5, **options}
        if certificate:
            options |= {"sslcert": "/tls/tls.crt", "sslkey": "/tls/tls.key"}
        target = " ".join(f"{k}={v}" for k, v in {"host": SERVER, "user": user, "dbname": dbname, **options}.items())
        return cluster.host.run(
            f"/usr/local/bin/k3s kubectl -n vps exec {client} -- "
            f'psql "{target}" --no-psqlrc --no-password --tuples-only --no-align --command "{sql}"'
        )

    return run


@pytest.fixture(scope="module")
def written(database, psql):
    """What the application wrote."""
    run = psql("api", "create table kept (value text); insert into kept values ('first')")
    assert run.rc == 0, run.stderr
    return "first"


def instance(cluster):
    """The pod of the database, and when it started."""
    pod = cluster.get("-n postgresql pods -l cnpg.io/cluster=postgresql,cnpg.io/podRole=instance")[0]
    return pod["metadata"]["uid"], [status["restartCount"] for status in pod["status"]["containerStatuses"]]


def served(cluster):
    """The serial number of the certificate that the server shows to who connects."""
    address = cluster.kubectl("-n postgresql get service postgresql -o jsonpath={.spec.clusterIP}")
    return cluster.host.check_output(
        f"echo | openssl s_client -connect {address}:5432 -starttls postgres 2>/dev/null | openssl x509 -noout -serial"
    )


def test_the_application_reads_and_writes(psql, written):
    assert psql("api", "select value from kept").stdout.strip() == written


def test_has_what_was_written_before_an_upgrade(database, psql):
    assert psql("api", "select value from before").stdout.strip() == "kept"


def test_the_application_is_no_superuser(database, psql):
    rights = "select rolsuper, rolcreaterole, rolcreatedb, rolreplication from pg_roles where rolname = current_user"
    assert psql("api", rights).stdout.strip() == "f|f|f|f"


@pytest.mark.parametrize(
    ("client", "options", "message"),
    [
        ("api", {"certificate": False}, "client certificate"),
        ("stranger", {}, "certificate authentication failed"),
        ("api", {"sslmode": "disable"}, "rejects connection"),
        ("api", {"user": "postgres"}, "rejects connection"),
        ("api", {"user": "postgres", "dbname": "postgres"}, "rejects connection"),
        ("api", {"user": "streaming_replica", "dbname": "postgres"}, "certificate authentication failed"),
        ("outside", {}, "timeout expired"),
    ],
    ids=["no certificate", "another name", "in clear", "superuser", "other database", "copy", "another pod"],
)
def test_refuses(database, psql, client, options, message):
    run = psql(client, "select 1", **options)
    assert run.rc != 0
    assert message in run.stderr


def test_the_password_of_the_owner_opens_nothing(database, psql):
    """The operator makes one that nobody asked for."""
    password = database.kubectl(
        "-n postgresql get secret postgresql-app -o go-template='{{.data.password | base64decode}}'"
    ).strip("'")
    assert password
    run = psql("api", "select 1", certificate=False, password=password)
    assert run.rc != 0
    assert "client certificate" in run.stderr


def test_only_the_node_and_alloy_read_its_measures(database):
    """They are in clear: a policy keeps the application out. The node always gets in."""
    address = database.get("-n postgresql pods -l cnpg.io/podRole=instance")[0]["status"]["podIP"]
    measures = database.host.check_output(f"curl -sS --fail --max-time 20 http://{address}:9187/metrics")
    assert "cnpg_collector_up{" in measures and "cnpg_pg_database_size_bytes{" in measures
    connect = "/usr/local/bin/k3s kubectl -n vps exec api -- timeout 5 bash -c ': < /dev/tcp"
    assert database.host.run(f"{connect}/{SERVER}/5432'").rc == 0
    assert database.host.run(f"{connect}/{address}/9187'").rc != 0


def test_a_renewed_certificate_is_served_without_a_restart(database, psql, written):
    pod, certificate = instance(database), served(database)
    renew(database)
    assert eventually(lambda: served(database) != certificate, 180)
    assert psql("api", "select value from kept").stdout.strip() == written
    assert instance(database) == pod


def test_the_data_stays_when_the_pod_goes(database, psql, written):
    uid, _ = instance(database)
    database.kubectl("-n postgresql delete pod postgresql-1 --timeout=120s")

    def back():
        return psql("api", "select value from kept").stdout.strip() == written and instance(database)[0] != uid

    assert eventually(back, 180)


def test_nothing_else_asks_for_a_certificate(database):
    """The operator makes the one of its webhook itself: it needs no other issuer."""
    assert [item["metadata"]["name"] for item in database.get("-n postgresql certificates,issuers")] == ["postgresql"]
    owners = {
        item["metadata"]["annotations"]["cert-manager.io/certificate-name"]
        for item in database.get("-n postgresql certificaterequests")
    }
    assert owners == {"postgresql"}
