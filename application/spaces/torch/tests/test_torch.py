# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of the Space, with a worker that computes nothing: a real model is too large here."""

import io
import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile
from fastapi.testclient import TestClient
from PIL import Image

from inference_torch import sound
from inference_torch.app import create_app
from inference_torch.safety import Refused
from inference_torch.settings import Settings
from inference_torch.workers import WORKERS, plain

HERE = Path(__file__).resolve().parents[1]


class Fake:
    """Keeps what it is asked."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.asked: tuple[Any, ...] = ()

    def run(self, *asked: Any) -> Any:
        self.asked = asked
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@contextmanager
def serving(task: str, answer: Any) -> Iterator[tuple[TestClient, Fake]]:
    fake = Fake(answer)
    app = create_app(lambda: (task, fake))
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, fake


def picture(size: tuple[int, int] = (300, 200)) -> bytes:
    file = io.BytesIO()
    Image.new("RGB", size, "grey").save(file, "PNG")
    return file.getvalue()


def test_a_task_answers_and_the_others_do_not() -> None:
    with serving("speech", (b"RIFF", 2.0)) as (client, fake):
        assert client.get("/healthz").status_code == 200
        body = {"input": "hello", "voice": "anna"}
        answer = client.post("/v1/audio/speech", json=body)
        assert json.loads(answer.headers["x-report"]) == {"seconds": 2.0}
        assert fake.asked == ("hello", "anna")
        wrong = client.post("/v1/pipelines", json={"inputs": ["x"]})
        assert (wrong.status_code, wrong.json()) == (422, {"code": "wrong-task"})


def test_a_picture_that_is_refused_is_not_given() -> None:
    body = {"prompt": "a street", "width": 512, "height": 512}
    with serving("generation", Refused("person")) as (client, _):
        answer = client.post("/v1/images/generations", json=body)
        assert (answer.status_code, answer.json()) == (422, {"code": "person"})
    with serving("generation", Image.new("RGB", (64, 64))) as (client, _):
        answer = client.post("/v1/images/generations", json=body)
        assert answer.content.startswith(b"\x89PNG")


def test_a_picture_is_fitted_before_it_is_changed() -> None:
    with serving("edit", Image.new("RGB", (64, 64))) as (client, fake):
        path = "/v1/images/edits?prompt=snow&seed=4"
        assert client.post(path, content=picture((3000, 1000))).status_code == 200
        assert fake.asked[:4] == ("snow", 1024, 336, 4)
        assert client.post(path, content=b"x").json() == {"code": "not-a-picture"}


def test_an_error_says_nothing_of_the_request(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with serving("pipeline", RuntimeError("a secret text")) as (client, _):
        answer = client.post("/v1/pipelines", json={"inputs": ["a secret text"]})
        assert (answer.status_code, answer.json()) == (500, {"code": "failed"})
    assert "secret" not in caplog.text


@pytest.mark.parametrize("kind", ["WAV", "FLAC", "OGG", "MP3"])
def test_a_sound_is_read_at_the_rate_of_the_models(kind: str) -> None:
    file = io.BytesIO()
    wave = np.sin(np.arange(44_100) * 2 * np.pi * 440 / 44_100)
    soundfile.write(file, np.stack([wave, wave], axis=1), 44_100, format=kind)
    samples, seconds = sound.read(file.getvalue())
    assert seconds == pytest.approx(1, abs=0.1)
    assert len(samples) == pytest.approx(16_000, rel=0.1)
    # The same note, between its zeros.
    turns = int(np.sum(np.diff(np.sign(samples[2000:10_000])) > 0))
    assert turns == pytest.approx(220, abs=3)


def test_a_wrong_sound_is_refused() -> None:
    with pytest.raises(sound.SoundError, match="not-a-sound"):
        sound.read(b"RIFF and nothing")
    file = io.BytesIO()
    soundfile.write(file, np.zeros(700 * 8000), 8000, format="FLAC")
    # A small file, and a long silence.
    assert len(file.getvalue()) < 100_000
    with pytest.raises(sound.SoundError, match="sound-too-long"):
        sound.read(file.getvalue())


def test_what_a_model_finds_becomes_json() -> None:
    found = [{"score": np.float32(0.5), "box": {"x": np.int64(3)}}]
    assert json.dumps(plain(found)) == '[{"score": 0.5, "box": {"x": 3}}]'


def test_the_settings_name_the_model() -> None:
    settings = Settings.from_environment(
        {"TASK": "speech", "REPOSITORY": "a/b", "REVISION": "c", "OPTIONS": '{"d": 1}'}
    )
    assert settings.options == {"d": 1}
    assert settings.task in WORKERS


def test_no_code_of_a_repository_is_run() -> None:
    """A model that needs its own code, or a pickle, is refused rather than trusted."""
    sources = "".join(path.read_text() for path in (HERE / "src").rglob("*.py"))
    assert not re.search(r"trust_remote_code[\"']?\s*[=:]\s*True", sources)
    assert "torch.load" not in sources
