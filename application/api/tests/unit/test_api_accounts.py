# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of who may call the api, with accounts that answer anything."""

import asyncio
import base64
import datetime
import ssl
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import httpx
import pytest
import trustme
from fastapi.testclient import TestClient

from vps_api.accounts import LONGEST_TOKEN, Accounts, Certificate
from vps_api.main import create_app, personal
from vps_bdd.engine import create_engine, create_sessions

# Nothing listens there.
SESSIONS = create_sessions(
    create_engine({"DATABASE_URL": "postgresql://vps@127.0.0.1:1/vps"})
)
TOKEN = "header.payload.signature"  # noqa: S105
GOOD = {"active": True, "sub": "somebody", "aud": ["issuer", "vps-api"], "roles": []}
BEARER = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def secret_file(tmp_path: Path) -> Path:
    path = tmp_path / "secret"
    path.write_text("the-secret\n")
    return path


@contextmanager
def open_api(
    secret_file: Path, answer: Callable[[httpx.Request], Any]
) -> Iterator[TestClient]:
    transport = httpx.MockTransport(answer)
    accounts = Accounts(
        "https://accounts.test", "vps-api", secret_file, None, transport
    )
    with TestClient(create_app([], SESSIONS, accounts)) as client:
        yield client


def says(content: Any, status: int = 200) -> Callable[[httpx.Request], httpx.Response]:
    return lambda _: httpx.Response(status, json=content)


def test_without_the_accounts_nothing_is_personal() -> None:
    client = TestClient(create_app([], SESSIONS))

    assert client.get("/api/me", headers=BEARER).status_code == 404
    assert client.get("/api/admin", headers=BEARER).status_code == 404
    assert "/api/me" not in client.get("/api/openapi.json").json()["paths"]


def test_the_token_goes_in_the_body_with_the_secret_of_the_api(
    secret_file: Path,
) -> None:
    asked = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return httpx.Response(200, json={**GOOD, "roles": ["reader", "admin"]})

    with open_api(secret_file, answer) as api:
        response = api.get("/api/me", headers=BEARER)
        assert response.json() == {"id": "somebody", "roles": ["admin", "reader"]}
        assert response.headers["cache-control"] == "no-store"
        # Another secret counts at once.
        secret_file.write_text("the-next-one")
        api.get("/api/me", headers=BEARER)

    pairs = [base64.b64decode(one.headers["authorization"].split()[1]) for one in asked]
    assert pairs == [b"vps-api:the-secret", b"vps-api:the-next-one"]
    assert asked[0].content == f"token={TOKEN}".encode()
    assert str(asked[0].url) == "https://accounts.test/introspect"


@pytest.mark.parametrize(
    "header",
    [
        None,
        "",
        "Bearer",
        f"Basic {TOKEN}",
        "Bearer a b",
        "Bearer é",
        "Bearer " + "a" * (LONGEST_TOKEN + 1),
    ],
    ids=["none", "empty", "no token", "basic", "two", "not ascii", "too long"],
)
def test_what_is_not_a_token_is_not_asked(
    secret_file: Path, header: str | None
) -> None:
    def answer(_: httpx.Request) -> httpx.Response:
        raise AssertionError("the accounts were asked")

    headers = {} if header is None else {"Authorization": header.encode("latin-1")}
    with open_api(secret_file, answer) as api:
        response = api.get("/api/me", headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"].startswith("Bearer")
    assert response.headers["cache-control"] == "no-store"


def test_a_cookie_is_never_a_token(secret_file: Path) -> None:
    with open_api(secret_file, says(GOOD)) as api:
        for name in ("Authorization", "access_token", "__Host-vps-session"):
            api.cookies.set(name, TOKEN)
        response = api.get("/api/me")

    assert response.status_code == 401
    # RFC 6750, 3: nothing is said of a token that was not there.
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "content",
    [
        {"active": False},
        {**GOOD, "active": "true"},
        {**GOOD, "active": 1},
        {**GOOD, "aud": ["issuer", "another-api"]},
        # A text that holds the name is not a list that has it.
        {**GOOD, "aud": "not-vps-api-but-longer"},
        {key: value for key, value in GOOD.items() if key != "aud"},
        {**GOOD, "sub": ""},
        {**GOOD, "sub": None},
    ],
)
def test_a_token_that_is_not_for_this_api_is_refused(
    secret_file: Path, content: dict[str, Any]
) -> None:
    with open_api(secret_file, says(content)) as api:
        response = api.get("/api/me", headers=BEARER)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == 'Bearer error="invalid_token"'


