# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The model of the Space, by task. The libraries are only imported by the task that uses them.

No code of a repository is ever run: trust_remote_code stays off, and only safetensors are
read.
"""

import json
import threading
from collections.abc import Callable
from typing import Any

from inference_torch import sound
from inference_torch.safety import Checker, Refused
from inference_torch.settings import Settings

SAFE: dict[str, Any] = {"trust_remote_code": False, "use_safetensors": True}
MAX_ENTRIES = 100


def device() -> str:
    import torch

    return "cuda" if torch.cuda.is_available() else "cpu"


class Transcriber:
    """Speech to text."""

    def __init__(self, settings: Settings) -> None:
        import torch
        from transformers import pipeline

        on = device()
        self.whisper = "whisper" in settings.repository.lower()
        self.pipe = pipeline(
            "automatic-speech-recognition",
            model=str(settings.model),
            device=on,
            dtype=torch.float16 if on == "cuda" else torch.float32,
            trust_remote_code=False,
            model_kwargs={"use_safetensors": True},
            chunk_length_s=30 if self.whisper else 0,
        )

    def run(self, content: bytes, language: str = "") -> dict[str, Any]:
        samples, seconds = sound.read(content)
        options: dict[str, Any] = {}
        if self.whisper and language:
            options["generate_kwargs"] = {"language": language, "task": "transcribe"}
        try:
            found = self.pipe({"raw": samples, "sampling_rate": sound.RATE}, **options)
        except ValueError as error:
            # A language that it does not know.
            raise Refused("invalid-options") from error
        return {"text": str(found["text"]).strip(), "duration": seconds}


class Speaker:
    """Text to speech, with the voices of the entry and no other: a voice cannot be sent."""

    def __init__(self, settings: Settings) -> None:
        import pocket_tts
        import yaml
        from pocket_tts import TTSModel
        from pocket_tts.utils.utils import get_predefined_voice

        language = settings.options["language"]
        source = f"{pocket_tts.__path__[0]}/config/{language}.yaml"
        with open(source) as file:
            config = yaml.safe_load(file)
        # The weights that cannot copy a voice, whatever the token of the machine may read.
        path = f"languages/{language}/model.safetensors"
        weights = f"hf://{settings.repository}/{path}@{settings.revision}"
        config["weights_path"] = weights
        config["weights_path_without_voice_cloning"] = weights
        settings.models.mkdir(parents=True, exist_ok=True)
        written = settings.models / f"{language}.yaml"
        written.write_text(yaml.safe_dump(config))
        self.model = TTSModel.load_model(config=written)
        self.states = {
            # A file of numbers, that the library made from the recording.
            name: self.model.get_state_for_audio_prompt(
                get_predefined_voice(language, name)
            )
            for name in settings.options["voices"]
        }

    def run(self, text: str, voice: str) -> tuple[bytes, float]:
        if voice not in self.states:
            raise Refused("unknown-voice")
        samples = self.model.generate_audio(self.states[voice], text)
        rate = self.model.sample_rate
        return sound.wav(samples.cpu().numpy(), rate), len(samples) / rate


class Painter:
    """Text to picture, or an instruction that changes one. Each picture is checked."""

    def __init__(self, settings: Settings) -> None:
        import torch
        from diffusers import DiffusionPipeline

        self.device = device()
        # A processor emulates the half precision, very slowly.
        precision = torch.bfloat16 if self.device == "cuda" else torch.float32
        options: dict[str, Any] = {"torch_dtype": precision, **SAFE}
        if class_of(settings).startswith("StableDiffusion"):
            # The old ones come with a checker in a pickle. Ours is below.
            options |= {"safety_checker": None, "requires_safety_checker": False}
        self.pipe = DiffusionPipeline.from_pretrained(settings.model, **options)
        self.pipe.to(self.device)
        self.pipe.set_progress_bar_config(disable=True)
        self.options = settings.options
        self.checker = Checker(settings.models, "cpu")

    def run(
        self, prompt: str, width: int, height: int, seed: int, picture: Any = None
    ) -> Any:
        import torch

        if picture is not None:
            self.checker.check(picture)
        options = dict(self.options.get("call", {}))
        generator = torch.Generator("cpu").manual_seed(seed)
        if picture is None:
            options |= {"width": width, "height": height}
        else:
            options["image"] = picture
        with torch.inference_mode():
            made = self.pipe(prompt=prompt, generator=generator, **options).images[0]
        self.checker.check(made)
        return made


def class_of(settings: Settings) -> str:
    index = json.loads((settings.model / "model_index.json").read_text())
    return str(index["_class_name"])


class Reader:
    """A model with one request and one answer in JSON: it classifies, finds or translates."""

    def __init__(self, settings: Settings) -> None:
        self.kind = settings.options["pipeline"]
        if self.kind == "translation":
            self.load_translator(settings)
            return
        from transformers import pipeline

        self.pipe = pipeline(
            self.kind,
            model=str(settings.model),
            device=device(),
            trust_remote_code=False,
            model_kwargs={"use_safetensors": True},
        )

    def load_translator(self, settings: Settings) -> None:
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        self.words = AutoTokenizer.from_pretrained(
            settings.model, trust_remote_code=False
        )
        self.translator = AutoModelForSeq2SeqLM.from_pretrained(settings.model, **SAFE)
        self.translator.to(device())

    def run(self, inputs: Any, parameters: dict[str, Any]) -> Any:
        if self.kind == "translation":
            batch = self.words(
                inputs, return_tensors="pt", padding=True, truncation=True
            ).to(self.translator.device)
            made = self.translator.generate(**batch, max_new_tokens=512, num_beams=1)
            texts = self.words.batch_decode(made, skip_special_tokens=True)
            return [{"translation_text": text} for text in texts]
        options: dict[str, Any] = {}
        if self.kind == "zero-shot-classification":
            options["candidate_labels"] = parameters["candidate_labels"]
            options["multi_label"] = bool(parameters.get("multi_label"))
        if self.kind == "token-classification":
            options["aggregation_strategy"] = "simple"
        try:
            return plain(self.pipe(inputs, **options))
        except ValueError as error:
            raise Refused("invalid-options") from error


def plain(value: Any) -> Any:
    """What JSON can hold: the numbers of numpy become the ones of Python."""
    if isinstance(value, dict):
        return {str(key): plain(one) for key, one in value.items()}
    if isinstance(value, list | tuple):
        return [plain(one) for one in value[:MAX_ENTRIES]]
    if hasattr(value, "item"):
        return value.item()
    return value


WORKERS: dict[str, Callable[[Settings], Any]] = {
    "transcription": Transcriber,
    "speech": Speaker,
    "generation": Painter,
    "edit": Painter,
    "pipeline": Reader,
}


class Worker:
    """One request at a time: the machine has a single model, that is not made for two."""

    def __init__(self, inside: Any) -> None:
        self.inside = inside
        self.lock = threading.Lock()

    def run(self, *arguments: Any) -> Any:
        with self.lock:
            return self.inside.run(*arguments)
