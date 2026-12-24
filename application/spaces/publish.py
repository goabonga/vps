# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Publishes the private Space of a model of the catalogue. The owner runs it:

    uv run --all-packages --with huggingface_hub==2.8.0 python spaces/publish.py \\
        qwen3-1.7b example/qwen3-1-7b

It only says what it would do, until --yes. HF_TOKEN holds the token that administers.
"""

import argparse
import json
import sys
from pathlib import Path

from vps_api.inference.catalogue import MODELS_HERE, PRICES, Model, read

HERE = Path(__file__).resolve().parent
IGNORED = [
    "tests/**",
    "**/__pycache__/**",
    "pyproject.toml",
    "**/*.typed",
    "architectures.txt",
    "requirements.in",
    "Dockerfile*",
]


def variables(model: Model) -> dict[str, str]:
    """What the engine reads, for the model of the Space."""
    if not model.weights:
        return {}
    weights = model.weights
    given = {
        "TASK": model.task,
        "REPOSITORY": weights.repository,
        "REVISION": weights.revision,
    }
    if model.context:
        given["CONTEXT"] = str(model.context)
    if model.engine == "llama":
        given |= {"FILE": weights.file, "SHA256": weights.sha256}
        if weights.projector:
            given["PROJECTOR"] = weights.projector
            given["PROJECTOR_SHA256"] = weights.projector_sha256
    if model.engine == "torch":
        given["OPTIONS"] = json.dumps(model.options, sort_keys=True)
    return given


def dockerfile(model: Model, hardware: str) -> Path:
    """The recipe of the engine for this hardware."""
    folder = HERE / model.engine
    on_card = folder / "Dockerfile.gpu"
    if hardware.startswith("cpu") or not on_card.exists():
        return folder / "Dockerfile"
    return on_card


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Publish the private Space of a model."
    )
    parser.add_argument("model", help="its name in the catalogue")
    parser.add_argument("space", help="owner/name on Hugging Face")
    parser.add_argument("--hardware", choices=list(PRICES), help="if not its own")
    parser.add_argument("--catalogue", type=Path, help="another directory of models")
    parser.add_argument(
        "--sleep", type=int, default=600, help="seconds without request"
    )
    parser.add_argument("--yes", action="store_true", help="really do it")
    asked = parser.parse_args(arguments)
    models = read([MODELS_HERE, *([asked.catalogue] if asked.catalogue else [])])
    model = models.get(asked.model)
    if not model:
        parser.error(f"the catalogue has no {asked.model}: see spaces/check.py")
    hardware = asked.hardware or model.hardware
    if hardware.startswith("cpu") and model.engine == "vllm":
        parser.error("vLLM needs a graphics card")
    given = variables(model)
    recipe = dockerfile(model, hardware)
    print(f"{model.name} -> https://huggingface.co/spaces/{asked.space}")
    print(f"private, on {hardware}, from {recipe.relative_to(HERE)}")
    for name, value in given.items():
        print(f"  {name}={value}")
    if PRICES[hardware]:
        dollars = PRICES[hardware] / 1e6
        print(f"billed ${dollars:.2f} an hour, from its start until it is paused")
    if model.risk:
        print(f"the owner must accept first: {model.risk}")
    if not asked.yes:
        print("nothing was done: add --yes")
        return 0

    from huggingface_hub import HfApi

    api = HfApi()
    # Without exist_ok: a Space that exists may be public.
    if not api.repo_exists(asked.space, repo_type="space"):
        api.create_repo(
            asked.space,
            repo_type="space",
            space_sdk="docker",
            private=True,
            space_hardware=hardware,
            space_sleep_time=asked.sleep if hardware != "cpu-basic" else None,
            space_variables=[
                {"key": name, "value": value} for name, value in given.items()
            ],
        )
    else:
        for name, value in given.items():
            api.add_space_variable(asked.space, name, value)
    if not api.repo_info(asked.space, repo_type="space").private:
        print("this Space is public: nothing was sent", file=sys.stderr)
        return 1
    api.upload_folder(
        repo_id=asked.space,
        repo_type="space",
        folder_path=HERE / model.engine,
        ignore_patterns=IGNORED,
        delete_patterns=["*"],
        commit_message=f"Publish {model.name}",
    )
    if model.engine in ("photo", "torch"):
        # What their images build first: see pillow/pyproject.toml.
        api.upload_folder(
            repo_id=asked.space,
            repo_type="space",
            folder_path=HERE / "pillow",
            path_in_repo="pillow",
            ignore_patterns=["**/__pycache__/**", "__pycache__/**"],
            commit_message="Bring the correction of Pillow",
        )
    api.upload_file(
        repo_id=asked.space,
        repo_type="space",
        path_or_fileobj=recipe,
        path_in_repo="Dockerfile",
        commit_message=f"Build {model.name}",
    )
    print("sent. Once it is built and answers, pause it: the gateway starts it.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
