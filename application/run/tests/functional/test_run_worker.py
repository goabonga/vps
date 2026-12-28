# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: tasks sent through a real Redis to a real worker."""

import re
from pathlib import Path
from typing import Any

import pytest
import redis
import trustme
from sqlalchemy import text

from vps_bdd.engine import create_engine, create_sessions
from vps_run.app import create_app

# They run the image, when there is one.
pytestmark = pytest.mark.image

VERSION = re.compile(r"^\d+\.\d+\.\d+$")
REDIS_CONF = (
    Path(__file__).resolve().parents[4]
    / "kubernetes/components/redis/config/redis.conf"
)


def assert_answers(stack: Any, environment: dict[str, str]) -> None:
    answer = stack.ask(environment)
    assert answer["name"] == "vps-run"
    assert VERSION.match(answer["version"])


def test_a_task_is_done_by_the_worker(stack: Any) -> None:
    environment = {"REDIS_URL": f"redis://127.0.0.1:{stack.port}/0"}
    stack.start_redis()
    stack.wait_for_redis(redis.Redis(port=stack.port))
    worker = stack.start_worker(environment)

    assert_answers(stack, environment)
    assert worker.probe("ready")
    assert worker.probe("alive")


def test_the_worker_waits_for_redis(stack: Any) -> None:
    environment = {"REDIS_URL": f"redis://127.0.0.1:{stack.port}/0"}
    worker = stack.start_worker(environment)

    assert stack.eventually(lambda: "Cannot connect" in worker.read()), worker.read()
    assert not worker.probe("ready")
    assert worker.probe("alive")
    stack.start_redis()
    assert_answers(stack, environment)
    assert worker.probe("ready")


TASK = """
from celery import shared_task
from sqlalchemy import text

from vps_run.database import sessions


@shared_task(name="test.count")
def count():
    with sessions.begin() as session:
        session.execute(text("INSERT INTO done VALUES (1)"))
    with sessions() as session:
        return session.scalar(text("SELECT count(*) FROM done"))
"""


def test_a_task_writes_in_the_database(stack: Any, database_url: str) -> None:
    """Two processes do the tasks: each one has its own connections."""
    with create_sessions(create_engine({"DATABASE_URL": database_url})).begin() as made:
        made.execute(text("CREATE TABLE done (value integer)"))
    tasks = stack.make("tasks") / "test_tasks.py"
    tasks.write_text(TASK)
    environment = {
        "REDIS_URL": f"redis://127.0.0.1:{stack.port}/0",
        "DATABASE_URL": database_url,
        "WORKER_CONCURRENCY": "2",
    }
    stack.start_redis()
    stack.wait_for_redis(redis.Redis(port=stack.port))
    stack.start_worker(environment, tasks)

    app = create_app(environment)
    results = [app.send_task("test.count") for _ in range(20)]
    assert max(result.get(timeout=20) for result in results) == 20


def test_the_rights_of_the_worker_in_the_cluster_are_enough(stack: Any) -> None:
    """Redis only gives it the keys of Celery there, since the ssr keeps its sessions beside."""
    rights = re.search(r"^user run\.vps\.svc .*$", REDIS_CONF.read_text(), re.MULTILINE)
    assert rights
    users = stack.make("users") / "users.acl"
    # A password here: the certificate says who it is there.
    users.write_text(f"user default on nopass ~* +@all\n{rights[0]} >test\n")
    stack.start_redis("--port", str(stack.port), "--aclfile", str(users))
    everything = redis.Redis(port=stack.port)
    stack.wait_for_redis(everything)
    everything.set("vps-ssr:session:somebody", "sealed")
    environment = {"REDIS_URL": f"redis://run.vps.svc:test@127.0.0.1:{stack.port}/0"}
    worker = stack.start_worker(environment)

    assert_answers(stack, environment)
    assert worker.probe("ready")
    assert "NOPERM" not in worker.read()
    # Nothing that Celery writes is out of its keys: it would be refused.
    limited: Any = redis.Redis.from_url(environment["REDIS_URL"])
    for command in ("GET", "DEL", "TYPE"):
        with pytest.raises(redis.exceptions.NoPermissionError):
            limited.execute_command(command, "vps-ssr:session:somebody")
    for command in ("SCAN 0", "RANDOMKEY", "KEYS *"):
        with pytest.raises(redis.exceptions.NoPermissionError):
            limited.execute_command(*command.split())