@pytest.mark.parametrize("roles", [None, "admin", {"admin": True}, [["admin"]], []])
def test_a_role_is_only_the_one_that_is_listed(secret_file: Path, roles: Any) -> None:
    with open_api(secret_file, says({**GOOD, "roles": roles})) as api:
        response = api.get("/api/admin", headers=BEARER)
        assert api.get("/api/me", headers=BEARER).json()["roles"] == []

    assert response.status_code == 403
    assert "insufficient_scope" in response.headers["www-authenticate"]
    assert response.headers["cache-control"] == "no-store"


def test_the_role_opens_its_route(secret_file: Path) -> None:
    with open_api(secret_file, says({**GOOD, "roles": ["admin"]})) as api:
        response = api.get("/api/admin", headers=BEARER)

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "answer",
    [
        says({"error": "invalid_client"}, 401),
        says({**GOOD}, 500),
        says({**GOOD}, 302),
        says([GOOD]),
        lambda _: httpx.Response(200, text="<html>"),
    ],
    ids=["secret", "error", "redirection", "a list", "not json"],
)
def test_an_answer_that_is_not_one_is_a_refusal(secret_file: Path, answer: Any) -> None:
    with open_api(secret_file, answer) as api:
        response = api.get("/api/me", headers=BEARER)

    assert response.status_code == 503
    assert "www-authenticate" not in response.headers


def test_the_public_routes_need_neither_the_accounts_nor_the_secret(
    secret_file: Path, caplog: pytest.LogCaptureFixture
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"refused {TOKEN}", request=request)

    with open_api(secret_file, answer) as api:
        assert api.get("/api/me", headers=BEARER).status_code == 503
        secret_file.unlink()
        assert api.get("/api/me", headers=BEARER).status_code == 503
        assert api.get("/api/health").status_code == 200
        assert api.get("/api/version").status_code == 200
        assert api.get("/api/ready").json()["detail"] == "the database does not answer"
    assert "the accounts do not answer: ConnectError" in caplog.text
    assert TOKEN not in caplog.text


def test_it_does_not_wait_for_more_than_two_seconds(secret_file: Path) -> None:
    class Slow(httpx.AsyncBaseTransport):
        async def handle_async_request(self, _: httpx.Request) -> httpx.Response:
            await asyncio.sleep(30)
            raise AssertionError("it waited")

    accounts = Accounts("https://accounts.test", "vps-api", secret_file, None, Slow())
    with TestClient(create_app([], SESSIONS, accounts)) as api:
        before = time.monotonic()
        response = api.get("/api/me", headers=BEARER)

    assert response.status_code == 503
    assert 1.9 < time.monotonic() - before < 3


def test_settings_come_from_the_environment(tmp_path: Path) -> None:
    read = Accounts.from_environment
    assert read({}) is None

    local = {"ACCOUNTS_URL": "http://127.0.0.1:8001/", "ACCOUNTS_SECRET_FILE": "/s"}
    assert read(local) == Accounts("http://127.0.0.1:8001", "vps-api", Path("/s"))
    named = read({**local, "ACCOUNTS_CLIENT": "other"})
    assert named and named.name == "other"

    for wrong in (
        {"ACCOUNTS_URL": "http://127.0.0.1:8001"},
        # Without its files, the certificate of the accounts would not be checked.
        {**local, "ACCOUNTS_URL": "https://accounts.test"},
        {**local, "ACCOUNTS_TLS_CA_FILE": "/ca"},
    ):
        with pytest.raises(ValueError, match="ACCOUNTS_"):
            read(wrong)


class Shown(BaseHTTPRequestHandler):
    """Answers who showed a certificate with its date."""

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers["Content-Length"]))
        assert isinstance(self.connection, ssl.SSLSocket)
        shown = self.connection.getpeercert()
        assert shown
        content = str({**GOOD, "sub": shown["notAfter"]}).replace("'", '"')
        body = content.replace("True", "true").encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_: Any) -> None:
        pass


