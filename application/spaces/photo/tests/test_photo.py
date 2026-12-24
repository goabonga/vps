# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The Space, on drawn pictures. The models are replaced: their weights are not in the repository."""

import io
import json
import re
import struct
import zlib
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from inference_photo import cutout, geometry, light, pictures
from inference_photo.app import app
from inference_photo.pictures import PictureError, Pixels

SPACE = Path(__file__).resolve().parents[1]


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def file(pixels: Pixels, kind: str = "PNG", **options: object) -> bytes:
    stream = io.BytesIO()
    Image.fromarray(pixels).save(stream, kind, **options)
    return stream.getvalue()


def opened(content: bytes) -> Pixels:
    return np.asarray(Image.open(io.BytesIO(content)))


def facade(lean: float = 0.0) -> Pixels:
    """A wall with windows. `lean` narrows its top, as when the camera looks up."""
    pixels = np.full((900, 1200, 3), 190, np.uint8)
    for left in range(120, 1100, 160):
        for top in range(80, 800, 170):
            cv2.rectangle(pixels, (left, top), (left + 80, top + 110), (40, 50, 60), -1)
    inset = 1200 * lean
    before = np.array([[0, 0], [1200, 0], [1200, 900], [0, 900]], np.float32)
    after = np.array([[inset, 0], [1200 - inset, 0], [1200, 900], [0, 900]], np.float32)
    turned = cv2.warpPerspective(
        pixels, cv2.getPerspectiveTransform(before, after), (1200, 900)
    )
    return np.asarray(turned, np.uint8)


def test_leaning_walls_become_vertical() -> None:
    before = geometry.straighten(facade(0.12))
    assert before.changed
    after = geometry.straighten(before.pixels)
    assert abs(after.tilt) < abs(before.tilt) / 4
    height, width = before.pixels.shape[:2]
    assert abs(width / height - 4 / 3) < 0.01


@pytest.mark.parametrize(
    ("pixels", "reason"),
    [
        (facade(), "straight"),
        (np.full((400, 400, 3), 128, np.uint8), "unsure"),
    ],
)
def test_a_picture_without_a_leaning_wall_is_not_touched(
    pixels: Pixels, reason: str
) -> None:
    result = geometry.straighten(pixels)
    assert (result.changed, result.reason) == (False, reason)
    assert np.array_equal(result.pixels, pixels)


def test_the_pictures_of_a_series_get_the_same_light() -> None:
    wall = facade()
    dark = (wall * np.array([0.8, 0.85, 0.92])).astype(np.uint8)
    aim = light.common([light.measure(wall), light.measure(dark), light.measure(wall)])
    first, _ = light.balance(wall, aim)
    second, _ = light.balance(dark, aim)
    before = np.abs(wall.mean((0, 1)) - dark.mean((0, 1))).max()
    assert np.abs(first.mean((0, 1)) - second.mean((0, 1))).max() < before / 4


def test_the_light_of_a_picture_removes_no_detail() -> None:
    noise = np.random.default_rng(1).integers(0, 256, (200, 200, 3), np.uint8)
    result, _ = light.balance(noise)
    for colour in range(3):
        pairs = np.unique(
            np.dstack([noise[:, :, colour], result[:, :, colour]]).reshape(-1, 2),
            axis=0,
        )
        assert len(pairs) == len(np.unique(noise[:, :, colour]))


def test_the_new_sky_does_not_touch_the_building(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    pixels = facade()
    pixels[:300] = (205, 210, 215)
    mask = np.zeros((900, 1200), np.float32)
    mask[:300] = 1
    monkeypatch.setattr(cutout, "sky_of", lambda _: mask)
    answer = client.post(
        "/sky", params={"sky": "clear", "output": "png"}, content=file(pixels)
    )
    assert answer.status_code == 200, answer.text
    result = opened(answer.content)
    assert np.array_equal(result[300:], pixels[300:])
    assert not np.array_equal(result[:300], pixels[:300])
    assert b"compositeCapture" in answer.content


def test_a_night_sky_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cutout, "sky_of", lambda _: np.ones((900, 1200), np.float32))
    with pytest.raises(PictureError) as refused:
        cutout.replace_sky(np.full((900, 1200, 3), 20, np.uint8), "clear")
    assert refused.value.code == "night"


def test_a_cable_in_front_of_the_sky_stays() -> None:
    pixels = np.full((600, 900, 3), 210, np.uint8)
    cv2.line(pixels, (0, 100), (900, 300), (30, 30, 30), 3)
    found = cutout.thin(pixels)
    assert found[200, 450] > 0.9
    assert found[500, 450] == 0


