# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of the catalogue: who publishes, and what everybody sees."""

import hashlib
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

ROUTE = "/api/chevetre/packages"


def catalogue(client: TestClient) -> dict[str, Any]:
    answer: dict[str, Any] = client.get("/api/chevetre/catalogue").json()
    return answer


def test_the_catalogue_opens_without_any_setting(client: TestClient) -> None:
    answer = catalogue(client)

    assert answer["solutions"] == []
    assert answer["offer"]["month"] == 1900
    assert answer["offer"]["year"] == 19000


def test_a_published_version_is_shown(publisher: Any, client: TestClient) -> None:
    package = publisher.package("1.0.0")

    assert publisher.send(client, package).status_code == 201

    (solution,) = catalogue(client)["solutions"]
    assert solution["slug"] == "paid-server"
    assert not solution["free"]
    (version,) = solution["versions"]
    assert version["number"] == "1.0.0"
    assert version["changelog"] == "- What 1.0.0 changes."
    assert version["sha256"] == hashlib.sha256(package.read_bytes()).hexdigest()
    # The titles only: the text is for the subscribers.
    assert version["docs"] == [{"slug": "first-steps", "title": "First steps"}]
    assert catalogue(client)["signers"] == [publisher.public_key]


def test_the_versions_are_in_order_of_number(
    publisher: Any, client: TestClient
) -> None:
    for number in ("1.9.0", "1.10.0", "1.2.3"):
        package = publisher.package(number, title=f"Server {number}")
        assert publisher.send(client, package).status_code == 201

    (solution,) = catalogue(client)["solutions"]
    numbers = [version["number"] for version in solution["versions"]]
    assert numbers == ["1.10.0", "1.9.0", "1.2.3"]
    # A fix of an old version does not bring its description back.
    assert solution["title"] == "Server 1.10.0"


def test_a_published_version_never_changes(publisher: Any, client: TestClient) -> None:
    first = publisher.package("1.0.0")
    assert publisher.send(client, first).status_code == 201
    assert publisher.send(client, first).status_code == 200

    other = publisher.send(client, publisher.package("1.0.0", note="More."))
    assert other.status_code == 409
    assert other.json()["detail"]["code"] == "published"


def test_a_paid_solution_does_not_become_free(
    publisher: Any, client: TestClient
) -> None:
    publisher.send(client, publisher.package("1.0.0"))

    answer = publisher.send(client, publisher.package("1.1.0", free=True))

    assert answer.json()["detail"]["code"] == "free-changed"
    assert client.get("/api/chevetre/samples/paid-server/1.0.0").status_code == 404


def test_a_sample_is_downloaded_without_an_account(
    publisher: Any, client: TestClient
) -> None:
    package = publisher.package("1.0.0", slug="sample", free=True)
    publisher.send(client, package)

    answer = client.get("/api/chevetre/samples/sample/1.0.0")

    assert answer.content == package.read_bytes()
    assert 'filename="sample-1.0.0.zip"' in answer.headers["content-disposition"]


def test_a_paid_solution_is_not_a_sample(publisher: Any, client: TestClient) -> None:
    publisher.send(client, publisher.package("1.0.0"))

    assert client.get("/api/chevetre/samples/paid-server/1.0.0").status_code == 404


@pytest.mark.parametrize(
    "path",
    [
        "..%2f..%2fetc%2fpasswd/1.0.0",
        "sample/..%2f1.0.0",
        "sample/1.0.0%00",
        "sample/1.0.0%0a",
        "sample/99999999999.0.0",
        "%c0%ae%c0%ae/1.0.0",
    ],
)
def test_a_path_never_leaves_the_catalogue(
    publisher: Any, client: TestClient, path: str
) -> None:
    publisher.send(client, publisher.package("1.0.0", slug="sample", free=True))

    assert client.get(f"/api/chevetre/samples/{path}").status_code in (404, 422)


def test_only_the_key_of_the_catalogue_publishes(
    publisher: Any, client: TestClient, tmp_path: Path
) -> None:
    (tmp_path / "other").mkdir()
    stranger = type(publisher)(tmp_path / "other")

    answer = stranger.send(client, stranger.package("1.0.0"))

    assert answer.status_code == 403
    assert catalogue(client)["solutions"] == []


def test_nobody_publishes_without_a_key_in_the_settings(
    publisher: Any, api_of: Any
) -> None:
    answer = publisher.send(api_of.client(signers=()), publisher.package("1.0.0"))

    assert answer.status_code == 403


def test_the_signature_is_the_one_of_this_file(
    publisher: Any, client: TestClient
) -> None:
    headers = publisher.headers(publisher.package("1.0.0"))
    other = publisher.package("2.0.0").read_bytes()

    assert client.put(ROUTE, content=other, headers=headers).status_code == 403
    digest = {**headers, "Chevetre-Sha512": hashlib.sha512(other).hexdigest()}
    assert client.put(ROUTE, content=other, headers=digest).status_code == 403
    assert client.put(ROUTE, content=other).status_code == 422


def test_a_signed_file_that_is_not_a_package_is_refused(
    publisher: Any, client: TestClient, tmp_path: Path
) -> None:
    """Even the publisher cannot send a secret by mistake."""
    package = publisher.package("1.0.0")
    with zipfile.ZipFile(package) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    manifest = json.loads(files["paid-server-1.0.0/MANIFEST.json"])
    manifest["files"][".env"] = hashlib.sha256(b"A=1").hexdigest()
    files["paid-server-1.0.0/MANIFEST.json"] = json.dumps(manifest).encode()
    files["paid-server-1.0.0/.env"] = b"A=1"
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    forged = tmp_path / "forged.zip"
    forged.write_bytes(content.getvalue())

    answer = publisher.send(client, forged)

    assert answer.status_code == 422
    assert "may hold a secret" in answer.json()["detail"]["message"]


def test_the_command_makes_signs_and_checks_a_package(
    publisher: Any, tmp_path: Path
) -> None:
    publisher.package("1.0.0")
    source = tmp_path / "paid-server-1.0.0-source"
    output = tmp_path / "dist"

    def run(*arguments: str) -> str:
        command = [sys.executable, "-m", "vps_api.chevetre", *arguments]
        return subprocess.run(
            command, check=True, capture_output=True, text=True
        ).stdout

    run("build", str(source), "--output", str(output))
    package = output / "paid-server-1.0.0.zip"
    run("sign", str(package), "--key", str(publisher.key))

    assert "paid-server 1.0.0" in run("check", str(package))
    assert (output / "paid-server-1.0.0.zip.sig").exists()
    command = ["sha256sum", "--check", "paid-server-1.0.0.zip.sha256"]
    subprocess.run(command, cwd=output, check=True)


def test_a_lost_package_is_put_back_when_it_is_sent_again(
    client: TestClient, publisher: Any, settings: Any
) -> None:
    package = publisher.package("1.0.0", slug="sample", free=True)
    assert publisher.send(client, package).status_code == 201
    for file in settings.catalogue.iterdir():
        file.unlink()
    path = "/api/chevetre/samples/sample/1.0.0"
    assert client.get(path).status_code == 503

    assert publisher.send(client, package).status_code == 200

    assert client.get(path).content == package.read_bytes()
