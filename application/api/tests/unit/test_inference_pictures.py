# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What leaves of a picture, and the files that are refused."""

import random
import struct
import zlib

import pytest

from vps_api.inference.pictures import MAX_BYTES, PictureError, clean, exif

SECRET = b"48.8566 N, camera of somebody"


def segment(marker: int, data: bytes) -> bytes:
    return bytes([0xFF, marker]) + struct.pack(">H", len(data) + 2) + data


def jpeg(
    *segments: bytes, width: int = 640, height: int = 480, tail: bytes = b""
) -> bytes:
    """The structure of a JPEG. Its compressed data mean nothing."""
    size = struct.pack(">HH", height, width)
    frame = segment(0xC0, b"\x08" + size + b"\x03\x01\x22\0\x02\x11\1\x03\x11\1")
    scan = segment(0xDA, b"\x03\x01\0\x02\x11\x03\x11\0\x3f\0")
    data = b"\x12\xff\0\x34" * 20
    return b"\xff\xd8" + b"".join(segments) + frame + scan + data + b"\xff\xd9" + tail


def chunk(kind: bytes, data: bytes) -> bytes:
    check = zlib.crc32(kind + data)
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", check)


def png(*chunks: bytes, width: int = 640, height: int = 480) -> bytes:
    head = chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    end = chunk(b"IDAT", zlib.compress(b"\0" * 100)) + chunk(b"IEND", b"")
    return b"\x89PNG\r\n\x1a\n" + head + b"".join(chunks) + end


def webp(*chunks: tuple[bytes, bytes]) -> bytes:
    size = (639).to_bytes(3, "little") + (479).to_bytes(3, "little")
    parts = [(b"VP8X", b"\x2c\0\0\0" + size), (b"VP8 ", b"\0" * 10), *chunks]
    body = b"WEBP" + b"".join(
        kind + struct.pack("<I", len(data)) + data + b"\0" * (len(data) % 2)
        for kind, data in parts
    )
    return b"RIFF" + struct.pack("<I", len(body)) + body


def place(orientation: int) -> bytes:
    """An EXIF block with an orientation, and something private after it."""
    block = exif(orientation)
    data = block[4:] + SECRET
    return segment(0xE1, data)


@pytest.mark.parametrize(
    ("content", "media_type"),
    [
        (jpeg(place(1), segment(0xFE, SECRET), segment(0xED, SECRET)), "image/jpeg"),
        (jpeg(segment(0xE1, b"http://ns.adobe.com/xap/1.0/\0" + SECRET)), "image/jpeg"),
        # A second picture after the first one, as the phones write.
        (jpeg(tail=jpeg(place(1)) + SECRET), "image/jpeg"),
        (png(chunk(b"eXIf", SECRET), chunk(b"tEXt", SECRET)), "image/png"),
        (png() + SECRET, "image/png"),
        (webp((b"EXIF", SECRET), (b"XMP ", SECRET)), "image/webp"),
        (webp() + SECRET, "image/webp"),
    ],
)
def test_what_is_private_does_not_leave(content: bytes, media_type: str) -> None:
    assert SECRET in content
    result = clean(content)
    assert SECRET not in result.content
    assert (result.media_type, result.width, result.height) == (media_type, 640, 480)
    # What is clean stays the same.
    assert clean(result.content) == result


@pytest.mark.parametrize("orientation", [3, 6, 8])
def test_a_picture_stays_upright(orientation: int) -> None:
    result = clean(jpeg(place(orientation)))
    assert exif(orientation) in result.content
    size = (480, 640) if orientation >= 5 else (640, 480)
    assert (result.width, result.height) == size


def test_the_colours_stay() -> None:
    profile = segment(0xE2, b"ICC_PROFILE\0" + b"p3")
    adobe = segment(0xEE, b"Adobe\0d\0\0\0\0\1")
    result = clean(jpeg(profile, adobe)).content
    assert profile in result
    assert adobe in result
    assert chunk(b"iCCP", b"p3") in clean(png(chunk(b"iCCP", b"p3"))).content


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"", "not_a_picture"),
        (b"<svg/>", "not_a_picture"),
        (b"GIF89a" + b"\0" * 50, "not_a_picture"),
        (b"\xff\xd8\xff", "not_a_picture"),
        (jpeg()[:30], "not_a_picture"),
        (png()[:40], "not_a_picture"),
        (png(chunk(b"ABCD", b"")), "not_a_picture"),
        (b"RIFF\0\0\0\0WEBP", "not_a_picture"),
        (jpeg(width=60_000, height=60_000), "picture_too_large"),
        (png(width=2**31, height=2**31), "picture_too_large"),
        (png(width=20_000, height=100), "picture_too_large"),
        (png(width=10, height=10), "picture_too_small"),
        (b"\0" * (MAX_BYTES + 1), "picture_too_large"),
    ],
)
def test_a_hostile_file_is_refused(content: bytes, code: str) -> None:
    with pytest.raises(PictureError) as refused:
        clean(content)
    assert refused.value.code == code


def test_a_broken_file_gives_no_other_error() -> None:
    chance = random.Random(1)  # noqa: S311
    for source in (
        jpeg(place(6)),
        png(chunk(b"tEXt", SECRET)),
        webp((b"EXIF", SECRET)),
    ):
        for _ in range(1500):
            content = bytearray(source)
            for _ in range(chance.randint(1, 4)):
                content[chance.randrange(len(content))] = chance.randrange(256)
            try:
                clean(bytes(content[: chance.randint(1, len(content))]))
            except PictureError:
                continue
