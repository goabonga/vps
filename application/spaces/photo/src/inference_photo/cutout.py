# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Replaces a sky, or removes a background. Two models say where they are, and draw nothing.

They only give a mask. Outside of it, the pixels of the building or of the garment are the ones
that were sent, one by one.
"""

import os
from functools import cache
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from numpy.typing import NDArray

from inference_photo.pictures import Picture, PictureError, Pixels, read

Mask = NDArray[np.float32]

HERE = Path(__file__).resolve().parent
MODELS = Path(os.environ.get("MODELS", "/app/models"))
SKIES = HERE / "skies"
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
DEVIATION = np.array([0.229, 0.224, 0.225], np.float32)
# How sure the model must be of the sky. It gives about 0.6 for a ceiling.
SURE = 0.9
# Where the edges of the mask are looked for in the picture.
FINE = 1600
# Under this part of the picture, a sky is a window or a mistake.
LEAST_SKY = 0.03
# How bright a sky by day is, in the middle of its pixels.
DAY = 90
# The part of an evening sky that is orange or pink.
WARM = 0.05
# How much of a sky may stay as it was, for one of the new one: two skies in a picture show.
LEFT = 0.08
# The part of the new sky that may cover sharp edges of the picture: beyond, something is lost.
LOST = 0.004


@cache
def model(name: str) -> Any:
    import onnxruntime  # type: ignore[import-untyped]

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = int(os.environ.get("CPU_CORES", "2"))
    # Between two pictures, the memory goes back to the system.
    options.enable_cpu_mem_arena = False
    path = str(MODELS / f"{name}.onnx")
    return onnxruntime.InferenceSession(path, options, ["CPUExecutionProvider"])


def planes(pixels: Pixels, side: int) -> NDArray[np.float32]:
    small = cv2.resize(pixels, (side, side), interpolation=cv2.INTER_AREA)
    values = (small.astype(np.float32) / 255 - MEAN) / DEVIATION
    return np.asarray(values.transpose(2, 0, 1)[None], np.float32)


class Seen:
    """A picture that SAM 2.1 looked at once, and that is asked about several times."""

    def __init__(self, pixels: Pixels) -> None:
        encoder = model("vision_encoder")
        seen = encoder.run(None, {encoder.get_inputs()[0].name: planes(pixels, 1024)})
        names = [one.name for one in encoder.get_outputs()]
        self.features = dict(zip(names, seen, strict=True))

    def at(self, *points: tuple[int, int]) -> tuple[NDArray[np.float32], Mask]:
        """What is at some points: three masks, and how sure the model is of each."""
        asked = {
            "input_points": np.array([[points]], np.float32),
            "input_labels": np.ones((1, 1, len(points)), np.int64),
            "input_boxes": np.zeros((1, 0, 4), np.float32),
        }
        decoder = model("prompt_encoder_mask_decoder")
        scores, masks, *_ = decoder.run(None, asked | self.features)
        return np.ravel(scores), np.asarray(masks[0, 0], np.float32)

    def top(self) -> tuple[Mask, float]:
        """What the top of the picture belongs to."""
        best: tuple[Mask, float] = (np.zeros((256, 256), np.float32), 0.0)
        # A tower or a tree may hide a part of the sky: several places are asked.
        for places in (
            ((512, 30), (700, 60)),
            ((200, 30), (340, 60)),
            ((820, 30), (940, 60)),
        ):
            scores, masks = self.at(*places)
            choice = int(np.argmax(scores))
            if scores[choice] > best[1]:
                best = masks[choice], float(scores[choice])
            if best[1] > SURE:
                break
        return best

    def standing(self) -> NDArray[np.bool_]:
        """The house and what is in front of it: all that is found lower in the picture."""
        found = np.zeros((256, 256), np.bool_)
        for down in (430, 500, 580, 700):
            for across in (110, 310, 512, 710, 910):
                scores, masks = self.at((across, down))
                for score, mask in zip(scores, masks, strict=True):
                    # What goes up to the top may be the sky itself.
                    if score > 0.8 and (mask > 0).mean() < 0.7 and mask[8].max() < 0:
                        found |= mask > 0
        return found


def follow(mask: Mask, guide: Mask, radius: int, ease: float) -> Mask:
    """Makes the edges of a mask follow the ones of the picture (a guided filter)."""

    def mean(values: Mask) -> Mask:
        return np.asarray(
            cv2.blur(values, (2 * radius + 1, 2 * radius + 1)), np.float32
        )

    guide_mean, mask_mean = mean(guide), mean(mask)
    slope = np.asarray(
        (mean(guide * mask) - guide_mean * mask_mean)
        / (mean(guide * guide) - guide_mean**2 + ease),
        np.float32,
    )
    shift = np.asarray(mask_mean - slope * guide_mean, np.float32)
    return mean(slope) * guide + mean(shift)


def sky_of(pixels: Pixels) -> Mask:
    """How much of each pixel is sky, from 0 to 1."""
    height, width = pixels.shape[:2]
    seen = Seen(pixels)
    scores, sure = seen.top()
    if sure < SURE:
        raise PictureError("no-sky", "no clear sky was found in this picture")
    # The first row of the mask is often lost: the sky goes up to the edge.
    scores[:3] = scores[3]
    likely = np.asarray(1 / (1 + np.exp(-scores)), np.float32)
    scale = min(1.0, FINE / max(height, width))
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    small = np.asarray(cv2.resize(pixels, size, interpolation=cv2.INTER_AREA), np.uint8)
    likely = np.asarray(cv2.resize(likely, size), np.float32)
    # The blue tells a sky from a wall better than the grey does.
    guide = np.asarray(small[:, :, 2] / 255, np.float32)
    mask = follow(likely, guide, max(2, round(max(size) / 200)), 1e-3)
    mask = np.asarray(np.clip((mask - 0.2) / 0.6, 0, 1), np.float32)
    fine = thin(small)
    standing = seen.standing().astype(np.float32)
    free = cv2.resize(standing, size, interpolation=cv2.INTER_LINEAR) < 0.5
    gaps, looks = between(small, mask, fine)
    filled = np.maximum(np.minimum(mask, 1 - fine), gaps)
    mask = np.asarray(np.where(free, filled, 0), np.float32)
    left = float((looks & free & (mask < 0.5)).mean() / max(1e-6, (mask > 0.5).mean()))
    if left > LEFT:
        raise PictureError("unsure", "the sky cannot be told apart well enough")
    mask = np.asarray(cv2.resize(mask, (width, height)), np.float32)
    # What is nearly nothing is nothing: those pixels must not move at all.
    mask = np.where(mask < 0.03, 0, np.where(mask > 0.97, 1, mask))
    return np.asarray(mask, np.float32)


def thin(pixels: Pixels) -> Mask:
    """The branches, cables and poles: thin, dark and sharp.

    A picture without the cables that are really in front of the house would lie: they stay.
    """
    grey = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
    width = max(9, round(max(pixels.shape[:2]) / 60)) | 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (width, width))
    # Seen through a disc that is wider than they are, they disappear.
    dark = cv2.morphologyEx(grey, cv2.MORPH_BLACKHAT, kernel).astype(np.float32)
    fine = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    sharp = cv2.morphologyEx(grey, cv2.MORPH_GRADIENT, fine)
    # A cloud has soft edges. A wide trunk is only sharp on its sides.
    near = cv2.dilate(sharp, kernel).astype(np.float32)
    found = np.clip((dark - 14) / 30, 0, 1) * np.clip((near - 45) / 30, 0, 1)
    return np.asarray(found, np.float32)


def between(pixels: Pixels, mask: Mask, fine: Mask) -> tuple[Mask, NDArray[np.bool_]]:
    """The sky that is seen between the branches, which the model leaves to the tree.

    Only where there are branches, with the colour of the sky around, and without anything
    between it and the sky: a white wall under a white sky stays a wall. Also gives all that
    looks like the sky above its lowest point, to know how much of it is left.
    """
    side = max(pixels.shape[:2])
    sure = mask > 0.97
    if not sure.any():
        return np.zeros_like(mask), sure
    far = np.abs(pixels - local_mean(pixels, sure, side // 12)).max(axis=2)
    alike = np.clip((45 - far) / 30, 0, 1)
    radius = max(3, side // 80)
    branches = cv2.blur(fine, (2 * radius + 1, 2 * radius + 1)) > 0.08
    reachable = ((alike > 0.3) & branches) | sure
    parts = cv2.connectedComponents(reachable.astype(np.uint8), connectivity=8)[1]
    joined = np.isin(parts, np.unique(parts[sure]))
    gaps = np.asarray(np.where(joined & ~sure, alike, 0), np.float32)
    looks = alike > 0.7
    looks[int(np.flatnonzero(sure.mean(axis=1) > 0.05).max(initial=0)) :] = False
    return gaps, looks


def edges_lost(pixels: Pixels, sure: NDArray[np.bool_]) -> float:
    """The part of the replaced sky where the picture had sharp edges."""
    grey = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    sharp = cv2.morphologyEx(grey, cv2.MORPH_GRADIENT, kernel) > 60
    inside = cv2.erode(sure.astype(np.uint8), kernel) > 0
    return int((sharp & inside).sum()) / max(1, int(inside.sum()))


def skies() -> list[str]:
    return sorted(path.stem for path in SKIES.glob("*.jpg"))


@cache
def sky(name: str) -> Picture:
    return read((SKIES / f"{name}.jpg").read_bytes())


def replace_sky(pixels: Pixels, name: str) -> tuple[Pixels, dict[str, float]]:
    mask = sky_of(pixels)
    sure = mask > 0.98
    share = float(sure.mean())
    if share < LEAST_SKY:
        raise PictureError("no-sky", "no sky was found in this picture")
    former = pixels[sure]
    warm = former[:, 0].astype(int) > former[:, 2].astype(int) + 25
    if float(np.median(former.max(axis=1))) < DAY or float(warm.mean()) > WARM:
        raise PictureError("night", "an evening or night sky is not replaced")
    if edges_lost(pixels, sure) > LOST:
        raise PictureError("unsure", "the sky cannot be told apart well enough")
    height, width = pixels.shape[:2]
    lowest = int(np.flatnonzero(sure.any(axis=1)).max()) + 1
    source = sky(name).pixels
    tall, wide = source.shape[:2]
    scale = max(float(width / wide), float(lowest / tall))
    size = (
        max(width, round(wide * scale)),
        max(lowest, round(tall * scale)),
    )
    large = cv2.resize(source, size, interpolation=cv2.INTER_CUBIC)
    left = (size[0] - width) // 2
    # The bottom of the sky goes on the horizon: it is paler there.
    fresh = np.zeros_like(pixels)
    fresh[:lowest] = large[size[1] - lowest :, left : left + width]
    touched = mask > 0
    # A branch in front of the sky holds some of its colour, which is taken away first.
    around = local_mean(pixels, sure, max(8, max(height, width) // 40))
    part = mask[touched][:, None]
    own = (pixels[touched] - part * around[touched]) / np.maximum(1 - part, 0.05)
    own = np.clip(own, 0, 255)
    mixed = part * fresh[touched] + (1 - part) * own
    result = pixels.copy()
    result[touched] = np.clip(np.rint(mixed), 0, 255).astype(np.uint8)
    return result, {"sky": round(share, 3), "kept": round(1 - float(touched.mean()), 3)}


def local_mean(pixels: Pixels, where: NDArray[np.bool_], radius: int) -> Mask:
    """The colour of the sky near each pixel."""
    weight = where.astype(np.float32)
    box = (2 * radius + 1, 2 * radius + 1)
    total = cv2.blur(weight, box)
    colours = cv2.blur(pixels.astype(np.float32) * weight[:, :, None], box)
    overall = pixels[where].mean(axis=0).astype(np.float32)
    near = colours / np.maximum(total, 1e-6)[:, :, None]
    return np.asarray(np.where(total[:, :, None] > 1e-3, near, overall), np.float32)


def remove_background(pixels: Pixels) -> tuple[Pixels, dict[str, float]]:
    """The picture with a fourth channel. The colours of the subject are not touched."""
    height, width = pixels.shape[:2]
    session = model("background")
    given = {session.get_inputs()[0].name: planes(pixels, 1024)}
    scores = np.squeeze(np.asarray(session.run(None, given)[-1], np.float32))
    if scores.min() < 0 or scores.max() > 1:
        scores = 1 / (1 + np.exp(-scores))
    mask = cv2.resize(scores, (width, height), interpolation=cv2.INTER_LINEAR)
    share = float((mask > 0.5).mean())
    if not 0.005 < share < 0.98:
        raise PictureError("no-subject", "no subject stands out of this picture")
    alpha = np.clip(np.rint(mask * 255), 0, 255).astype(np.uint8)
    return np.dstack([pixels, alpha]), {"subject": round(share, 3)}


def on_colour(cut: Pixels, colour: tuple[int, int, int]) -> Pixels:
    """Puts a subject that was cut out on a plain background."""
    part = cut[:, :, 3:].astype(np.float32) / 255
    mixed = cut[:, :, :3] * part + np.array(colour, np.float32) * (1 - part)
    result = np.rint(mixed).astype(np.uint8)
    whole = cut[:, :, 3] == 255
    result[whole] = cut[:, :, :3][whole]
    return result
