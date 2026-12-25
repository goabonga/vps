# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The settings of the inference, from the environment. Without them, nothing is computed.

Money is only spent with a budget, and customers are only served by hardware that is paid: the
terms of Hugging Face do not say that the free one may be used for them. See docs/inference.md.
"""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from vps_api.chevetre.settings import Wording
from vps_api.inference.catalogue import (
    CONDITIONAL,
    MODELS_HERE,
    PRICES,
    Model,
    read,
)
from vps_bdd.spaces import Budget, Rules

HUB = "https://huggingface.co"

# A machine that is not at Hugging Face: it always runs, and this api neither starts nor pays it.
OWN = "own"

# How many requests share a machine, and how long one may last, in seconds.
USUAL = {
    "llama": {"slots": 2},
    "vllm": {"slots": 4, "start": 1800},
    "torch": {"slots": 1, "start": 1800, "lease": 300},
    "photo": {"slots": 1},
}

WORDING = Wording(
    brand="Aiguillage",
    opened="Your keys",
    delivery="the service to begin at once",
    delivered="the service to begin at once",
    kept_unpaid="Until it is paid, your keys are refused and nothing is charged.",
    kept="Then, your keys are refused.",
    blocked="Its keys are refused.",
)


@dataclass(frozen=True)
class Host:
    """A machine that computes some of the models."""

    rules: Rules
    url: str
    # owner/name on Hugging Face. Empty for a machine of one's own.
    repository: str = ""
    hardware: str = OWN
    engine: str = "llama"

    @property
    def for_customers(self) -> bool:
        return self.hardware == OWN or bool(self.rules.price)


@dataclass(frozen=True)
class Settings:
    hosts: tuple[Host, ...] = ()
    budget: Budget = Budget()
    hub: str = HUB
    # The token that starts, pauses and reads the state. The other one only calls the Spaces.
    admin_token: str = field(default="", repr=False)
    call_token: str = field(default="", repr=False)
    # Who may use everything without a subscription: to try, on free hardware too.
    owners: frozenset[str] = frozenset()
    owner_credits: int = 1000
    # Where Hugging Face agreed in writing that free hardware serves customers.
    agreement: str = ""
    accepted_risks: frozenset[str] = frozenset()
    # The licences that forbid some uses, which the terms of this service repeat.
    accepted_licenses: frozenset[str] = frozenset()
    catalogue: Mapping[str, Model] = field(default_factory=lambda: read([MODELS_HERE]))
    # How long a request waits for a machine that starts, in seconds.
    wait: int = 60
    # How long the result of a job is kept, in minutes.
    keep: int = 60

    def host(self, name: str) -> Host | None:
        return next((one for one in self.hosts if one.rules.name == name), None)

    def sold(self, name: str) -> bool:
        """Whether a model is for the customers, and not only for the owner."""
        model = self.catalogue[name]
        host = self.host(model.machine)
        return bool(
            host and (host.for_customers or self.agreement) and not self.closed(model)
        )

    def closed(self, model: Model) -> str:
        """What the owner did not accept yet. Empty when nothing is missing."""
        if model.license in CONDITIONAL and model.license not in self.accepted_licenses:
            return "license"
        if model.risk and model.risk not in self.accepted_risks:
            return "terms" if model.risk.startswith("gate-") else "data"
        return ""

    @classmethod
    def from_environment(cls, environment: Mapping[str, str]) -> "Settings":
        """Fails when a setting is wrong, so that a wrong deployment does not start."""
        get = {name: value.strip() for name, value in environment.items()}.get
        hub = (get("INFERENCE_HUB_URL") or HUB).rstrip("/")
        more = get("INFERENCE_CATALOGUE")
        catalogue = read([MODELS_HERE, *([Path(more)] if more else [])])
        hosts = hosts_of(get("INFERENCE_SPACES", ""), hub, catalogue)
        admin, call = get("HF_ADMIN_TOKEN", ""), get("HF_CALL_TOKEN", "")
        if any(host.repository for host in hosts):
            if not admin or not call:
                raise ValueError("a Space needs HF_ADMIN_TOKEN and HF_CALL_TOKEN")
            if admin == call:
                raise ValueError("HF_ADMIN_TOKEN and HF_CALL_TOKEN must differ")
        day = cents(get("INFERENCE_BUDGET_DAY"), "INFERENCE_BUDGET_DAY")
        month = cents(get("INFERENCE_BUDGET_MONTH"), "INFERENCE_BUDGET_MONTH")
        customer_day = get("INFERENCE_BUDGET_CUSTOMER_DAY")
        customer_month = get("INFERENCE_BUDGET_CUSTOMER_MONTH")
        risks = names(get("INFERENCE_ACCEPTED_RISKS"))
        if unknown := risks - {model.risk for model in catalogue.values()}:
            raise ValueError(f"INFERENCE_ACCEPTED_RISKS: unknown {sorted(unknown)}")
        licenses = names(get("INFERENCE_ACCEPTED_LICENSES"))
        if unknown := licenses - CONDITIONAL:
            raise ValueError(f"INFERENCE_ACCEPTED_LICENSES: unknown {sorted(unknown)}")
        return cls(
            hosts=hosts,
            budget=Budget(
                day=day,
                month=month,
                customer_day=cents(customer_day, "INFERENCE_BUDGET_CUSTOMER_DAY")
                if customer_day
                else day,
                customer_month=cents(customer_month, "INFERENCE_BUDGET_CUSTOMER_MONTH")
                if customer_month
                else month,
            ),
            hub=hub,
            admin_token=admin,
            call_token=call,
            owners=frozenset(one.lower() for one in names(get("INFERENCE_OWNERS"))),
            owner_credits=whole(get("INFERENCE_OWNER_CREDITS"), 1000),
            agreement=get("INFERENCE_HF_AGREEMENT", ""),
            accepted_risks=risks,
            accepted_licenses=licenses,
            catalogue=catalogue,
            wait=whole(get("INFERENCE_WAIT_SECONDS"), 60),
            keep=whole(get("INFERENCE_KEEP_MINUTES"), 60),
        )


def names(text: str | None) -> frozenset[str]:
    return frozenset(one.strip() for one in (text or "").split(",") if one.strip())


def whole(text: str | None, default: int) -> int:
    if not text:
        return default
    if not re.fullmatch(r"[1-9]\d{0,6}", text, re.ASCII):
        raise ValueError("a setting of the inference must be a whole number, 1 or more")
    return int(text)


def cents(text: str | None, name: str) -> int:
    """Cents of a dollar, in millionths of a dollar."""
    if not text:
        return 0
    if not re.fullmatch(r"\d{1,7}", text, re.ASCII):
        raise ValueError(f"{name} must be a whole number of cents of a dollar")
    return int(text) * 10_000


def hosts_of(text: str, hub: str, catalogue: Mapping[str, Model]) -> tuple[Host, ...]:
    """INFERENCE_SPACES: a list in JSON. See docs/inference.md."""
    if not text:
        return ()
    try:
        hosts = tuple(host_from(one, hub, catalogue) for one in json.loads(text))
    except (ValueError, TypeError, KeyError) as error:
        raise ValueError(f"INFERENCE_SPACES is wrong: {error}") from error
    if len({host.rules.name for host in hosts}) != len(hosts):
        raise ValueError("INFERENCE_SPACES: a name comes twice")
    return hosts


def host_from(values: dict[str, Any], hub: str, catalogue: Mapping[str, Model]) -> Host:
    values = dict(values)
    name, repository = values.pop("name"), values.pop("repository", "")
    model = next((one for one in catalogue.values() if one.machine == name), None)
    if not model:
        raise ValueError("the name of a Space is the one of a model of the catalogue")
    own = OWN if not repository else model.hardware
    url, hardware = values.pop("url", ""), values.pop("hardware", own)
    engine = model.engine
    if not repository:
        if hardware != OWN or urlsplit(url).scheme not in ("http", "https"):
            raise ValueError(f"{name} needs a repository, or only the url of a machine")
        return Host(rules_of(name, 0, values, engine), url.rstrip("/"), engine=engine)
    if not re.fullmatch(r"\w[\w.-]{0,95}/\w[\w.-]{0,95}", repository, re.ASCII):
        raise ValueError(f"the repository of {name} is written owner/name")
    if hardware not in PRICES:
        # ZeroGPU too: it only runs Gradio, on the quota of the account that calls.
        raise ValueError(f"the hardware of {name} is one of {', '.join(PRICES)}")
    if hub == HUB:
        if url:
            raise ValueError(f"{name}: the url of a Space comes from its repository")
        # The token of the calls goes there, and nowhere else.
        url = "https://" + re.sub(r"[/._]", "-", repository.lower()) + ".hf.space"
    return Host(
        rules_of(name, PRICES[hardware], values, engine),
        url.rstrip("/"),
        repository,
        hardware,
        engine,
    )


def rules_of(name: str, price: int, values: dict[str, Any], engine: str) -> Rules:
    allowed = {"slots", "queue", "idle", "start", "lease"}
    if unknown := set(values) - allowed:
        raise ValueError(f"{name}: unknown {', '.join(sorted(unknown))}")
    if not all(type(value) is int and value > 0 for value in values.values()):
        raise ValueError(f"{name}: {', '.join(sorted(allowed))} are whole numbers")
    return Rules(name=name, price=price, **{**USUAL[engine], **values})
