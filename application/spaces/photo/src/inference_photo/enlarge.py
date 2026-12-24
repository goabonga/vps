# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Enlarges a picture. No model: the ones that make it sharper invent what they add."""

import cv2
import numpy as np

from inference_photo.pictures import PictureError, Pixels

MOST = 4
# What a page or a printer can still open.
MAX_PIXELS = 48_000_000


def enlarge(pixels: Pixels, scale: int) -> Pixels:
    if not 2 <= scale <= MOST:
        raise PictureError("bad-scale", f"the scale goes from 2 to {MOST}")
    height, width = pixels.shape[:2]
    if width * height * scale * scale > MAX_PIXELS:
        raise PictureError(
            "too-large", "the enlarged picture has 48 megapixels at most"
        )
    size = (width * scale, height * scale)
    return np.asarray(
        cv2.resize(pixels, size, interpolation=cv2.INTER_LANCZOS4), np.uint8
    )
