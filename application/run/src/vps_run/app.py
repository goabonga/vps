# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The Celery application: its queue and its results are in Redis.

celery --app vps_run.app worker
"""

import os
import ssl
from collections.abc import Mapping

from celery import Celery

from vps_run.beat import Beat
from vps_run.greffier.clock import Clock

DEFAULT_URL = "redis://127.0.0.1:6379/0"
QUEUE = "vps-run"


def tls_options(url: str, environment: Mapping[str, str]) -> dict[str, object] | None:
    """How to connect to a rediss:// url, nothing for a redis:// one.

    The certificate and the name of the server are always checked, against the
    authorities of REDIS_TLS_CA_FILE or the ones of the system. REDIS_TLS_CERT_FILE and
    REDIS_TLS_KEY_FILE identify the worker. The files are read at each new connection, so
    renewed ones need no restart.
    """
    ca = environment.get("REDIS_TLS_CA_FILE")
    certificate = environment.get("REDIS_TLS_CERT_FILE")
    key = environment.get("REDIS_TLS_KEY_FILE")
    if not url.startswith("rediss://"):
        if ca or certificate or key:
            raise ValueError("REDIS_TLS_* need a REDIS_URL that starts with rediss://")
        return None
    if bool(certificate) != bool(key):
        raise ValueError("REDIS_TLS_CERT_FILE and REDIS_TLS_KEY_FILE go together")
    options: dict[str, object] = {
        "ssl_cert_reqs": ssl.CERT_REQUIRED,
        "ssl_check_hostname": True,
        "ssl_ca_certs": ca,
        "ssl_certfile": certificate,
        "ssl_keyfile": key,
    }
    return {name: value for name, value in options.items() if value is not None}


def create_app(environment: Mapping[str, str]) -> Celery:
    """The application for the Redis of REDIS_URL, a local one by default.

    With GREFFIER_ENABLED=true, it also reads the tags of the actions, on github.com.
    """
    url = environment.get("REDIS_URL") or DEFAULT_URL
    tls = tls_options(url, environment)
    greffier = environment.get("GREFFIER_ENABLED") == "true"
    tasks = ["vps_run.tasks", *(["vps_run.greffier.tasks"] if greffier else [])]
    app = Celery("vps-run", broker=url, backend=url, include=tasks)
    app.conf.update(
        task_default_queue=QUEUE,
        accept_content=["json"],
        broker_use_ssl=tls,
        redis_backend_use_ssl=tls,
        broker_connection_retry_on_startup=True,
        # Redis may be away for longer than the 100 attempts of the default.
        broker_connection_max_retries=None,
        result_expires=3600,
        worker_concurrency=int(environment.get("WORKER_CONCURRENCY") or 1),
    )
    app.steps["consumer"].add(Beat)
    if greffier:
        app.steps["consumer"].add(Clock)
    return app


app = create_app(os.environ)
