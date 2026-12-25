# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What is offered: each model is a file of models/, and never code.

Another directory may add some: INFERENCE_CATALOGUE. spaces/check.py writes these files from
the id of a model on Hugging Face. A file that is wrong, or whose licence does not clearly
allow a commercial use, stops the api at its start.
"""

import re
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field, fields
from math import ceil
from pathlib import Path
from typing import Any

# Thousandths of a credit.
CREDIT = 1000
MODELS_HERE = Path(__file__).with_name("models")

# What a hardware costs an hour, in millionths of a dollar: huggingface.co/pricing, 24 December
# 2026. Then its memory for a model, in GB.
PRICES = {
    "cpu-basic": 0,
    "cpu-upgrade": 30_000,
    "t4-small": 400_000,
    "l4x1": 800_000,
    "a10g-small": 1_000_000,
    "l40sx1": 1_800_000,
    "a100-large": 2_500_000,
}
MEMORY = {
    "cpu-basic": 16,
    "cpu-upgrade": 32,
    "t4-small": 16,
    "l4x1": 24,
    "a10g-small": 24,
    "l40sx1": 48,
    "a100-large": 80,
}

# What is asked of a model: its route, and what its price is for.
TASKS = {
    "chat": ("/v1/chat/completions", "1000 tokens"),
    "embeddings": ("/v1/embeddings", "1000 tokens"),
    "rerank": ("/v1/rerank", "1000 tokens"),
    "transcription": ("/v1/audio/transcriptions", "minute of sound"),
    "speech": ("/v1/audio/speech", "1000 characters"),
    "generation": ("/v1/images/generations", "picture"),
    "edit": ("/v1/images/edits", "picture"),
    "pipeline": ("/v1/pipelines", "request"),
    "images": ("/v1/images/", "picture"),
}
ENGINES = {
    "llama": {"chat", "embeddings", "rerank"},
    "vllm": {"chat", "embeddings", "rerank"},
    "torch": {"transcription", "speech", "generation", "edit", "pipeline"},
    "photo": {"images"},
}
# "vision": a message may hold pictures. "tools": the model may ask for a function.
ABILITIES = {"stream", "tools", "vision", "json"}

# The licences that allow a commercial use without a condition on the use itself.
FREE = {
    "MIT",
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "ISC",
    "CC0-1.0",
    "CC-BY-4.0",
}
# They allow it and forbid some uses, that the customers must accept too: the model waits for
# a word of the owner, INFERENCE_ACCEPTED_LICENSES.
CONDITIONAL = {"CreativeML-OpenRAIL-M", "OpenRAIL++-M", "Llama", "Gemma"}


@dataclass(frozen=True)
class Weights:
    """The files of a model, at one revision that cannot change."""

    repository: str
    revision: str
    # For a model in one file (GGUF), then what reads its pictures.
    file: str = ""
    sha256: str = ""
    projector: str = ""
    projector_sha256: str = ""
    # In all, in bytes.
    size: int = 0


@dataclass(frozen=True)
class Model:
    name: str
    title: str
    task: str
    engine: str
    license: str
    # Where the weights come from, in a sentence.
    origin: str
    # What a request costs, in credits: see TASKS for the unit.
    credits: float
    hardware: str = "cpu-upgrade"
    weights: Weights | None = None
    # How it was really run, with what. Empty: its engine supports it, and nobody tried.
    tried: str = ""
    # The words that its licence asks to show.
    attribution: str = ""
    # What the owner must accept first: on the data of the model, or a gate of its author.
    risk: str = ""
    # What it holds, with the answer, in tokens.
    context: int = 0
    abilities: tuple[str, ...] = ()
    # What the engine must know: the voices, the steps, the kind of pipeline.
    options: dict[str, Any] = field(default_factory=dict)
    # Several operations may share a Space. By default each model has its own.
    space: str = ""

    @property
    def machine(self) -> str:
        return self.space or self.name

    @property
    def price(self) -> int:
        """In thousandths of a credit."""
        return round(self.credits * CREDIT)

    @property
    def unit(self) -> str:
        return TASKS[self.task][1]


def model_from(name: str, values: dict[str, Any]) -> Model:
    known = {one.name for one in fields(Model)} - {"name"}
    if unknown := set(values) - known:
        raise ValueError(f"{name}: unknown {', '.join(sorted(unknown))}")
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,38}[a-z0-9]", name):
        raise ValueError(f"{name}: a name has small letters, digits, dots and dashes")
    values = {**values, "abilities": tuple(values.get("abilities", ()))}
    if "weights" in values:
        values["weights"] = Weights(**values["weights"])
    model = Model(name=name, **values)
    if model.task not in ENGINES.get(model.engine, ()):
        raise ValueError(f"{name}: the engine {model.engine} does no {model.task}")
    if model.hardware not in PRICES:
        raise ValueError(f"{name}: unknown hardware {model.hardware}")
    if set(model.abilities) - ABILITIES:
        raise ValueError(f"{name}: unknown abilities")
    if model.license not in FREE | CONDITIONAL:
        raise ValueError(f"{name}: {model.license} does not clearly allow a sale")
    if model.license.startswith("CC-BY") and not model.attribution:
        raise ValueError(f"{name}: {model.license} asks for an attribution")
    if model.price < 1:
        raise ValueError(f"{name}: a price is needed")
    if model.task == "chat" and model.context < 512:
        raise ValueError(f"{name}: its context is needed")
    if model.engine != "photo":
        check_weights(name, model)
    return model


def check_weights(name: str, model: Model) -> None:
    weights = model.weights
    if not weights or not re.fullmatch("[0-9a-f]{40}", weights.revision):
        raise ValueError(f"{name}: a repository and its whole revision are needed")
    if not re.fullmatch(r"\w[\w.-]{0,95}/\w[\w.-]{0,95}", weights.repository, re.ASCII):
        raise ValueError(f"{name}: a repository is written owner/name")
    if model.engine != "llama":
        return
    for file, digest in (
        (weights.file, weights.sha256),
        (weights.projector, weights.projector_sha256),
    ):
        if file and not re.fullmatch(r"\w[\w./-]*\.gguf", file, re.ASCII):
            raise ValueError(f"{name}: llama.cpp reads .gguf files")
        if file and not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError(f"{name}: the SHA-256 of each file is needed")
    if not weights.file or ("vision" in model.abilities) != bool(weights.projector):
        raise ValueError(f"{name}: a file is needed, and a projector for the pictures")


def read(directories: Iterable[Path]) -> dict[str, Model]:
    """The models of some directories. A name that comes again replaces the first one."""
    found = {}
    for directory in directories:
        for path in sorted(directory.glob("*.toml")):
            name = path.name.removesuffix(".toml")
            try:
                found[name] = model_from(name, tomllib.loads(path.read_text()))
            except TypeError as error:
                raise ValueError(f"{name}: {error}") from error
    return found


def price_of(model: Model, count: float = 1) -> int:
    """In thousandths of a credit, rounded up, for some tokens, characters, minutes or
    pictures."""
    if model.unit.startswith("1000"):
        count /= 1000
    return ceil(round(model.price * count, 6))


# What a credit is worth at the lowest price of the example plans, 29 euros for 500, in
# millionths of a dollar.
WORTH = 62_000
# What a start is paid for, in seconds: until the machine answers, then before its pause.
STARTS = 600


def start_price(hourly: int) -> int:
    """What a start costs to the customer who caused it, in thousandths of a credit.

    A processor is so cheap that its starts are in the price of the requests.
    """
    if hourly < 100_000:
        return 0
    half_more = 1.5 * hourly * STARTS / 3600
    return ceil(half_more / WORTH * 2) * CREDIT // 2
