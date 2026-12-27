# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the tests of the attacks share."""

import base64
import hashlib
import json
import re
import secrets
from dataclasses import dataclass, field
from typing import Any

import cbor2
from auth_world import ISSUER, Browser
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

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


def add_passkey(browser: Browser, device: Authenticator) -> Any:
    asked = options(browser, "/account", "add-passkey").json()
    made = device.create(asked)
    return browser.submit("/account/passkeys", "/account", credential=made, name="Key")


def use_passkey(browser: Browser, device: Authenticator) -> Any:
    asked = options(browser, "/sign-in", "passkey").json()
    return browser.submit("/passkey", "/sign-in", credential=device.sign(asked))
