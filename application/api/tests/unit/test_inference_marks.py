# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The mark of what a machine made."""

import io
import struct
import wave
import zlib

import pytest

from vps_api.inference import marks, pictures


def png() -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        check = struct.pack(">I", zlib.crc32(kind + data))
        return struct.pack(">I", len(data)) + kind + data + check

    size = struct.pack(">IIBBBBB", 64, 64, 8, 0, 0, 0, 0)
    rows = zlib.compress((b"\0" + bytes(64)) * 64)
    chunks = chunk(b"IHDR", size) + chunk(b"IDAT", rows) + chunk(b"IEND", b"")
    return b"\x89PNG\r\n\x1a\n" + chunks


def test_a_picture_says_that_a_machine_made_it() -> None:
    marked = marks.picture(png(), "some-model")
    assert b"digitalsourcetype/trainedAlgorithmicMedia" in marked
    assert b"some-model" in marked
    assert b"compositeWithTrained" in marks.picture(png(), "x", changed=True)
    # It is still the same picture: without the note, not a byte differs.
    assert pictures.clean(marked).content == png()
    with pytest.raises(ValueError, match="PNG"):
        marks.picture(b"GIF89a", "x")


def test_a_sound_says_that_a_machine_made_it() -> None:
    file = io.BytesIO()
    with wave.open(file, "wb") as sound:
        sound.setnchannels(1)
        sound.setsampwidth(2)
        sound.setframerate(8000)
        sound.writeframes(bytes(1000))
    marked = marks.sound(file.getvalue(), "some-model")
    assert b"AI-generated voice" in marked
    assert struct.unpack_from("<I", marked, 4)[0] == len(marked) - 8
    with wave.open(io.BytesIO(marked)) as again:
        assert again.readframes(1000) == bytes(1000)
    with pytest.raises(ValueError, match="WAV"):
        marks.sound(b"ID3", "x")
