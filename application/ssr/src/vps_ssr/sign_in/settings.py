# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the sign-in needs. A setting that is missing or unsafe keeps the server from starting."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Self
from urllib.parse import urlsplit

LOCAL = {"localhost", "127.0.0.1"}


def read_origin(name: str, text: str) -> str:
    """An address without a path, in HTTPS unless it stays on this machine."""
    parts = urlsplit(text)
    if text != f"{parts.scheme}://{parts.netloc}" or not parts.hostname:
        raise ValueError(f"{name} is an address without a path")
    if parts.username is not None or text != text.lower():
        raise ValueError(f"{name} is written as a browser writes an origin")
    if parts.scheme != "https" and (
        parts.scheme != "http" or parts.hostname not in LOCAL
    ):
        raise ValueError(f"{name} starts with https://")
    return text


@dataclass(frozen=True)
class Files:
    """Mutual TLS: the authority of the others, and what this server shows them."""

    ca: str
    certificate: str
    key: str

    @classmethod
    def read(cls, environment: Mapping[str, str]) -> Self | None:
        names = ("INTERNAL_TLS_CA_FILE", "INTERNAL_TLS_CERT_FILE")
        found = [environment.get(one, "") for one in (*names, "INTERNAL_TLS_KEY_FILE")]
        if any(found) and not all(found):
            raise ValueError(
                "INTERNAL_TLS_CA_FILE, _CERT_FILE and _KEY_FILE go together"
            )
        return cls(*found) if all(found) else None


@dataclass(frozen=True)
class SignInSettings:
    """issuer: the accounts, as the browser finds them.
    address: the page, as the browser finds it. The accounts know its two addresses.
    api: where this server finds the api. sessions: the Redis of the sessions."""

    issuer: str
    address: str
    api: str
    sessions: str
    secret_file: Path
    keys_file: Path
    client: str = "vps-ssr"
    # Whether the accounts let anybody open one: the page then offers it.
    sign_up: bool = False
    # Whether the password is typed on our page. The accounts must know this client for it.
    on_page: bool = False
    # The header where the proxy in front adds the address of who calls, at its end.
    address_header: str = ""
    # The authority of the certificate of the issuer, when it is not a public one.
    issuer_ca: str = ""
    # For the api and for Redis.
    internal: Files | None = None

    @property
    def secure(self) -> bool:
        return self.address.startswith("https://")

    @classmethod
    def from_environment(cls, environment: Mapping[str, str]) -> Self | None:
        """None without SIGN_IN_ISSUER: nobody signs in."""
        if not (issuer := environment.get("SIGN_IN_ISSUER", "")):
            return None

        def needed(name: str) -> str:
            if not (value := environment.get(name, "")):
                raise ValueError(f"SIGN_IN_ISSUER needs {name}")
            return value

        api, sessions = needed("INTERNAL_API_URL"), needed("REDIS_URL")
        files = Files.read(environment)
        for name, inside in (
            ("INTERNAL_API_URL", api.startswith("https://")),
            ("REDIS_URL", sessions.startswith("rediss://")),
        ):
            if inside != bool(files):
                raise ValueError(f"{name} with TLS goes with INTERNAL_TLS_*")

        def chosen(name: str) -> bool:
            if (value := environment.get(name) or "false") not in {"true", "false"}:
                raise ValueError(f"{name} is true or false")
            return value == "true"

        return cls(
            issuer=read_origin("SIGN_IN_ISSUER", issuer),
            address=read_origin("SIGN_IN_ADDRESS", needed("SIGN_IN_ADDRESS")),
            api=api.rstrip("/"),
            sessions=sessions,
            secret_file=Path(needed("SIGN_IN_SECRET_FILE")),
            keys_file=Path(needed("SIGN_IN_KEYS_FILE")),
            client=environment.get("SIGN_IN_CLIENT") or cls.client,
            sign_up=chosen("SIGN_UP"),
            on_page=chosen("SIGN_IN_ON_PAGE"),
            address_header=environment.get("ADDRESS_HEADER", ""),
            issuer_ca=environment.get("SIGN_IN_CA_FILE", ""),
            internal=files,
        )