class Tls:
    """A Redis that only accepts clients with a certificate, and the files of the worker."""

    def __init__(self, stack: Any, server_name: str = "localhost") -> None:
        self.stack = stack
        self.directory: Path = stack.make("tls")
        self.authority = trustme.CA()
        self.server = self.write("server", self.authority.issue_cert(server_name))
        self.clients = self.directory / "clients.crt"
        self.authority.cert_pem.write_to_path(self.clients)
        self.ca = self.directory / "ca.crt"
        self.authority.cert_pem.write_to_path(self.ca)
        self.worker = self.write("worker", self.authority.issue_cert("run.test"))
        self.environment = {
            "REDIS_URL": f"rediss://localhost:{stack.port}/0",
            "REDIS_TLS_CA_FILE": str(self.ca),
            "REDIS_TLS_CERT_FILE": str(self.worker[0]),
            "REDIS_TLS_KEY_FILE": str(self.worker[1]),
        }
        stack.start_redis(
            *(
                "--port",
                "0",
                "--tls-port",
                str(stack.port),
                "--tls-auth-clients",
                "yes",
            ),
            *("--tls-cert-file", str(self.server[0])),
            *("--tls-key-file", str(self.server[1])),
            *("--tls-ca-cert-file", str(self.clients)),
        )
        self.administrator = redis.Redis(
            port=stack.port,
            ssl=True,
            ssl_ca_certs=str(self.ca),
            ssl_check_hostname=False,
            ssl_certfile=str(self.server[0]),
            ssl_keyfile=str(self.server[1]),
        )
        stack.wait_for_redis(self.administrator)

    def write(self, name: str, issued: trustme.LeafCert) -> tuple[Path, Path]:
        """Writes a certificate and its key, over the previous ones."""
        certificate, key = (
            self.directory / f"{name}.crt",
            self.directory / f"{name}.key",
        )
        issued.cert_chain_pems[0].write_to_path(certificate)
        issued.private_key_pem.write_to_path(key)
        # Containers read it with another user.
        key.chmod(0o644)
        return certificate, key


def test_the_worker_and_redis_check_each_other(stack: Any) -> None:
    tls = Tls(stack)
    worker = stack.start_worker(tls.environment)

    assert_answers(stack, tls.environment)
    assert worker.probe("ready")


def test_the_worker_refuses_a_server_with_another_name(stack: Any) -> None:
    worker = stack.start_worker(Tls(stack, server_name="other.test").environment)

    refused = "certificate verify failed: Hostname mismatch"
    assert stack.eventually(lambda: refused in worker.read()), worker.read()
    assert not worker.probe("ready")


def test_a_renewed_certificate_is_used_without_a_restart(stack: Any) -> None:
    """Redis stops trusting the first certificate: only the new one can connect again."""
    tls = Tls(stack)
    worker = stack.start_worker(tls.environment)
    assert_answers(stack, tls.environment)

    renewed = trustme.CA()
    tls.write("worker", renewed.issue_cert("run.test"))
    only_renewed = tls.directory / "renewed.crt"
    renewed.cert_pem.write_to_path(only_renewed)
    # A connection that is open stays open, with the certificate it started with.
    tls.administrator.config_set("tls-ca-cert-file", str(only_renewed))
    assert worker.probe("ready")

    for client in tls.administrator.client_list():
        if client["id"] != str(tls.administrator.client_id()):
            tls.administrator.client_kill_filter(_id=client["id"])
    assert_answers(stack, tls.environment)
    assert stack.eventually(lambda: worker.probe("ready")), worker.read()
