# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The passkeys, with an authenticator made of a key and nothing else."""

import base64
import hashlib
import json
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

import cbor2
import pytest
from auth_world import ISSUER, ME, PASSWORD, Browser, World
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select

from vps_auth.models import Passkey
from vps_auth.sign_ins import start

PRESENT, VERIFIED, ATTESTED = 1, 4, 64


def encode(content: bytes) -> str:
    return base64.urlsafe_b64encode(content).rstrip(b"=").decode()


def decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


@dataclass
class Authenticator:
    """What a phone does, and what a dishonest one can change."""

    key: ec.EllipticCurvePrivateKey = field(
        default_factory=lambda: ec.generate_private_key(ec.SECP256R1())
    )
    identifier: bytes = field(default_factory=lambda: secrets.token_bytes(16))
    count: int = 0
    origin: str = ISSUER
    host: str = "auth.test"
    flags: int = PRESENT | VERIFIED

    def client_data(self, kind: str, challenge: str) -> bytes:
        content = {"type": kind, "challenge": challenge, "origin": self.origin}
        return json.dumps(content).encode()

    def data(self, flags: int) -> bytes:
        self.count += 1
        host = hashlib.sha256(self.host.encode()).digest()
        return host + bytes([flags]) + self.count.to_bytes(4, "big")

    def answer(self, response: dict[str, str]) -> str:
        name = encode(self.identifier)
        content = {
            "id": name,
            "rawId": name,
            "type": "public-key",
            "clientExtensionResults": {},
            "response": response,
        }
        return json.dumps(content)

    def create(self, options: dict[str, Any]) -> str:
        numbers = self.key.public_key().public_numbers()
        x, y = (n.to_bytes(32, "big") for n in (numbers.x, numbers.y))
        public = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: x, -3: y})
        size = len(self.identifier).to_bytes(2, "big")
        data = self.data(self.flags | ATTESTED)
        data += bytes(16) + size + self.identifier + public
        attestation = {"fmt": "none", "attStmt": {}, "authData": data}
        client = self.client_data("webauthn.create", options["challenge"])
        return self.answer(
            {
                "clientDataJSON": encode(client),
                "attestationObject": encode(cbor2.dumps(attestation)),
            }
        )

    def sign(self, options: dict[str, Any]) -> str:
        client = self.client_data("webauthn.get", options["challenge"])
        data = self.data(self.flags)
        signed = data + hashlib.sha256(client).digest()
        signature = self.key.sign(signed, ec.ECDSA(hashes.SHA256()))
        return self.answer(
            {
                "clientDataJSON": encode(client),
                "authenticatorData": encode(data),
                "signature": encode(signature),
            }
        )


def options(browser: Browser, page: str, purpose: str) -> Any:
    found = re.search(r'name="csrf" value="(\w+)"', browser.get(page).text)
    assert found
    headers = {"Origin": ISSUER, "X-CSRF": found[1]}
    return browser.post("/passkey/options", json={"purpose": purpose}, headers=headers)


def add(browser: Browser, device: Authenticator) -> Any:
    asked = options(browser, "/account", "add-passkey").json()
    made = device.create(asked)
    return browser.submit("/account/passkeys", "/account", credential=made, name="Key")


def use(browser: Browser, device: Authenticator) -> Any:
    asked = options(browser, "/sign-in", "passkey").json()
    return browser.submit("/passkey", "/sign-in", credential=device.sign(asked))


def entered(answer: Any) -> bool:
    return bool(answer.headers.get("location") == "/account")


def test_a_passkey_opens_the_account_alone(world: World) -> None:
    browser, device = world.signed_in(), Authenticator()
    assert "recovery codes" in add(browser, device).text
    other = world.browser()
    assert entered(use(other, device))
    assert "Key" in other.get("/account").text
    token = world.tokens(other)["access_token"]
    assert world.is_active(token)


def test_a_passkey_is_a_second_factor(world: World) -> None:
    device = Authenticator()
    add(world.signed_in(), device)
    browser = world.browser()
    answer = browser.submit("/sign-in", email=ME, password=PASSWORD)
    assert answer.headers["location"] == "/second-factor"
    asked = options(browser, "/second-factor", "second-factor").json()
    assert asked["allowCredentials"][0]["id"] == encode(device.identifier)
    signed = device.sign(asked)
    assert entered(browser.submit("/passkey", "/second-factor", credential=signed))


