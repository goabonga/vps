# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the owner decides. A setting that is unknown, or unsafe, keeps the service from starting."""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any, Self

from vps_auth.mail import MailServer
from vps_auth.protocol.clients import (
    LONGEST_NAME,
    SCOPES,
    SHORTEST_SECRET,
    Client,
    digest,
)
from vps_auth.protocol.redirects import check_registered
from vps_auth.vault import Vault

DEFAULT_ISSUER = "http://localhost:8000"
# Two labels at least: "org" would be everybody.
DOMAIN = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+")
# The name of the console of the administrators among the applications.
CONSOLE = "console"
CLIENT_SETTINGS = {
    *("id", "name", "redirect_uris", "post_logout_redirect_uris"),
    *("backchannel_logout_uri", "audiences", "scopes", "roles", "first_party"),
    *("second_factor", "personal_tokens", "token_scopes", "device"),
    "service_scopes",
}

CHALLENGE, SIGN_UP_URI = "authorization_challenge", "sign_up_uri"


def read_object(name: str, content: object, known: set[str]) -> dict[str, Any]:
    if not isinstance(content, dict):
        raise ValueError(f"{name}: an object is expected")
    if unknown := sorted(set(content) - known):
        raise ValueError(f"{name}: unknown settings {', '.join(unknown)}")
    return content


def read_choice(name: str, values: dict[str, Any], key: str) -> bool:
    chosen = values.get(key, False)
    if not isinstance(chosen, bool):
        raise ValueError(f"{name}: {key} is true or false")
    return chosen


def read_declaration(content: object) -> Client:
    """What an application declares, without its secret: in the settings, or in the database.

    The rules are the ones of Client, wherever it comes from.
    """
    values = read_object("clients", content, CLIENT_SETTINGS)
    name = values.get("id")
    if not isinstance(name, str):
        raise ValueError("clients: each one needs an id")
    lists: dict[str, list[str]] = {}
    for key in (
        *("redirect_uris", "post_logout_redirect_uris"),
        *("audiences", "scopes", "roles", "token_scopes"),
    ):
        items = values.get(key, [])
        if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
            raise ValueError(f"{name}: {key} is a list of texts")
        lists[key] = items
    offered = values.get("service_scopes", {})
    if not isinstance(offered, dict) or not all(
        isinstance(words, str) for words in offered.values()
    ):
        raise ValueError(f"{name}: service_scopes has a text for each name")
    return Client(
        id=name,
        name=str(values.get("name") or name),
        secret_digest="",
        redirect_uris=frozenset(lists["redirect_uris"]),
        post_logout_redirect_uris=frozenset(lists["post_logout_redirect_uris"]),
        backchannel_logout_uri=str(values.get("backchannel_logout_uri", "")),
        audiences=tuple(lists["audiences"]),
        roles=frozenset(lists["roles"]),
        first_party=read_choice(name, values, "first_party"),
        second_factor=read_choice(name, values, "second_factor"),
        personal_tokens=read_choice(name, values, "personal_tokens"),
        token_scopes=frozenset(lists["token_scopes"]),
        device=read_choice(name, values, "device"),
        scopes=frozenset(lists["scopes"] or SCOPES),
        service_scopes=tuple(sorted(offered.items())),
    )


def read_client(content: object, secrets: Path | None) -> Client:
    # What only the settings can give: read_declaration refuses it, and so does the console.
    asks, page = False, ""
    if isinstance(content, dict):
        asks = read_choice("clients", content, CHALLENGE)
        page = content.get(SIGN_UP_URI, "")
        given = {CHALLENGE, SIGN_UP_URI}
        content = {key: value for key, value in content.items() if key not in given}
    if not isinstance(page, str):
        raise ValueError(f"clients: {SIGN_UP_URI} is a text")
    # The name is checked before it becomes the one of a file.
    client = replace(
        read_declaration(content), authorization_challenge=asks, sign_up_uri=page
    )
    name = client.id
    secret = read_file(secrets / name) if secrets else ""
    if client.device:
        if secret:
            raise ValueError(f"{name}: a device cannot keep a secret")
        return client
    if len(secret) < SHORTEST_SECRET:
        raise ValueError(f"{name}: no secret of {SHORTEST_SECRET} characters or more")
    return replace(client, secret_digest=digest(secret))


def console_of(address: str, product: str) -> Client:
    """The console signs its administrators in like any application, by a code.

    It has no secret: it runs in this process, and nobody else can use its codes.
    """
    return Client(
        id=CONSOLE,
        name=f"Administration of {product}"[:LONGEST_NAME],
        secret_digest="",
        redirect_uris=frozenset({f"{address}/back"}),
        post_logout_redirect_uris=frozenset({f"{address}/enter"}),
        scopes=frozenset({"openid"}),
        first_party=True,
        second_factor=True,
    )


