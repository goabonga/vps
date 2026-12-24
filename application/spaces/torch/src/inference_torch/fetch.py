# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Downloads the model of the Space, at its revision: python -m inference_torch.fetch

While the image is built for a small model, and at the start for a large one. Only weights
that cannot run code are taken, and nothing is taken twice.
"""

from pathlib import Path

from huggingface_hub import snapshot_download

from inference_torch.settings import Settings

# No .bin, .pt nor .pkl, which are pickles, and no .py.
SAFE = ["*.safetensors", "*.json", "*.txt", "*.model", "*.spm", "*.jinja"]
# The same weights in another precision, or in another format.
TWICE = ["*fp16*", "*non_ema*", "*consolidated*", "safety_checker/*", "openvino*"]
# What checks the pictures: see safety.py. Both are Apache-2.0.
CHECKERS = {
    "nudity": (
        "Falconsai/nsfw_image_detection",
        "96cb0d0342c7afb80cab76ecc58b265fa44da256",
    ),
    "people": (
        "PekingU/rtdetr_v2_r18vd",
        "5650961749fa93567c0d46fc7f43ea4f9e914107",
    ),
}


def fetch(repository: str, revision: str, target: Path) -> None:
    if (target / ".done").exists():
        return
    snapshot_download(
        repository,
        revision=revision,
        local_dir=target,
        allow_patterns=SAFE,
        ignore_patterns=TWICE,
    )
    (target / ".done").touch()


def main() -> None:
    settings = Settings.from_environment()
    if settings.task != "speech":
        fetch(settings.repository, settings.revision, settings.model)
    if settings.task in ("generation", "edit"):
        for name, (repository, revision) in CHECKERS.items():
            fetch(repository, revision, settings.models / name)


if __name__ == "__main__":
    main()