@pytest.mark.parametrize(
    "changed",
    [
        {"origin": "https://evil.test"},
        {"origin": "http://auth.test"},
        {"host": "evil.test"},
        {"flags": PRESENT},
        {"flags": 0},
        {"key": ec.generate_private_key(ec.SECP256R1())},
        {"identifier": b"unknown"},
        {"count": -1},
    ],
)
def test_a_passkey_that_is_not_right_is_refused(
    world: World, changed: dict[str, Any]
) -> None:
    device = Authenticator()
    add(world.signed_in(), device)
    for name, value in changed.items():
        setattr(device, name, value)
    assert not entered(use(world.browser(), device))


def test_a_passkey_of_another_site_cannot_be_added(world: World) -> None:
    browser = world.signed_in()
    for device in (
        Authenticator(origin="https://evil.test"),
        Authenticator(host="evil.test"),
        Authenticator(flags=PRESENT),
    ):
        assert add(browser, device).status_code == 400


def test_an_answer_works_once(world: World) -> None:
    device = Authenticator()
    add(world.signed_in(), device)
    browser = world.browser()
    signed = device.sign(options(browser, "/sign-in", "passkey").json())
    for expected in (True, False):
        answer = browser.submit("/passkey", "/sign-in", credential=signed)
        assert entered(answer) is expected


def test_an_answer_is_for_one_browser(world: World) -> None:
    device = Authenticator()
    add(world.signed_in(), device)
    signed = device.sign(options(world.browser(), "/sign-in", "passkey").json())
    other = world.browser()
    options(other, "/sign-in", "passkey")
    assert not entered(other.submit("/passkey", "/sign-in", credential=signed))


def test_the_passkey_of_another_is_not_a_second_factor(world: World) -> None:
    world.open_account("friend@mail.test")
    mine, theirs = Authenticator(), Authenticator()
    add(world.signed_in(), mine)
    add(world.signed_in("friend@mail.test"), theirs)
    browser = world.browser()
    browser.submit("/sign-in", email=ME, password=PASSWORD)
    signed = theirs.sign(options(browser, "/second-factor", "second-factor").json())
    answer = browser.submit("/passkey", "/second-factor", credential=signed)
    assert not entered(answer)


def test_a_disabled_account_has_no_passkey(world: World) -> None:
    device = Authenticator()
    add(world.signed_in(), device)
    world.admin("disable", ME)
    assert not entered(use(world.browser(), device))


def test_a_passkey_is_removed(world: World) -> None:
    device = Authenticator()
    browser = world.signed_in()
    add(browser, device)
    with world.service.sessions() as db:
        identifier = str(db.scalars(select(Passkey.id)).one())
    browser.submit("/account/passkeys/remove", "/account", passkey=identifier)
    assert not entered(use(world.browser(), device))
    # The recovery codes went away with the last factor.
    assert entered(world.browser().submit("/sign-in", email=ME, password=PASSWORD))


@pytest.mark.parametrize("sent", ["", "[]", "{}", '{"rawId": 1}', "[" * 5000])
def test_what_is_not_a_passkey_is_refused(world: World, sent: str) -> None:
    browser = world.browser()
    options(browser, "/sign-in", "passkey")
    answer = browser.submit("/passkey", "/sign-in", credential=sent)
    assert answer.status_code == 400


def test_a_recovery_ends_the_session_that_a_passkey_opens_meanwhile(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The passkey was just added by somebody else, who signs in while the owner recovers."""
    key = Authenticator()
    add(world.signed_in(), key)
    owner, thief = world.browser("198.51.100.7"), world.browser("203.0.113.9")
    owner.submit("/recover", email=ME)
    found = re.search(r"/link\?token=\S+", world.mailbox.messages[-1][2])
    assert found
    path, opened = found[0], threading.Event()

    def slowly(*given: Any, **named: Any) -> str:
        token = start(*given, **named)
        given[1].flush()
        opened.set()
        time.sleep(1)
        return token

    monkeypatch.setattr("vps_auth.web.pages.start", slowly)
    with ThreadPoolExecutor(1) as pool:
        entered = pool.submit(use, thief, key)
        assert opened.wait(10)
        changed = owner.submit("/link", path, password="another long sentence")
        assert changed.status_code == 200
        entered.result()
    assert thief.get("/account").status_code == 303