def read_address(name: str, address: str) -> str:
    """The address of one of our ports."""
    # OpenID Connect Discovery, 3: neither a query nor a fragment. Here, no path either.
    if check_registered(address).count("/") != 2 or "?" in address:
        raise ValueError(f"{name} must be an address without a path")
    return address


def read_file(path: Path) -> str:
    try:
        return path.read_text().strip()
    except FileNotFoundError:
        return ""


@dataclass(frozen=True)
class Sizes:
    """The limits that depend on how many people use the service, and from where."""

    # For one address, in a second: everything, then what reaches the database without the
    # proof of a sign-in or the secret of an application.
    requests_a_second: int = 50
    pages_a_second: int = 10
    # For one address, in 15 minutes, but the emails in an hour.
    sign_ins_of_one_address: int = 50
    emails_of_one_address: int = 20
    client_errors_of_one_address: int = 100
    device_starts_of_one_address: int = 20
    # From everybody. More of them is an attack: in 15 minutes for the sign-ins and the errors
    # of the applications, in an hour for the emails and the devices.
    wrong_sign_ins: int = 200
    client_errors: int = 200
    emails: int = 100
    device_codes: int = 100

    @classmethod
    def read(cls, content: object) -> Self:
        values = read_object("limits", content, {item.name for item in fields(cls)})
        for name, value in values.items():
            if type(value) is not int or not 0 < value <= 1_000_000:
                raise ValueError(f"limits: {name} is from 1 to 1000000")
        return cls(**values)


@dataclass(frozen=True)
class Settings:
    vault: Vault = field(repr=False)
    issuer: str = DEFAULT_ISSUER
    product_name: str = "Accounts"
    # Our own hosts, and what is under them. An application that is added in the console signs
    # in without asking, and is called at a sign-out, only there.
    own_domains: tuple[str, ...] = ()
    # Where the administrators find the console. Without an address, there is none.
    console: str = ""
    sign_up: bool = False
    # For everybody. The administrators need one in any case.
    second_factor: bool = False
    # The longest life of a personal token.
    personal_token_days: int = 90
    clients: Mapping[str, Client] = field(default_factory=dict)
    mail: MailServer | None = None
    limits: Sizes = field(default_factory=Sizes)
    # The header where the proxy in front adds the address of who calls, at its end.
    address_header: str = ""

    @property
    def sign_up_open(self) -> bool:
        """Nobody signs up without an email that proves the address."""
        return self.sign_up and self.mail is not None

    @classmethod
    def from_environment(cls, environment: Mapping[str, str]) -> Self:
        issuer = read_address(
            "AUTH_ISSUER", environment.get("AUTH_ISSUER") or DEFAULT_ISSUER
        )
        if console := environment.get("AUTH_CONSOLE_ADDRESS", ""):
            read_address("AUTH_CONSOLE_ADDRESS", console)
            if console == issuer:
                raise ValueError("the console does not share the address of the pages")
        if not (keys := environment.get("AUTH_ENCRYPTION_KEYS_FILE")):
            raise ValueError("AUTH_ENCRYPTION_KEYS_FILE is required")
        content: object = {}
        if path := environment.get("AUTH_SETTINGS"):
            content = json.loads(Path(path).read_text())
        values = read_object(
            "settings",
            content,
            {
                *("product_name", "sign_up", "second_factor"),
                *("personal_token_days", "clients", "limits", "own_domains"),
            },
        )
        days = values.get("personal_token_days", cls.personal_token_days)
        if type(days) is not int or not 0 < days <= 366:
            raise ValueError("settings: personal_token_days is from 1 to 366")
        domains = values.get("own_domains", [])
        if not isinstance(domains, list) or not all(
            isinstance(one, str) and DOMAIN.fullmatch(one) for one in domains
        ):
            raise ValueError("settings: own_domains is a list of names of hosts")
        listed = values.get("clients", [])
        if not isinstance(listed, list):
            raise ValueError("settings: clients is a list")

        def directory(name: str) -> Path | None:
            return Path(environment[name]) if environment.get(name) else None

        secrets = directory("AUTH_CLIENT_SECRETS")
        clients = [read_client(item, secrets) for item in listed]
        if len({client.id for client in clients}) != len(clients):
            raise ValueError("settings: two clients have the same id")
        if any(client.id == CONSOLE for client in clients):
            raise ValueError(f"settings: no application has the id {CONSOLE}")
        product = str(values.get("product_name") or cls.product_name)
        if console:
            clients.append(console_of(console, product))
        mail = directory("SMTP_DIRECTORY")
        return cls(
            vault=Vault.read(Path(keys).read_text()),
            issuer=issuer,
            product_name=product,
            console=console,
            own_domains=tuple(domains),
            sign_up=read_choice("settings", values, "sign_up"),
            second_factor=read_choice("settings", values, "second_factor"),
            personal_token_days=days,
            clients={client.id: client for client in clients},
            limits=Sizes.read(values.get("limits", {})),
            mail=MailServer.read(mail) if mail else None,
            address_header=environment.get("AUTH_ADDRESS_HEADER", ""),
        )
