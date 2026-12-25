# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Fixtures of the functional tests of the api."""

import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest

from vps_api.carafe.hubeau import HubEau


def wait_until_ready(url: str, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"the server exited with status {process.returncode}")
        try:
            if httpx.get(f"{url}/api/health", timeout=1).status_code == 200:
                return
        except httpx.TransportError:
            time.sleep(0.1)
    raise RuntimeError(f"the server did not answer on {url}")


@pytest.fixture(scope="session")
def api_url(free_port: Callable[[], int]) -> Iterator[str]:
    """URL of the api under test.

    API_BASE_URL when it is set (a container, a deployment); otherwise a
    server started on a free port for the session.
    """
    url = os.environ.get("API_BASE_URL")
    if url:
        yield url.rstrip("/")
        return
    port = free_port()
    command = [sys.executable, "-m", "uvicorn", "vps_api.main:app"]
    options = ["--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"]
    process = subprocess.Popen(command + options)
    url = f"http://127.0.0.1:{port}"
    try:
        wait_until_ready(url, process)
        yield url
    finally:
        process.terminate()
        process.wait(timeout=10)


@pytest.fixture(scope="session")
def api(api_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=api_url, timeout=5) as client:
        yield client


class Source:
    """A double of the public service of the water analyses, that filters as it does."""

    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []
        self.links: list[dict[str, str]] = []
        self.asked: list[httpx.Request] = []
        # The most results that it gives in one answer.
        self.most = 5000
        self.away = False

    def add(self, day: str, code: str, text: str, network: str = "035000001") -> None:
        self.rows.append(
            {
                "code_prelevement": f"S{day}",
                "date_prelevement": f"{day}T10:00:00Z",
                "code_parametre_se": code,
                "libelle_parametre": code,
                "resultat_alphanumerique": text,
                "resultat_numerique": 0.0,
                "libelle_unite": "mg/L",
                "limite_qualite_parametre": "<=50 mg/L",
                "reseaux": [{"code": network, "nom": "BOURG"}],
            }
        )

    def link(self, town: str, network: str, year: str, district: str) -> None:
        self.links.append(
            {
                "code_commune": town,
                "code_reseau": network,
                "nom_reseau": "BOURG",
                "nom_quartier": district,
                "annee": year,
            }
        )

    def open(self) -> HubEau:
        return HubEau(httpx.MockTransport(self.answer))

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        if self.away:
            return httpx.Response(503)
        asked = request.url.params
        if request.url.path.endswith("/communes_udi"):
            years = asked["annee"].split(",")
            found: list[Any] = [
                link
                for link in self.links
                if link["code_commune"] == asked["code_commune"]
                and link["annee"] in years
            ]
        else:
            first = asked.get("date_min_prelevement", "0")
            last = asked.get("date_max_prelevement", "9")
            codes = asked.get("code_parametre_se", "").split(",")
            found = [
                row
                for row in self.rows
                if first <= row["date_prelevement"][:10] <= last
                and row["reseaux"][0]["code"] == asked["code_reseau"]
                and (codes == [""] or row["code_parametre_se"] in codes)
            ]
            found.sort(key=lambda row: str(row["date_prelevement"]), reverse=True)
        given = found[: min(self.most, int(asked["size"]))]
        status = 200 if len(given) == len(found) else 206
        return httpx.Response(status, json={"count": len(found), "data": given})


@pytest.fixture
def source() -> Source:
    return Source()
