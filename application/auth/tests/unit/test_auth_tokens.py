# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The signed tokens: what they say, and the ones that are refused."""

import base64
import hashlib
import hmac
import json
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from hypothesis import given
from hypothesis import strategies as st

from vps_auth.protocol import tokens
from vps_auth.protocol.discovery import document
from vps_auth.protocol.tokens import (
    ACCESS,
    IDENTITY,
    LOGOUT,
    InvalidToken,
    Issuer,
    SigningKey,
    claims_of,
    jwks,
)

NOW = 1_800_000_000
URL = "https://auth.test"
KEY, OLD, OTHER = SigningKey.generate(), SigningKey.generate(), SigningKey.generate()
ISSUER = Issuer(URL, KEY, [KEY.private.public_key(), OLD.private.public_key()])


def access(issuer: Issuer = ISSUER, **changed: Any) -> str:
    values = {
        "subject": "me",
        "client_id": "app",
        "audiences": ["api"],
        "scopes": ["openid", "email"],
        "grant": "grant",
        "identifier": "one",
        "now": NOW,
    }
    return issuer.access_token(**{**values, **changed})


def identity(**changed: Any) -> str:
    values = {
        "subject": "me",
        "client_id": "app",
        "session": "session",
        "authenticated_at": NOW - 9,
        "methods": ["pwd", "otp"],
        "now": NOW,
    }
    return ISSUER.id_token(**{**values, **changed})


def part(content: object) -> str:
    text = json.dumps(content).encode()
    return base64.urlsafe_b64encode(text).rstrip(b"=").decode()


def test_an_access_token_says_what_rfc_9068_asks() -> None:
    token = access()
    claims = ISSUER.read(token, ACCESS, NOW)

    assert claims == {
        "iss": URL,
        "sub": "me",
        "client_id": "app",
        "aud": [URL, "api"],
        "scope": "email openid",
        "iat": NOW,
        "exp": NOW + 300,
        "jti": "one",
        "grant": "grant",
    }
    assert jwt.get_unverified_header(token) == {
        "alg": "RS256",
        "typ": "at+jwt",
        "kid": KEY.id,
    }


def test_an_id_token_says_what_openid_connect_asks() -> None:
    claims = ISSUER.read(identity(nonce="nonce"), IDENTITY, NOW)

    assert claims["aud"] == "app"
    assert (claims["nonce"], claims["sid"]) == ("nonce", "session")
    assert (claims["auth_time"], claims["amr"]) == (NOW - 9, ["otp", "pwd"])
    assert "nonce" not in ISSUER.read(identity(), IDENTITY, NOW)


def test_the_claims_of_the_server_win() -> None:
    claims = ISSUER.read(identity(claims={"sub": "x", "iss": "x"}), IDENTITY, NOW)
    assert (claims["sub"], claims["iss"]) == ("me", URL)


def test_a_logout_token_has_its_event_and_no_nonce() -> None:
    token = ISSUER.logout_token(
        subject="me", client_id="app", session="s", identifier="one", now=NOW
    )
    claims = ISSUER.read(token, LOGOUT, NOW)
    assert claims["events"] == {tokens.LOGOUT_EVENT: {}}
    assert "nonce" not in claims


@pytest.mark.parametrize(
    ("token", "wanted"),
    [(access(), IDENTITY), (access(), LOGOUT), (identity(), ACCESS)],
)
def test_a_kind_is_never_taken_for_another(token: str, wanted: str) -> None:
    with pytest.raises(InvalidToken, match="kind"):
        ISSUER.read(token, wanted, NOW)


def test_a_token_ends() -> None:
    ISSUER.read(access(), ACCESS, NOW + 299)
    with pytest.raises(InvalidToken, match="expired"):
        ISSUER.read(access(), ACCESS, NOW + 300)
    assert ISSUER.read(access(), ACCESS, NOW + 9999, expired=True)["sub"] == "me"


def test_the_previous_key_is_accepted_while_it_is_published() -> None:
    ISSUER.read(access(Issuer(URL, OLD, [])), ACCESS, NOW)
    with pytest.raises(InvalidToken, match="key"):
        ISSUER.read(access(Issuer(URL, OTHER, [])), ACCESS, NOW)


def test_another_issuer_is_refused() -> None:
    with pytest.raises(InvalidToken, match="signed"):
        ISSUER.read(access(Issuer("https://auth.test.evil", KEY, [])), ACCESS, NOW)


