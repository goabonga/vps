# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What a model needs, and whether it may be offered."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from vps_api.inference.catalogue import read

HERE = Path(__file__).resolve().parents[1]


def command(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"spaces_{name}", HERE / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    # Its dataclasses look for it there.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


check = command("check")


def gguf(**changes: Any) -> dict[str, Any]:
    """What Hugging Face says of a model of 2 GB for llama.cpp."""
    file = {
        "rfilename": "m-Q4_K_M.gguf",
        "size": 2 * 10**9,
        "lfs": {"sha256": "b" * 64},
    }
    said = {
        "id": "example/some-GGUF",
        "sha": "a" * 40,
        "gated": False,
        "tags": ["license:apache-2.0"],
        "pipeline_tag": "text-generation",
        "gguf": {"architecture": "qwen3", "context_length": 40960},
        "siblings": [{"rfilename": "README.md", "size": 1}, file],
    }
    return said | changes


def drawing(size: int, **changes: Any) -> dict[str, Any]:
    said = {
        "id": "example/draws",
        "sha": "a" * 40,
        "tags": ["license:apache-2.0"],
        "pipeline_tag": "text-to-image",
        "config": {"diffusers": {"_class_name": "FluxPipeline"}},
        "siblings": [
            {"rfilename": "transformer/model.safetensors", "size": size},
            # The same weights again, for another library.
            {"rfilename": "model.safetensors", "size": size},
        ],
    }
    return said | changes


def test_what_it_writes_is_an_entry_of_the_catalogue(tmp_path: Path) -> None:
    found = check.examine(gguf())
    assert (found.problems, found.engine, found.task) == ([], "llama", "chat")
    (tmp_path / "some.toml").write_text(check.written("some", found))
    model = read([tmp_path])["some"]
    assert (model.hardware, model.context) == ("cpu-upgrade", 8192)
    assert model.tried == ""
    assert "Nobody tried it" in check.told(found)


@pytest.mark.parametrize(
    ("info", "problem"),
    [
        (gguf(tags=[]), "no licence"),
        (gguf(tags=["license:cc-by-nc-4.0"]), "cc-by-nc-4.0"),
        (gguf(gguf={"architecture": "unheard"}), "does not know unheard"),
        (gguf(siblings=[{"rfilename": "pytorch_model.bin"}]), "can run code"),
        (drawing(90 * 10**9), "no single graphics card"),
        (drawing(10**9, pipeline_tag="text-to-video"), "no engine here"),
        (drawing(10**9, pipeline_tag="image-to-image"), "an instruction"),
        (drawing(10**9, pipeline_tag="text-to-speech"), "a licence of its own"),
    ],
)
def test_what_cannot_be_offered_is_refused(info: dict[str, Any], problem: str) -> None:
    found = check.examine(info)
    assert any(problem in one for one in found.problems), found.problems
    assert "not supported" in check.told(found)


def test_the_hardware_follows_the_size() -> None:
    hardware = [
        check.examine(drawing(size * 10**9)).hardware for size in (4, 14, 30, 55)
    ]
    assert hardware == ["t4-small", "l4x1", "l40sx1", "a100-large"]


def test_a_gate_and_a_condition_wait_for_the_owner() -> None:
    found = check.examine(gguf(gated="manual", tags=["license:llama3.1"]))
    assert (found.problems, found.license) == ([], "Llama")
    assert len(found.notes) == 2
    assert 'risk = "gate-some"' in check.written("some", found)
