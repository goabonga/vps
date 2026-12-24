# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Reads and writes sound, without asking another program to do it."""

import io
from typing import Any

import numpy as np
import soundfile

RATE = 16_000
# In seconds.
LONGEST = 600


class SoundError(Exception):
    """Why a sound is refused: a code, for the gateway."""


def read(content: bytes) -> tuple[Any, float]:
    """The samples at 16 kHz, in one channel, and how long they last in seconds."""
    try:
        with soundfile.SoundFile(io.BytesIO(content)) as file:
            seconds = file.frames / file.samplerate
            # The header is read first: a small file may hold hours of silence.
            if seconds > LONGEST or file.channels > 8:
                raise SoundError("sound-too-long")
            samples = file.read(
                int(LONGEST * file.samplerate), dtype="float32", always_2d=True
            )
            rate = file.samplerate
    except (soundfile.SoundFileError, RuntimeError, ValueError) as error:
        raise SoundError("not-a-sound") from error
    if len(samples) < rate // 10 or not 4000 <= rate <= 192_000:
        raise SoundError("not-a-sound")
    single = samples.mean(axis=1)
    return resampled(np.nan_to_num(single), rate), len(single) / rate


def resampled(samples: Any, rate: int) -> Any:
    if rate == RATE:
        return samples
    if rate > RATE:
        # What is above the half of the new rate would come back as noise.
        width = max(1, round(rate / RATE))
        samples = np.convolve(samples, np.ones(width) / width, mode="same")
    count = round(len(samples) * RATE / rate)
    places = np.linspace(0, len(samples) - 1, count)
    return np.interp(places, np.arange(len(samples)), samples).astype("float32")


def wav(samples: Any, rate: int) -> bytes:
    file = io.BytesIO()
    soundfile.write(file, np.clip(samples, -1, 1), rate, format="WAV", subtype="PCM_16")
    return file.getvalue()
