# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The sidecars, with the arguments that the chart renders, in front of the service.

ghostunnel is the one of this machine, or a container of the image that the chart names.
"""

import os
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import httpx
import pytest
import trustme
import yaml
from auth_world import API, SECRETS, WRITTEN, World
from sqlalchemy.exc import SQLAlchemyError

from vps_auth.keyring import Keyring
from vps_auth.main import create, make_server
from vps_auth.settings import CONSOLE, console_of
from vps_auth.web.connections import MOST_PUBLIC

CHART = Path(__file__).resolve().parents[2] / "charts/vps-auth"
WHO = "api.test.svc"
VALUES = (
    "internal.enabled=true",
    f"internal.allowedDnsNames={{{WHO}}}",
    "internal.ingress[0].fromEndpoints[0].matchLabels.app=api",
    "console.enabled=true",
    "console.address=https://console.test",
)


def render() -> dict[str, Any]:
    """The containers of the pod, by their name."""
    options = [part for value in VALUES for part in ("--set", value)]
    command = ["helm", "template", "test", str(CHART), *options]
    text = subprocess.run(command, capture_output=True, text=True, check=True).stdout
    found = next(
        item for item in yaml.safe_load_all(text) if item["kind"] == "Deployment"
    )
    return {
        item["name"]: item for item in found["spec"]["template"]["spec"]["containers"]
    }


@dataclass
class Pod:
    containers: dict[str, Any]
    # The ports of the pod, and the ones of the test in their place.
    ports: dict[int, int]
    directory: Path

    def place(self, text: str) -> str:
        for port, ours in self.ports.items():
            text = text.replace(f"0.0.0.0:{port}", f"127.0.0.1:{ours}")
            text = text.replace(f"127.0.0.1:{port}", f"127.0.0.1:{ours}")
        return text.replace("/tls/", f"{self.directory}/")

    def command(self, name: str) -> list[str]:
        container = self.containers[name]
        memory = container["env"][0]
        assert memory["name"] == "GOMEMLIMIT"
        arguments = [self.place(item) for item in container["args"]]
        if path := shutil.which("ghostunnel"):
            return ["env", f"GOMEMLIMIT={memory['value']}", path, *arguments]
        return [
            *("docker", "run", "--rm", "--network=host", f"--name=test-{name}"),
            *(
                f"--user={os.getuid()}",
                f"--volume={self.directory}:{self.directory}:ro",
            ),
            f"--env=GOMEMLIMIT={memory['value']}",
            f"--memory={container['resources']['limits']['memory']}".removesuffix("i"),
            *(container["image"], *arguments),
        ]

    def is_ready(self) -> dict[str, bool]:
        """What the kubelet sees, container by container."""
        return {name: self.probe(name) for name in self.containers}

    def probe(self, name: str) -> bool:
        container = self.containers[name]
        probe = container["readinessProbe"]
        if "exec" in probe:
            _, *arguments = probe["exec"]["command"]
            command = [sys.executable, *(self.place(item) for item in arguments)]
            return subprocess.run(command, stderr=subprocess.DEVNULL).returncode == 0
        call = probe["httpGet"]
        port = next(
            item["containerPort"]
            for item in container["ports"]
            if item["name"] == call["port"]
        )
        url = f"{call['scheme'].lower()}://127.0.0.1:{self.ports[port]}{call['path']}"
        try:
            # As the kubelet: it checks no name and shows no certificate.
            return httpx.get(url, verify=False, timeout=5).status_code == 200  # noqa: S501
        except httpx.TransportError:
            return False


@pytest.fixture
def pod(world: World, tmp_path: Path, free_port: Callable[[], int]) -> Iterator[Pod]:
    names = (8000, 8001, 8002, 8443, 8444, 8445, 6060, 6061, 6062)
    made = Pod(render(), {name: free_port() for name in names}, tmp_path)
    authority = trustme.CA()
    authority.cert_pem.write_to_path(tmp_path / "ca.crt")
    server = authority.issue_cert("localhost")
    server.cert_chain_pems[0].write_to_path(tmp_path / "tls.crt")
    server.private_key_pem.write_to_path(tmp_path / "tls.key")
    for name in (WHO, "other.test.svc"):
        pem = authority.issue_cert(name).private_key_and_cert_chain_pem
        pem.write_to_path(tmp_path / f"{name}.pem")
    address = f"https://localhost:{made.ports[8445]}"
    known = {**world.service.settings.clients, CONSOLE: console_of(address, "Test")}
    settings = replace(world.service.settings, console=address, clients=known)
    service = replace(world.service, settings=settings)
    console = create(service, Keyring(service), console=True)
    servers = [
        make_server(world.public, "127.0.0.1", made.ports[8000], MOST_PUBLIC),
        make_server(world.internal, "127.0.0.1", made.ports[8001], 100),
        make_server(console, "127.0.0.1", made.ports[8002], 100),
    ]
    threads = [threading.Thread(target=server.run) for server in servers]
    for thread in threads:
        thread.start()
    sidecars = {name: made.command(name) for name in made.containers if name != "auth"}
    assert set(sidecars) == {"mtls", "mtls-internal", "mtls-console"}
    processes = [subprocess.Popen(command) for command in sidecars.values()]
    try:
        yield made
    finally:
        for name, process in zip(sidecars, processes, strict=True):
            if sidecars[name][0] == "docker":
                command = ["docker", "rm", "--force", f"test-{name}"]
                subprocess.run(command, stdout=subprocess.DEVNULL)
            process.terminate()
            process.wait(timeout=30)
        for one in servers:
            one.should_exit = True
        for thread in threads:
            thread.join()


def wait_until_ready(pod: Pod) -> None:
    deadline = time.monotonic() + 60
    while not all((found := pod.is_ready()).values()):
        assert time.monotonic() < deadline, found
        time.sleep(0.2)


def trust(pod: Pod, who: str | None = None) -> ssl.SSLContext:
    context = ssl.create_default_context(cafile=str(pod.directory / "ca.crt"))
    if who:
        context.load_cert_chain(pod.directory / f"{who}.pem")
    return context


def test_the_pod_is_ready_and_answers_who_it_names(world: World, pod: Pod) -> None:
    wait_until_ready(pod)
    public = f"https://localhost:{pod.ports[8443]}"
    internal = f"https://localhost:{pod.ports[8444]}"
    # The gateway shows no certificate.
    assert (
        httpx.get(f"{public}/sign-in", headers=WRITTEN, verify=trust(pod)).status_code
        == 200
    )
    token = world.tokens(world.signed_in())["access_token"]
    form = {"token": token, "client_id": API, "client_secret": SECRETS[API]}
    with httpx.Client(verify=trust(pod, WHO)) as client:
        assert client.post(f"{internal}/introspect", data=form).json()["active"]
    for who in (None, "other.test.svc"):
        with pytest.raises(httpx.TransportError):
            httpx.get(f"{internal}/metrics", verify=trust(pod, who))


def test_the_console_answers_to_its_own_name_only(pod: Pod) -> None:
    """Even when another name leads to its port."""
    wait_until_ready(pod)
    url = f"https://localhost:{pod.ports[8445]}/enter"
    with httpx.Client(verify=trust(pod)) as client:
        assert client.get(url, headers=WRITTEN).status_code == 303
        wrong = {**WRITTEN, "Host": "auth.test"}
        assert client.get(url, headers=wrong).status_code == 421
        # Without the address that the gateway writes.
        assert client.get(url).status_code == 400


def test_the_pod_is_not_ready_without_its_database(world: World, pod: Pod) -> None:
    wait_until_ready(pod)
    with pytest.MonkeyPatch.context() as patch:

        def fail(*_: Any) -> None:
            raise SQLAlchemyError("no database")

        patch.setattr(type(world.service.sessions), "__call__", fail)
        assert not all(pod.is_ready().values())


def test_slow_connections_do_not_close_the_sidecar(pod: Pod) -> None:
    wait_until_ready(pod)
    context, url = trust(pod), f"https://localhost:{pod.ports[8443]}/jwks.json"
    slow = []
    for number in range(1000):
        plain = socket.create_connection(("127.0.0.1", pod.ports[8443]), timeout=10)
        opened = context.wrap_socket(plain, server_hostname="localhost")
        opened.sendall(b"GET / HTTP/1.1\r\nHost:")
        slow.append(opened)
        if number % 100 == 0:
            assert httpx.get(url, headers=WRITTEN, verify=context).status_code == 200
    assert httpx.get(url, headers=WRITTEN, verify=context).status_code == 200
    for opened in slow:
        with closing(opened):
            pass
