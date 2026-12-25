# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The correction of Pillow: it is installed, it works, and it does not outlive its use."""

import importlib.util
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from types import ModuleType

import pytest

HERE = Path(__file__).resolve().parents[1]
PATCH = HERE / "pillow"
PATCHED = "13.0.0+cve.2026.137940"


def module(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, PATCH / f"{name}.py")
    assert spec and spec.loader
    found = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


def test_the_example_of_the_advisory_stops_nothing() -> None:
    command = [sys.executable, str(PATCH / "example.py")]
    done = subprocess.run(command, capture_output=True, text=True)
    assert done.returncode == 0, f"stopped: {done.returncode} {done.stderr}"
    assert done.stdout.split() == [PATCHED, "0", "-2147483648", "1"]


def test_the_patch_ends_with_the_release_that_corrects_it() -> None:
    lock = tomllib.loads((HERE.parent / "uv.lock").read_text())
    [version] = [one["version"] for one in lock["package"] if one["name"] == "pillow"]
    release = tuple(map(int, version.partition("+")[0].split(".")[:2]))
    assert release < (13, 1), (
        f"Pillow {version} has the correction: end the patch, see spaces/pillow/pyproject.toml"
    )
    assert version == PATCHED, f"Pillow {version} does not have the correction"


@pytest.mark.parametrize(
    "recipe", ["photo/Dockerfile", "torch/Dockerfile", "torch/Dockerfile.gpu"]
)
def test_the_images_of_the_spaces_install_it(recipe: str) -> None:
    text = (HERE / recipe).read_text()
    [listed] = re.findall(r"--require-hashes -r (\S+)", text)
    assert text.index("--no-index /wheels/*.whl") < text.index("--require-hashes")
    required = (HERE / recipe).with_name(listed).read_text()
    assert not re.search("^pillow", required, re.MULTILINE | re.IGNORECASE)


def test_another_fault_is_not_hidden() -> None:
    audit = module("audit")
    ours = {"id": "GHSA-rr9w-vmjp-9cg9", "aliases": ["CVE-2026-137940"]}
    assert audit.faults([ours]) == ([], True)
    assert audit.faults([ours, {"id": "GHSA-other"}]) == (["GHSA-other"], True)
    assert audit.faults([]) == ([], False)


def test_a_file_that_changed_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = module("backend")
    monkeypatch.setattr(backend, "FILES", PATCH.as_uri() + "/")
    with pytest.raises(RuntimeError, match="not the file"):
        backend.download("LICENSE", "0" * 64)
