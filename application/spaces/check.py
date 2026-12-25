# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Says whether a model of Hugging Face can be offered, and writes its entry of the catalogue.

    uv run --all-packages python spaces/check.py Qwen/Qwen3-4B-GGUF
    uv run --all-packages python spaces/check.py Qwen/Qwen3-4B-GGUF --write qwen3-4b

It reads the public page of the model without an account, downloads no weights and runs
nothing. The times and the costs are computed, not measured: the entry says "not tried".
"""

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from vps_api.inference.catalogue import (
    CONDITIONAL,
    FREE,
    MEMORY,
    MODELS_HERE,
    PRICES,
    WORTH,
    start_price,
)

HUB = "https://huggingface.co"
HERE = Path(__file__).resolve().parent
# The licences as Hugging Face writes them, then as SPDX or their authors do.
LICENSES = {one.lower(): one for one in FREE} | {
    "creativeml-openrail-m": "CreativeML-OpenRAIL-M",
    "openrail++": "OpenRAIL++-M",
    "gemma": "Gemma",
    **{f"llama{version}": "Llama" for version in ("2", "3", "3.1", "3.2", "3.3", "4")},
}
# From the smallest price: what a hardware reads in its memory in a second, in GB. This is what
# limits a text. The first was measured, the others are half of what their maker announces.
SPEED = {
    "cpu-upgrade": 18,
    "t4-small": 150,
    "l4x1": 150,
    "a10g-small": 300,
    "l40sx1": 430,
    "a100-large": 1000,
}
# Above, a processor writes too slowly for somebody who waits, in GB.
PATIENCE = 4.0
# How fast the weights come to the Space, in GB a second. A guess.
DOWNLOAD = 0.2
TASKS = {
    "automatic-speech-recognition": "transcription",
    "text-to-speech": "speech",
    "text-to-image": "generation",
    "image-to-image": "edit",
    "text-generation": "chat",
    "image-text-to-text": "chat",
    "sentence-similarity": "embeddings",
    "feature-extraction": "embeddings",
    "text-ranking": "rerank",
}
# What the engine torch does with one request and one answer in JSON.
PIPELINES = {
    "text-classification",
    "token-classification",
    "zero-shot-classification",
    "fill-mask",
    "translation",
    "image-classification",
    "object-detection",
}
# The ones that follow an instruction. The others only blur a picture and draw it again.
EDITORS = {
    "FluxKontextPipeline",
    "Flux2KleinPipeline",
    "QwenImageEditPipeline",
    "QwenImageEditPlusPipeline",
    "StableDiffusionInstructPix2PixPipeline",
}


@dataclass
class Found:
    """What is known of a model, and why it cannot be offered."""

    id: str
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    task: str = ""
    engine: str = ""
    license: str = ""
    gated: bool = False
    memory: float = 0
    # What a unit of its price takes, on this hardware.
    hardware: str = ""
    seconds: float = 0
    entry: dict[str, Any] = field(default_factory=dict)

    @property
    def start(self) -> float:
        """How long a start takes, in seconds: the machine, the weights, their loading."""
        size: int = self.entry["weights"]["size"]
        return 60 + 2 * size / 1e9 / DOWNLOAD


def ask(path: str) -> Any:
    with urllib.request.urlopen(f"{HUB}/{path}", timeout=30) as answer:  # noqa: S310
        return json.loads(answer.read(20_000_000))


def known(engine: str) -> set[str]:
    """The architectures of an engine, at the version that its Space installs."""
    lines = (HERE / engine / "architectures.txt").read_text().splitlines()
    return {line.lower() for line in lines if line and line[0] != "#"}


def examine(info: dict[str, Any], file: str = "") -> Found:
    """Decides from what Hugging Face says of a model: api/models/<id>?blobs=true."""
    found = Found(info["id"], gated=bool(info.get("gated")))
    tags = info.get("tags") or []
    written = next((tag[8:] for tag in tags if tag.startswith("license:")), "")
    found.license = LICENSES.get(written, "")
    if not found.license:
        said = f"the licence {written}" if written else "no licence is written"
        found.problems.append(f"{said}: a sale is not clearly allowed")
    elif found.license in CONDITIONAL:
        found.notes.append(f"{found.license} forbids some uses: the owner accepts it")
    if found.gated:
        found.notes.append("closed until the owner accepts the terms of its author")
    sizes = {one["rfilename"]: one.get("size") or 0 for one in info["siblings"]}
    config = info.get("config") or {}
    described = config.get("architectures") or config.get("diffusers")
    if described and any(name.endswith(".safetensors") for name in sizes):
        safetensors(found, info, sizes)
    elif any(name.endswith(".gguf") for name in sizes):
        gguf(found, info, sizes, file)
    else:
        found.problems.append("no safetensors nor GGUF: another format can run code")
    if not found.problems:
        price(found)
    return found


def gguf(found: Found, info: dict[str, Any], sizes: dict[str, int], asked: str) -> None:
    found.engine = "llama"
    about = info.get("gguf") or {}
    architecture = about.get("architecture", "")
    if architecture.lower() not in known("llama"):
        found.problems.append(f"llama.cpp does not know {architecture or 'it'}")
    # A model in several files is not read yet.
    whole = [
        name
        for name in sizes
        if name.endswith(".gguf") and not re.search(r"-\d{5}-of-\d{5}", name)
    ]
    # Some files are not the model: what reads its pictures, or what guesses its next words.
    models = [
        name for name in whole if not re.search("mmproj|eagle|draft", name.lower())
    ]
    projectors = [name for name in whole if "mmproj" in name.lower()]
    wanted = [asked] if asked else ["Q4_K_M", "Q8_0", "MXFP4", "Q5_K_M", "F16"]
    file = next(
        (name for one in wanted for name in models if one.lower() in name.lower()), ""
    )
    if not file:
        found.problems.append("no file in one part, with a usual precision")
        return
    said = " ".join([info["id"].lower(), *(info.get("tags") or [])])
    if "rerank" in said:
        found.task = "rerank"
    elif "embed" in said or TASKS.get(info.get("pipeline_tag") or "") == "embeddings":
        found.task = "embeddings"
    else:
        found.task = "chat"
    digests = {
        one["rfilename"]: (one.get("lfs") or {}).get("sha256", "")
        for one in info["siblings"]
    }
    weights = {
        "repository": info["id"],
        "revision": info["sha"],
        "file": file,
        "sha256": digests[file],
        "size": sizes[file],
    }
    if projectors and found.task == "chat":
        eye = min(projectors, key=lambda name: sizes[name])
        weights |= {"projector": eye, "projector_sha256": digests[eye]}
        weights["size"] += sizes[eye]
    longest = int(about.get("context_length") or 4096)
    found.entry = {"context": min(longest, 8192), "weights": weights}
    if found.task == "chat":
        tools = "tools" in str(about.get("chat_template", ""))
        found.entry["abilities"] = [
            "stream",
            "json",
            *(["tools"] if tools else []),
            *(["vision"] if "projector" in weights else []),
        ]


def safetensors(found: Found, info: dict[str, Any], sizes: dict[str, int]) -> None:
    config = info.get("config") or {}
    kind = info.get("pipeline_tag") or ""
    if "custom_code" in (info.get("tags") or []):
        found.notes.append("its repository holds code, which is never run")
    drawing = (config.get("diffusers") or {}).get("_class_name", "")
    # Only the files that a library reads, in one precision.
    kept = [
        size
        for name, size in sizes.items()
        if name.endswith(".safetensors")
        and bool(drawing) == ("/" in name)
        and not re.search("fp16|non_ema|safety_checker|consolidated", name)
    ]
    if not kept:
        found.problems.append("no safetensors where its library looks for them")
        return
    found.task = TASKS.get(kind, "pipeline" if kind in PIPELINES else "")
    if "rerank" in info["id"].lower():
        found.task = "rerank"
    drawn = bool(drawing) or found.task in ("transcription", "pipeline")
    found.engine = "torch" if drawn else "vllm"
    names = {drawing} if drawing else set(config.get("architectures") or [])
    if found.task == "speech":
        text = "a voice needs a licence of its own: its entry is written by hand"
        found.problems.append(text)
    elif not found.task:
        found.problems.append(f"no engine here does {kind or 'what it does'}")
    elif not {one.lower() for one in names} & known(found.engine):
        named = ", ".join(sorted(names)) or "it"
        found.problems.append(f"{found.engine} does not know {named}")
    elif found.task == "edit" and not names & EDITORS:
        found.problems.append("it does not follow an instruction")
    found.entry["weights"] = {
        "repository": info["id"],
        "revision": info["sha"],
        "size": sum(kept),
    }
    if found.task == "pipeline":
        found.entry["options"] = {"pipeline": kind}
    if found.engine == "vllm":
        found.entry["context"] = 16384 if found.task == "chat" else 8192
    if found.task == "chat":
        sees = ["vision"] if kind == "image-text-to-text" else []
        found.entry["abilities"] = ["stream", "json", *sees]


def price(found: Found) -> None:
    """The hardware that holds it, how long a request takes, and what to ask for it."""
    size = found.entry["weights"]["size"] / 1e9
    draws = found.task in ("generation", "edit")
    found.memory = size * 1.2 + (0.5 if found.task == "pipeline" else 1.5)
    if draws:
        # The Space also holds the models that check the pictures.
        found.memory += 1
    for hardware in SPEED:
        processor = hardware.startswith("cpu")
        if found.memory > 0.92 * MEMORY[hardware]:
            continue
        slow = draws or found.engine == "vllm" or found.task == "chat"
        if processor and slow and (found.engine != "llama" or size > PATIENCE):
            continue
        found.hardware = hardware
        break
    else:
        text = f"{found.memory:.0f} GB of memory: no single graphics card here has it"
        found.problems.append(text)
        return
    once = size / SPEED[found.hardware]
    found.seconds = {
        "chat": 1000 * once,
        # A text is read by blocks, about ten times faster than it is written.
        "embeddings": 100 * once,
        "rerank": 100 * once,
        "transcription": max(2, 300 * once),
        "generation": 400 * once,
        "edit": 400 * once,
    }.get(found.task, 1.0)
    dollars = found.seconds * PRICES[found.hardware] / 3600
    # Three times what it costs on a machine that is always busy: it is not.
    found.entry["credits"] = round(max(0.05, 3 * dollars / WORTH), 2)
    found.entry["hardware"] = found.hardware


def written(name: str, found: Found) -> str:
    """The entry, as a file of the catalogue."""
    owner, _, model = found.id.partition("/")
    values = {
        "title": model.removesuffix("-GGUF").replace("-", " "),
        "task": found.task,
        "engine": found.engine,
        "license": found.license,
        "origin": f"{found.id}, on Hugging Face.",
    }
    if found.license.startswith("CC-BY"):
        said = f"{model} by {owner}, {found.license}, not modified."
        values["attribution"] = said
    if found.gated:
        values["risk"] = f"gate-{name}"
    simple = {key: one for key, one in found.entry.items() if not isinstance(one, dict)}
    tables = {key: one for key, one in found.entry.items() if isinstance(one, dict)}
    lines = [f"{key} = {json.dumps(one)}" for key, one in (values | simple).items()]
    for table, inside in tables.items():
        lines += ["", f"[{table}]"]
        lines += [f"{key} = {json.dumps(one)}" for key, one in inside.items()]
    return "\n".join(lines) + "\n"


def told(found: Found) -> str:
    notes = [f"  note: {one}" for one in found.notes]
    if found.problems:
        reasons = [f"  - {one}" for one in found.problems]
        return "\n".join([f"{found.id}: not supported", *reasons, *notes])
    hourly = PRICES[found.hardware] / 1e6
    start = (found.start + 300) * hourly / 3600
    size = found.entry["weights"]["size"] / 1e9
    lines = [
        f"{found.id}: supported by {found.engine}, for {found.task}. Nobody tried it.",
        f"  licence    {found.license}",
        f"  size       {size:.2f} GB, about {found.memory:.1f} GB of memory",
        f"  hardware   {found.hardware}, ${hourly:.2f} an hour",
        f"  a start    about {found.start:.0f} s, ${start:.3f} with the wait before the "
        f"pause. Asked: {start_price(PRICES[found.hardware]) / 1000:g} credits",
        f"  a request  about {found.seconds:.1f} s for a unit of its price, "
        f"${found.seconds * hourly / 3600:.5f}. Asked: {found.entry['credits']:g} credits",
    ]
    return "\n".join([*lines, *notes])


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Look at a model of Hugging Face.")
    parser.add_argument("model", help="owner/name")
    parser.add_argument("--file", default="", help="part of the name of the GGUF file")
    parser.add_argument("--write", default="", metavar="NAME", help="write its entry")
    parser.add_argument("--directory", type=Path, default=MODELS_HERE)
    asked = parser.parse_args(arguments)
    if not re.fullmatch(r"\w[\w.-]{0,95}/\w[\w.-]{0,95}", asked.model, re.ASCII):
        parser.error("a model is written owner/name")
    if asked.write and not re.fullmatch(
        r"[a-z0-9][a-z0-9.-]{0,38}[a-z0-9]", asked.write
    ):
        parser.error("a name has small letters, digits, dots and dashes")
    try:
        found = examine(ask(f"api/models/{asked.model}?blobs=true"), asked.file)
    except urllib.error.HTTPError as error:
        print(f"{asked.model}: Hugging Face answers {error.code}", file=sys.stderr)
        return 1
    print(told(found))
    if found.problems:
        return 1
    if asked.write:
        path = asked.directory / f"{asked.write}.toml"
        path.write_text(written(asked.write, found))
        print(f"  written to {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