def forged() -> dict[str, str]:
    """What an attacker makes with the public key, and the claims of a real token."""
    public = KEY.private.public_key()
    pem = public.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    der = public.public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    claims = {**ISSUER.read(access(), ACCESS, NOW), "sub": "admin"}
    found = {}
    for name, secret in {"pem": pem, "der": der, "empty": b""}.items():
        head = part({"alg": "HS256", "typ": ACCESS, "kid": KEY.id})
        signed = f"{head}.{part(claims)}"
        mac = hmac.new(secret, signed.encode(), hashlib.sha256).digest()
        end = base64.urlsafe_b64encode(mac).rstrip(b"=").decode()
        found[f"HS256 with the public key in {name}"] = f"{signed}.{end}"
    for algorithm in ("none", "None", "RS256"):
        head = part({"alg": algorithm, "typ": ACCESS, "kid": KEY.id})
        found[f"no signature, alg {algorithm}"] = f"{head}.{part(claims)}."
    mine = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    headers = {"typ": ACCESS, "kid": KEY.id}
    embedded = {**headers, "jwk": jwks([mine.public_key()])["keys"][0]}
    found["another key"] = jwt.encode(claims, mine, "RS256", headers)
    found["a key in the header"] = jwt.encode(claims, mine, "RS256", embedded)
    found["another algorithm"] = jwt.encode(claims, KEY.private, "PS256", headers)
    critical = {**headers, "crit": ["x"], "x": 1}
    found["an unknown critical header"] = jwt.encode(
        claims, KEY.private, "RS256", critical
    )
    real = access().split(".")
    found["the claims of another token"] = ".".join([real[0], part(claims), real[2]])
    return found


@pytest.mark.parametrize("name", forged().keys())
def test_a_forged_token_is_refused(name: str) -> None:
    with pytest.raises(InvalidToken):
        ISSUER.read(forged()[name], ACCESS, NOW)


@given(st.text(max_size=200))
def test_any_text_is_refused(text: str) -> None:
    with pytest.raises(InvalidToken):
        ISSUER.read(text, ACCESS, NOW)


@given(st.integers(min_value=0), st.integers(1, 255))
def test_any_change_of_the_signature_is_refused(place: int, change: int) -> None:
    head, body, end = access().split(".")
    content = bytearray(base64.urlsafe_b64decode(end + "=" * (-len(end) % 4)))
    content[place % len(content)] ^= change
    end = base64.urlsafe_b64encode(content).rstrip(b"=").decode()
    with pytest.raises(InvalidToken):
        ISSUER.read(f"{head}.{body}.{end}", ACCESS, NOW)


def test_only_public_members_are_published() -> None:
    (key,) = jwks([KEY.private.public_key()])["keys"]
    assert key.keys() == {"e", "kty", "n", "kid", "use", "alg"}
    assert (key["kid"], key["alg"], key["use"]) == (KEY.id, "RS256", "sig")
    assert KEY.private.key_size == 3072
    assert "private" not in repr(KEY)


def test_the_thumbprint_of_rfc_7638() -> None:
    """The example of its section 3.1."""
    text = (
        "0vx7agoebGcQSuuPiLJXZptN9nndrQmbXEps2aiAFbWhM78LhWx4cbbfAAtVT86zwu1RK7aPFFxuhDR1L6tSoc_"
        "BJECPebWKRXjBZCiFV4n3oknjhMstn64tZ_2W-5JsGY4Hc5n9yBXArwl93lqt7_RN5w6Cf0h4QyQ5v-65YGjQR0_F"
        "DW2QvzqY368QQMicAtaSqzs8KJZgnYb9c7d0zgdAZHzu6qMQvRL5hajrn1n91CbOpbISD08qNLyrdkt-bFTWhAI4v"
        "MQFh6WeZu0fM4lFd2NcRwr3XPksINHaQ-G_xBniIqbw0Ls1jF44-csFCur-kEgU8awapJzKnqDKgw"
    )
    number = int.from_bytes(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)))
    key = rsa.RSAPublicNumbers(65537, number).public_key()
    assert tokens.thumbprint(key) == "NzbLsXh8uDCcd-6MNwXF4W_7noWXFZAfHkxZsRGC9Xs"


def test_a_scope_only_gives_its_claims() -> None:
    assert claims_of(["openid"], "me@test", ["administrator"]) == {}
    assert claims_of(["email"], "me@test", []) == {
        "email": "me@test",
        "email_verified": True,
    }
    assert claims_of(["roles"], "me@test", ["administrator"]) == {
        "roles": ["administrator"]
    }


def test_the_discovery_only_names_what_exists() -> None:
    found = document(URL)
    assert found["issuer"] == URL
    assert found["response_types_supported"] == ["code"]
    assert found["code_challenge_methods_supported"] == ["S256"]
    assert found["id_token_signing_alg_values_supported"] == ["RS256"]
    assert found["request_uri_parameter_supported"] is False
    assert not {"registration_endpoint", "introspection_endpoint"} & found.keys()