def test_it_shows_its_certificate_and_a_renewed_one(
    secret_file: Path, tmp_path: Path
) -> None:
    ours, other = trustme.CA(), trustme.CA()

    def write(day: int) -> None:
        end = datetime.datetime(2040, 1, day, tzinfo=datetime.UTC)
        made = ours.issue_cert("api.test.svc", not_after=end)
        made.private_key_pem.write_to_path(tmp_path / "tls.key")
        chain = b"".join(one.bytes() for one in made.cert_chain_pems)
        (tmp_path / "tls.crt").write_bytes(chain)

    write(1)
    ours.cert_pem.write_to_path(tmp_path / "ca.crt")
    other.cert_pem.write_to_path(tmp_path / "other.crt")

    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ours.issue_cert("127.0.0.1").configure_cert(context)
    ours.configure_trust(context)
    context.verify_mode = ssl.CERT_REQUIRED
    server = HTTPServer(("127.0.0.1", 0), Shown)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()

    def ask(authority: str) -> httpx.Response:
        with TestClient(create_app([], SESSIONS, known(authority))) as api:
            first = api.get("/api/me", headers=BEARER)
            write(2)
            second: httpx.Response = api.get("/api/me", headers=BEARER)
            assert first.status_code == second.status_code
            if first.status_code == 200:
                assert "Jan  1" in first.json()["id"]
                assert "Jan  2" in second.json()["id"]
            return second

    def known(authority: str) -> Accounts:
        files = (tmp_path / authority, tmp_path / "tls.crt", tmp_path / "tls.key")
        url = f"https://127.0.0.1:{server.server_port}"
        return Accounts(url, "vps-api", secret_file, Certificate(*map(str, files)))

    try:
        assert ask("ca.crt").status_code == 200
        write(1)
        assert ask("other.crt").status_code == 503
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


# What each route asks for. A new route is written here too: none is public by accident.
ROUTES = {
    "GET /api/docs": "nothing",
    "GET /api/openapi.json": "nothing",
    "GET /api/health": "nothing",
    "GET /api/ready": "nothing",
    "GET /api/version": "nothing",
    "GET /api/me": "somebody",
    "GET /api/admin": "admin",
}


def names_of(app: Any) -> set[str]:
    """Each method of each route, those of the included routers too."""
    found = set()
    waiting = list(app.routes)
    for route in waiting:
        inside = getattr(route, "effective_route_contexts", None)
        if inside:
            waiting += inside()
            continue
        methods = set(getattr(route, "methods", None) or {"ANY"}) - {"HEAD"}
        found |= {f"{method} {route.path}" for method in methods}
    return found


def test_every_route_says_what_it_asks_for(secret_file: Path) -> None:
    accounts = Accounts("https://accounts.test", "vps-api", secret_file)

    assert names_of(create_app([], SESSIONS, accounts)) == set(ROUTES)


@pytest.mark.parametrize("name", ROUTES)
def test_a_route_only_opens_to_who_it_is_for(secret_file: Path, name: str) -> None:
    method, path = name.split(" ")
    wanted = {"nothing": 0, "somebody": 1}.get(ROUTES[name], 2)

    def refused(roles: list[str], headers: dict[str, str]) -> bool:
        with open_api(secret_file, says({**GOOD, "roles": roles})) as api:
            answer = api.request(method, path, headers=headers)
        return answer.status_code in {401, 403}

    assert refused(["admin"], {}) == (wanted > 0)
    assert refused(["reader"], BEARER) == (wanted > 1)
    assert not refused([ROUTES[name]], BEARER)


def test_a_personal_route_that_asks_for_nothing_is_not_public(
    secret_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(personal, "routes", list(personal.routes))
    personal.add_api_route("/forgotten", lambda: "open", methods=["GET"])

    with open_api(secret_file, says(GOOD)) as api:
        assert api.get("/api/forgotten").status_code == 401
        assert api.get("/api/forgotten", headers=BEARER).status_code == 200


def test_the_accounts_are_asked_once_for_a_request(secret_file: Path) -> None:
    asked = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return httpx.Response(200, json={**GOOD, "roles": ["admin"]})

    with open_api(secret_file, answer) as api:
        assert api.get("/api/admin", headers=BEARER).status_code == 200

    assert len(asked) == 1
