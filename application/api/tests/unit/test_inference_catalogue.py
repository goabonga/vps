# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The catalogue: what a file may say of a model, and what it is refused for."""

import re
from pathlib import Path
from typing import Any

import pytest

from vps_api.inference.catalogue import (
    CONDITIONAL,
    CREDIT,
    MEMORY,
    MODELS_HERE,
    PRICES,
    TASKS,
    model_from,
    price_of,
    read,
    start_price,
)

WEIGHTS = {
    "repository": "example/model-GGUF",
    "revision": "a" * 40,
    "file": "model.gguf",
    "sha256": "b" * 64,
}
GGUF: dict[str, Any] = {
    "title": "A model",
    "task": "chat",
    "engine": "llama",
    "license": "MIT",
    "origin": "Somewhere.",
    "credits": 0.05,
    "context": 4096,
    "weights": WEIGHTS,
}


def test_every_model_of_the_catalogue_can_be_read() -> None:
    models = read([MODELS_HERE])
    assert {model.task for model in models.values()} == set(TASKS)
    for model in models.values():
        size = model.weights.size if model.weights else 0
        assert size < MEMORY[model.hardware] * 1e9, model.name
        # The words on a trial say when, and with what.
        assert not model.tried or re.match("[0-9]+ December 2026, ", model.tried)


@pytest.mark.parametrize(
    "change",
    [
        {"license": "CC-BY-NC-4.0"},
        {"license": "unknown"},
        {"license": "CC-BY-4.0"},
        {"task": "speech"},
        {"engine": "pickle"},
        {"hardware": "zero-a10g"},
        {"credits": 0},
        {"context": 0},
        {"abilities": ["vision"]},
        {"abilities": ["fly"]},
        {"surprise": 1},
        {"weights": {"repository": "example/model", "revision": "main"}},
        {"weights": {**WEIGHTS, "repository": "../model"}},
        {"weights": {**WEIGHTS, "file": "model.bin"}},
        {"weights": {**WEIGHTS, "sha256": ""}},
    ],
)
def test_a_wrong_file_is_refused(change: dict[str, Any]) -> None:
    assert model_from("good", GGUF).machine == "good"
    with pytest.raises(ValueError, match="good"):
        model_from("good", {**GGUF, **change})


def test_another_directory_adds_and_replaces(tmp_path: Path) -> None:
    text = (MODELS_HERE / "qwen3-1.7b.toml").read_text()
    (tmp_path / "mine.toml").write_text(text)
    (tmp_path / "qwen3-1.7b.toml").write_text(
        re.sub("title = .*", 'title = "Mine"', text)
    )
    models = read([MODELS_HERE, tmp_path])
    assert len(models) == len(read([MODELS_HERE])) + 1
    assert (models["mine"].task, models["qwen3-1.7b"].title) == ("chat", "Mine")


def test_the_prices_are_rounded_up_and_the_starts_follow_the_hardware() -> None:
    model = model_from("good", GGUF)
    assert price_of(model, 1) == 1
    assert price_of(model, 100_000) == 5 * CREDIT
    starts = [start_price(price) for price in PRICES.values()]
    assert starts == sorted(starts)
    # In thousandths of a credit, for the processors, a T4, an L4 and an A100.
    assert starts[:4] == [0, 0, 2000, 3500]
    assert starts[-1] == 10_500


def test_a_licence_with_conditions_is_known_as_such() -> None:
    models = read([MODELS_HERE])
    assert models["llama-3.1-8b"].license in CONDITIONAL
    # Made from Stable Diffusion, whatever its page says.
    assert models["instruct-pix2pix"].license in CONDITIONAL
