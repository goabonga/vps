# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Straightens the verticals of a picture that was taken with a tilted phone.

There is no model here, only geometry: the edges of the walls, the doors and the windows are
vertical in the world. Where their lines meet says how the camera was tilted, and one rotation
undoes it. Every pixel moves by the same rule, and nothing is invented.
"""

from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

from inference_photo.pictures import Pixels

Matrix = NDArray[np.float64]

# The picture that the lines are looked for in.
SIDE = 1000
# How far from the vertical an edge of a wall may be, in degrees.
SLANT = 25.0
# Below, it is already straight. Above, the camera was tilted on purpose.
LEAST = 0.3
MOST = 20.0
# How far from the lines the vanishing point may be, in degrees.
CLOSE = 0.8
# How many lines must agree, and how many heights of the picture they add up to.
LINES = 6
LENGTH = 1.5


@dataclass(frozen=True)
class Straightened:
    pixels: Pixels
    changed: bool
    # Why nothing changed: "straight", "unsure" or "tilted".
    reason: str
    # How the camera was tilted, in degrees.
    tilt: float
    roll: float
    # The part of the picture that is left after the crop.
    kept: float


def edges(pixels: Pixels) -> NDArray[np.float64]:
    """The long edges that are nearly vertical: x1, y1, x2, y2, from the centre."""
    height, width = pixels.shape[:2]
    scale = min(1.0, SIDE / max(height, width))
    gray = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
    if scale < 1:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    found = cv2.createLineSegmentDetector().detect(gray)[0]
    if found is None:
        return np.zeros((0, 4))
    lines = found.reshape(-1, 4).astype(np.float64)
    across = np.abs(lines[:, 2] - lines[:, 0])
    along = np.abs(lines[:, 3] - lines[:, 1])
    tall = along > 0.04 * gray.shape[0]
    upright = across < np.tan(np.radians(SLANT)) * along
    lines = lines[tall & upright] / scale
    return np.asarray(lines - np.array([width, height, width, height]) / 2)


def focal(shape: tuple[int, ...]) -> float:
    """That of the main camera of a phone, about 26 mm: the metadata are not kept."""
    return 26 / 43.3 * float(np.hypot(shape[0], shape[1]))


def vertical(lines: NDArray[np.float64], length: float) -> tuple[Matrix, float] | None:
    """The direction in space that most of the edges share, and how much of them agree."""
    ones = np.full(len(lines), length)
    starts = np.column_stack([lines[:, 0], lines[:, 1], ones])
    ends = np.column_stack([lines[:, 2], lines[:, 3], ones])
    # Each edge and the centre of the camera make a plane. The vertical is in all of them.
    normals = np.cross(starts, ends)
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    weights = np.hypot(lines[:, 2] - lines[:, 0], lines[:, 3] - lines[:, 1])
    limit = np.sin(np.radians(CLOSE))
    best, support = None, 0.0
    # The same picture always gives the same answer.
    random = np.random.default_rng(0)
    longest = np.argsort(-weights)[:60]
    for _ in range(400):
        one, other = random.choice(longest, 2, replace=False)
        direction = np.cross(normals[one], normals[other])
        norm = np.linalg.norm(direction)
        if norm < 1e-3:
            continue
        direction /= norm
        if abs(direction[1]) < np.cos(np.radians(40)):
            continue
        agree = np.abs(normals @ direction) < limit
        total = float(weights[agree].sum())
        if total > support:
            best, support = agree, total
    if best is None or best.sum() < LINES:
        return None
    kept = normals[best] * np.sqrt(weights[best])[:, None]
    direction = np.linalg.svd(kept, full_matrices=False)[2][-1]
    return direction * np.sign(direction[1]), support


def turning(direction: Matrix) -> Matrix:
    """The smallest rotation that makes a direction vertical."""
    down = np.array([0.0, 1.0, 0.0])
    axis = np.cross(direction, down)
    sine, cosine = float(np.linalg.norm(axis)), float(direction @ down)
    if sine < 1e-9:
        return np.eye(3)
    x, y, z = axis / sine
    cross = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    turned: Matrix = np.eye(3) + sine * cross + (1 - cosine) * cross @ cross
    return turned


def largest(corners: Matrix, ratio: float) -> tuple[float, float, float]:
    """The largest upright rectangle of a ratio in a convex shape: its centre and half height."""
    following = np.roll(corners, -1, axis=0)
    along = following - corners
    normals = np.column_stack([-along[:, 1], along[:, 0]])
    middle = corners.mean(axis=0)
    normals *= np.sign(((middle - corners) * normals).sum(axis=1))[:, None]
    needed = np.abs(normals[:, 0]) * ratio + np.abs(normals[:, 1])
    low, high = corners.min(axis=0), corners.max(axis=0)
    centre, half = middle, 0.0
    for step in range(6):
        grid = np.stack(
            np.meshgrid(*np.linspace(low, high, 21).T, indexing="ij"), -1
        ).reshape(-1, 2)
        room = ((grid[:, None, :] - corners) * normals).sum(axis=2) / needed
        halves = room.min(axis=1)
        index = int(halves.argmax())
        if halves[index] > half:
            centre, half = grid[index], float(halves[index])
        reach = (corners.max(axis=0) - corners.min(axis=0)) / 2 ** (2 * step + 2)
        low, high = centre - reach, centre + reach
    return float(centre[0]), float(centre[1]), half


def straighten(pixels: Pixels) -> Straightened:
    height, width = pixels.shape[:2]

    def same(reason: str, tilt: float = 0.0, roll: float = 0.0) -> Straightened:
        return Straightened(pixels, False, reason, tilt, roll, 1.0)

    lines = edges(pixels)
    length = focal(pixels.shape)
    if len(lines) < LINES:
        return same("unsure")
    found = vertical(lines, length)
    if found is None or found[1] < LENGTH * height:
        return same("unsure")
    direction = found[0]
    tilt = float(np.degrees(np.arctan2(direction[2], direction[1])))
    roll = float(np.degrees(np.arctan2(direction[0], direction[1])))
    angle = float(np.degrees(np.arccos(np.clip(direction[1], -1, 1))))
    if angle < LEAST:
        return same("straight", tilt, roll)
    if angle > MOST:
        return same("tilted", tilt, roll)
    camera = np.array([[length, 0, width / 2], [0, length, height / 2], [0, 0, 1]])
    move = camera @ turning(direction) @ np.linalg.inv(camera)
    frame = np.array([[[0, 0], [width, 0], [width, height], [0, height]]], np.float64)
    corners = cv2.perspectiveTransform(frame, move)[0]
    x, y, half = largest(corners, width / height)
    # As many pixels as in the crop: the sharpness of the middle stays.
    scale = min(1.0, 2 * half / height)
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    fit = size[1] / (2 * half)
    crop = np.array(
        [
            [fit, 0, size[0] / 2 - fit * x],
            [0, fit, size[1] / 2 - fit * y],
            [0, 0, 1],
        ]
    )
    turned = cv2.warpPerspective(
        pixels,
        crop @ move,
        size,
        flags=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_REPLICATE,
    )
    area = cv2.contourArea(corners.astype(np.float32))
    kept = min(1.0, 4 * half * half * width / height / area)
    return Straightened(np.asarray(turned, np.uint8), True, "", tilt, roll, kept)
