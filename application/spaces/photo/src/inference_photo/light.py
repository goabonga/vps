# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Evens the exposure and the white balance, over one picture or a whole series.

There is no model here either: one curve for each of the three colours, the same for all the
pixels. Two pixels that were equal stay equal, so a seam, a logo or a crack cannot disappear.
"""

from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

from inference_photo.pictures import Pixels

Values = NDArray[np.float64]

# What a picture is brought to when no series gives another aim: a light grey, in linear light.
AIM = 0.22
# How far a picture may be moved. Beyond, it must be taken again.
STOPS = 1.0
TINT = 1.35
# Alone, a picture of a red wall looks like a picture with a red light: only a part is undone.
ALONE = 0.6

LEVELS = np.arange(256) / 255
LINEAR = np.where(LEVELS <= 0.04045, LEVELS / 12.92, ((LEVELS + 0.055) / 1.055) ** 2.4)


@dataclass(frozen=True)
class Light:
    """How bright a picture is, and the colour of what lights it (its mean is 1)."""

    level: float
    red: float
    green: float
    blue: float

    @property
    def tint(self) -> Values:
        return np.array([self.red, self.green, self.blue])


def measure(pixels: Pixels) -> Light:
    height, width = pixels.shape[:2]
    scale = min(1.0, 256 / max(height, width))
    small = cv2.resize(pixels, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    flat = small.reshape(-1, 3)
    # What is burnt or black says nothing about the light.
    clear = flat[(flat.max(axis=1) < 250) & (flat.max(axis=1) > 8)]
    if len(clear) < 100:
        clear = flat
    linear = LINEAR[clear.astype(np.intp)]
    bright = linear @ np.array([0.2126, 0.7152, 0.0722])
    level = float(np.exp(np.mean(np.log(bright + 1e-4))))
    # Between the mean of the colours and the brightest of them ("shades of grey").
    tint = np.maximum(np.mean(linear**6, axis=0) ** (1 / 6), 1e-4)
    tint /= tint.mean()
    return Light(level, *(float(value) for value in tint))


def common(lights: list[Light]) -> Light:
    """What a series is brought to: its middle, so that one bad picture does not move it."""
    values = np.array([[one.level, *one.tint] for one in lights])
    middle = np.median(values, axis=0)
    tint = middle[1:] / middle[1:].mean()
    return Light(float(middle[0]), *(float(value) for value in tint))


def encoded(linear: Values) -> Values:
    low = linear * 12.92
    high = 1.055 * np.maximum(linear, 1e-9) ** (1 / 2.4) - 0.055
    return np.asarray(np.where(linear <= 0.0031308, low, high))


def shoulder(linear: Values, gain: float) -> Values:
    """Multiplies the light. The whites come close to the white instead of burning."""
    if gain <= 1:
        return linear * gain
    raised = linear * gain
    knee = 0.6
    room = 1 - knee
    over = np.maximum(raised - knee, 0) / room
    # The scale that sends the brightest value of the picture to exactly 1.
    most = (gain - knee) / room
    bent = knee + room * (over / (1 + over)) * ((1 + most) / most)
    return np.where(raised <= knee, raised, bent)


def balance(
    pixels: Pixels, aim: Light | None = None
) -> tuple[Pixels, dict[str, float]]:
    """The picture with the light of the series, or with a neutral one."""
    light = measure(pixels)
    strength = 1.0 if aim else ALONE
    wanted = aim or Light(AIM, 1.0, 1.0, 1.0)
    limit = 2.0**STOPS
    gain = float(np.clip((wanted.level / light.level) ** strength, 1 / limit, limit))
    tint = np.clip((wanted.tint / light.tint) ** strength, 1 / TINT, TINT)
    # The colour changes, the brightness does not.
    tint /= float(tint @ np.array([0.2126, 0.7152, 0.0722]))
    curves = np.empty((256, 1, 3), np.uint8)
    for channel in range(3):
        curve = encoded(shoulder(LINEAR, gain * float(tint[channel])))
        curves[:, 0, channel] = np.clip(np.rint(curve * 255), 0, 255)
    done = {
        "stops": round(float(np.log2(gain)), 2),
        "red": round(float(tint[0]), 3),
        "green": round(float(tint[1]), 3),
        "blue": round(float(tint[2]), 3),
    }
    return np.asarray(cv2.LUT(pixels, curves), np.uint8), done
