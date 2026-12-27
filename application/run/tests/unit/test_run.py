# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the worker: its settings, its task and its probes, in process."""

import os
import re
import ssl
import subprocess
import sys
import time
from importlib.metadata import version
from pathlib import Path

import pytest

from vps_run import __version__, probe
from vps_run.app import DEFAULT_URL, QUEUE, create_app
from vps_run.tasks import VERSION
from vps_run.veillee.schedule import Schedule

URL = "rediss://redis.test:6379/0"
FILES = {
    "REDIS_TLS_CA_FILE": "/tls/ca.crt",
    "REDIS_TLS_CERT_FILE": "/tls/tls.crt",
    "REDIS_TLS_KEY_FILE": "/tls/tls.key",
}


def test_the_task_gives_the_version_of_the_package() -> None:
    app = create_app({})
    app.loader.import_default_modules()

    assert app.tasks[VERSION]() == {"name": "vps-run", "version": __version__}
    assert __version__ == version("vps-run")


def test_a_local_redis_is_the_default() -> None:
    conf = create_app({}).conf

    assert conf.broker_url == conf.result_backend == DEFAULT_URL
    assert conf.broker_use_ssl is None
    assert conf.task_default_queue == QUEUE
    assert conf.worker_concurrency == 1


def test_the_environment_gives_the_redis_and_the_concurrency() -> None:
    conf = create_app(
        {"REDIS_URL": "redis://redis.test:1/2", "WORKER_CONCURRENCY": "3"}
    ).conf

    assert conf.broker_url == conf.result_backend == "redis://redis.test:1/2"
    assert conf.worker_concurrency == 3


def test_mutual_tls_checks_the_server_and_gives_a_certificate() -> None:
    conf = create_app({"REDIS_URL": URL, **FILES}).conf

    assert conf.broker_use_ssl == {
        "ssl_cert_reqs": ssl.CERT_REQUIRED,
        "ssl_check_hostname": True,
        "ssl_ca_certs": "/tls/ca.crt",
        "ssl_certfile": "/tls/tls.crt",
        "ssl_keyfile": "/tls/tls.key",
    }
    assert conf.redis_backend_use_ssl == conf.broker_use_ssl


def test_tls_alone_still_checks_the_server() -> None:
    options = create_app({"REDIS_URL": URL}).conf.broker_use_ssl

    assert options == {"ssl_cert_reqs": ssl.CERT_REQUIRED, "ssl_check_hostname": True}


def test_a_certificate_is_never_ignored() -> None:
    with pytest.raises(ValueError, match="rediss://"):
        create_app({"REDIS_URL": "redis://redis.test", **FILES})


@pytest.mark.parametrize(
    ("setting", "reads"), [({}, False), ({"BOAMP_ENABLED": "true"}, True)]
)
def test_the_boamp_is_only_read_when_it_is_asked(
    setting: dict[str, str], reads: bool
) -> None:
    assert (Schedule in create_app(setting).steps["consumer"]) is reads


@pytest.mark.parametrize("missing", ["REDIS_TLS_CERT_FILE", "REDIS_TLS_KEY_FILE"])
def test_a_certificate_goes_with_its_key(missing: str) -> None:
    files = {name: path for name, path in FILES.items() if name != missing}

    with pytest.raises(ValueError, match="go together"):
        create_app({"REDIS_URL": URL, **files})


@pytest.mark.parametrize(
    ("age", "ready", "alive"),
    [
        (None, "not connected", None),
        (1, None, None),
        (120, "stuck for 120 s", "stuck for 120 s"),
    ],
    ids=["not connected", "connected", "stuck"],
)
def test_the_probes_read_the_age_of_the_beat(
    tmp_path: Path, age: int | None, ready: str | None, alive: str | None
) -> None:
    if age is not None:
        beat = tmp_path / Path(probe.BEAT_FILE).name
        beat.touch()
        os.utime(beat, (time.time() - age, time.time() - age))

    for question, expected in (("ready", ready), ("alive", alive)):
        # As in the image: without the packages of Python.
        run = subprocess.run(
            [sys.executable, "-I", "-S", probe.__file__, question],
            env={"TMPDIR": str(tmp_path)},
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        assert run.returncode == (1 if expected else 0)
        assert re.search(expected or "^$", run.stderr)