def test_the_subject_keeps_its_colours(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    pixels = facade()
    alpha = np.zeros((900, 1200), np.uint8)
    alpha[200:600, 300:900] = 255
    monkeypatch.setattr(
        cutout,
        "remove_background",
        lambda given: (np.dstack([given, alpha]), {"subject": 0.2}),
    )
    cut = opened(client.post("/background", content=file(pixels)).content)
    assert np.array_equal(cut[200:600, 300:900, :3], pixels[200:600, 300:900])
    assert cut[0, 0, 3] == 0
    white = client.post(
        "/background", params={"colour": "ffffff"}, content=file(pixels)
    )
    assert tuple(opened(white.content)[0, 0]) == (255, 255, 255)
    assert client.post("/background?output=jpeg", content=b"").status_code == 422


def test_the_answer_says_what_was_done_and_not_where(client: TestClient) -> None:
    exif = Image.Exif()
    exif[0x010F] = "Camera of somebody"
    exif.get_ifd(0x8825)[1] = "N"
    sent = file(facade(0.12), "JPEG", exif=exif)
    answer = client.post("/straighten", params={"note": True}, content=sent)
    image = Image.open(io.BytesIO(answer.content))
    assert not image.getexif()
    assert b"algorithmicallyEnhanced" in answer.content
    assert b"Camera of somebody" not in answer.content
    alone = client.post("/straighten", content=sent)
    assert image.size[1] > Image.open(io.BytesIO(alone.content)).size[1]
    assert json.loads(answer.headers["x-report"])["done"] == "Perspective corrected"


def test_a_picture_lying_on_its_side_is_put_upright() -> None:
    exif = Image.Exif()
    exif[0x0112] = 6
    sent = file(np.zeros((100, 200, 3), np.uint8), "JPEG", exif=exif)
    assert pictures.read(sent).pixels.shape == (200, 100, 3)


def test_a_picture_is_enlarged(client: TestClient) -> None:
    small = file(facade()[:300, :300])
    answer = client.post("/upscale", params={"scale": 2}, content=small)
    assert opened(answer.content).shape == (600, 600, 3)
    assert client.post("/upscale?scale=9", content=small).status_code == 422
    large = file(np.zeros((3000, 4000, 3), np.uint8))
    assert client.post("/upscale?scale=4", content=large).json()["code"] == "too-large"


def bomb() -> bytes:
    """A small PNG that says to have 60000 pixels on each side."""

    def part(kind: bytes, data: bytes) -> bytes:
        check = zlib.crc32(kind + data)
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", check)

    head = struct.pack(">IIBBBBB", 60000, 60000, 8, 2, 0, 0, 0)
    data = zlib.compress(b"\0" * 1_000_000)
    return (
        b"\x89PNG\r\n\x1a\n"
        + part(b"IHDR", head)
        + part(b"IDAT", data)
        + part(b"IEND", b"")
    )


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"", "not-a-picture"),
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "not-a-picture"),
        (b"GIF89a" + b"\0" * 100, "not-a-picture"),
        (file(facade())[:2000], "not-a-picture"),
        (bomb(), "too-large"),
        (b"\0" * (pictures.MAX_BYTES + 1), "too-large"),
        (file(np.zeros((10, 10, 3), np.uint8)), "too-small"),
    ],
)
@pytest.mark.parametrize("path", ["/balance", "/measure", "/straighten"])
def test_a_hostile_file_is_refused(
    client: TestClient, path: str, content: bytes, code: str
) -> None:
    answer = client.post(path, content=content)
    assert answer.status_code == 422
    assert answer.json()["code"] == code


@pytest.mark.parametrize("aim", ["1,2,3", "0,1,1,1", "1.1.1,1,1,1", "nan,1,1,1"])
def test_a_wrong_aim_is_refused(client: TestClient, aim: str) -> None:
    answer = client.post("/balance", params={"aim": aim}, content=file(facade()))
    assert answer.status_code == 422


def test_what_the_image_installs_is_what_is_locked() -> None:
    wanted = dict(
        re.findall(
            r"^([a-z0-9-]+)==([^\s;]+)", (SPACE / "requirements.txt").read_text(), re.M
        )
    )
    lock = (SPACE.parents[1] / "uv.lock").read_text()
    locked = dict(re.findall(r'^name = "([^"]+)"\nversion = "([^"]+)"', lock, re.M))
    assert "opencv-python-headless" in wanted
    assert {name: locked[name] for name in wanted} == wanted
