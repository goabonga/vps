# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The commands of the owner: what would be published."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

from vps_api.inference.catalogue import MODELS_HERE, read

HERE = Path(__file__).resolve().parents[1]


def command(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"spaces_{name}", HERE / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    # Its dataclasses look for it there.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


publish = command("publish")


def test_a_space_is_told_its_model_by_variables() -> None:
    models = read([MODELS_HERE])
    given = publish.variables(models["smolvlm-256m"])
    assert set(given) == {
        *("TASK", "REPOSITORY", "REVISION", "CONTEXT"),
        *("FILE", "SHA256", "PROJECTOR", "PROJECTOR_SHA256"),
    }
    assert publish.variables(models["sky"]) == {}
    assert "voices" in publish.variables(models["pocket-tts-english"])["OPTIONS"]


def test_every_model_has_a_recipe() -> None:
    for model in read([MODELS_HERE]).values():
        assert publish.dockerfile(model, model.hardware).exists()
        assert model.engine == "photo" or publish.variables(model)["TASK"] == model.task


def test_nothing_is_published_without_a_word(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert publish.main(["qwen3-1.7b", "example/qwen3"]) == 0
    assert "nothing was done: add --yes" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        publish.main(["unknown", "example/x"])
    with pytest.raises(SystemExit):
        publish.main(["qwen3-32b", "example/x", "--hardware", "cpu-upgrade"])
