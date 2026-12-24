# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Cleans a picture before it leaves: what it says about its owner stays here.

The place, the date, the camera and the thumbnail are cut out of the file, whose pixels are not
decoded: this machine is small, and the readers of pictures are a large target. The size is
read in the header, so that a bomb is refused at once.
"""

import struct
from dataclasses import dataclass

MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 24_000_000
MAX_SIDE = 12_000
MIN_SIDE = 64

PNG = b"\x89PNG\r\n\x1a\n"
# What a PNG needs to be drawn in its colours.
PNG_KEPT = {
    b"IHDR",
    b"PLTE",
    b"tRNS",
    b"gAMA",
    b"cHRM",
    b"sRGB",
    b"iCCP",
    b"IDAT",
    b"IEND",
}
WEBP_KEPT = {b"VP8 ", b"VP8L", b"VP8X", b"ALPH", b"ICCP"}
ORIENTATION = 0x0112


class PictureError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Clean:
    content: bytes
    media_type: str
    width: int
    height: int


def clean(content: bytes) -> Clean:
    """The same picture without its metadata, or an error that names what is wrong."""
    if len(content) > MAX_BYTES:
        raise PictureError("picture_too_large", "a picture weighs 15 MB at most")
    readers = (
        (content[:3] == b"\xff\xd8\xff", "image/jpeg", jpeg),
        (content[:8] == PNG, "image/png", png),
        (content[:4] == b"RIFF" and content[8:12] == b"WEBP", "image/webp", webp),
    )
    for found, media_type, reader in readers:
        if not found:
            continue
        try:
            result, width, height = reader(content)
        except (IndexError, struct.error, ValueError) as error:
            raise broken() from error
        if min(width, height) < MIN_SIDE:
            raise PictureError("picture_too_small", "each side needs 64 pixels")
        if width * height > MAX_PIXELS or max(width, height) > MAX_SIDE:
            raise PictureError(
                "picture_too_large", "a picture has 24 megapixels at most"
            )
        return Clean(result, media_type, width, height)
    raise broken()


def broken() -> PictureError:
    return PictureError("not_a_picture", "a JPEG, PNG or WebP picture is needed")


def jpeg(content: bytes) -> tuple[bytes, int, int]:
    kept = [content[:2]]
    width = height = 0
    at = 2
    orientation = 1
    while True:
        if content[at] != 0xFF:
            raise ValueError("no marker")
        marker = content[at + 1]
        if marker == 0xFF:
            at += 1
            continue
        if marker == 0xD9:
            raise ValueError("no picture")
        (size,) = struct.unpack_from(">H", content, at + 2)
        end = at + 2 + size
        if size < 2 or end > len(content):
            raise ValueError("a segment is cut")
        data = content[at + 4 : end]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack_from(">HH", data, 1)
        if marker == 0xE1 and data[:6] == b"Exif\0\0":
            orientation = turned(data[6:])
        # The colours: the profile, and the transform that Adobe names.
        colours = (marker == 0xE2 and data[:11] == b"ICC_PROFILE") or (
            marker == 0xEE and data[:5] == b"Adobe"
        )
        if not (0xE0 <= marker <= 0xEF or marker == 0xFE) or colours:
            kept.append(content[at:end])
        at = end
        if marker == 0xDA:
            break
    if not width or not height:
        raise ValueError("no size")
    # What follows the end of the picture may be another one, with its metadata.
    kept.append(content[at : first_end(content, at)])
    if orientation != 1:
        kept.insert(1, exif(orientation))
        if orientation >= 5:
            width, height = height, width
    return b"".join(kept), width, height


def first_end(content: bytes, at: int) -> int:
    """The end of the first picture. In the compressed data, 0xFF is followed by 0 or 0xD0-0xD7;
    between the scans of a progressive picture come more segments."""
    while (at := content.find(b"\xff", at)) >= 0 and at + 1 < len(content):
        marker = content[at + 1]
        if marker == 0xD9:
            return at + 2
        if marker in (0x00, 0xFF) or 0xD0 <= marker <= 0xD7:
            at += 1 if marker == 0xFF else 2
            continue
        if marker == 0xFE or 0xE0 <= marker <= 0xEF:
            raise ValueError("metadata inside the picture")
        (size,) = struct.unpack_from(">H", content, at + 2)
        at += 2 + size
    return len(content)


def turned(tiff: bytes) -> int:
    """The orientation that an EXIF block gives. The pixels are not upright without it."""
    try:
        order = {b"II": "<", b"MM": ">"}[tiff[:2]]
        (start,) = struct.unpack_from(order + "I", tiff, 4)
        (count,) = struct.unpack_from(order + "H", tiff, start)
        for entry in range(min(count, 200)):
            tag, _, _, value = struct.unpack_from(
                order + "HHIH", tiff, start + 2 + 12 * entry
            )
            if tag == ORIENTATION and 1 <= value <= 8:
                return int(value)
    except (KeyError, struct.error):
        pass
    return 1


def exif(orientation: int) -> bytes:
    """An EXIF block that says nothing else."""
    tiff = b"MM\0\x2a" + struct.pack(
        ">IHHHIHHI", 8, 1, ORIENTATION, 3, 1, orientation, 0, 0
    )
    return b"\xff\xe1" + struct.pack(">H", 8 + len(tiff)) + b"Exif\0\0" + tiff


def png(content: bytes) -> tuple[bytes, int, int]:
    kept = [PNG]
    width = height = 0
    at = len(PNG)
    while True:
        (size,) = struct.unpack_from(">I", content, at)
        kind = content[at + 4 : at + 8]
        end = at + 12 + size
        if end > len(content):
            raise ValueError("a chunk is cut")
        if kind == b"IHDR":
            width, height = struct.unpack_from(">II", content, at + 8)
        elif not width:
            raise ValueError("no header")
        if kind in PNG_KEPT:
            kept.append(content[at:end])
        elif not kind[0] & 0x20:
            raise ValueError("a critical chunk that is not known")
        at = end
        if kind == b"IEND":
            return b"".join(kept), width, height


def webp(content: bytes) -> tuple[bytes, int, int]:
    kept: list[bytes] = []
    width = height = 0
    (total,) = struct.unpack_from("<I", content, 4)
    last = min(len(content), 8 + total)
    at = 12
    while at + 8 <= last:
        kind = content[at : at + 4]
        (size,) = struct.unpack_from("<I", content, at + 4)
        data = content[at + 8 : at + 8 + size]
        if len(data) < size:
            raise ValueError("a chunk is cut")
        if kind == b"VP8X":
            width = 1 + int.from_bytes(data[4:7], "little")
            height = 1 + int.from_bytes(data[7:10], "little")
            # Neither EXIF, XMP nor animation.
            data = bytes([data[0] & ~0x0E]) + data[1:]
        elif kind == b"VP8 " and not width:
            if data[3:6] != b"\x9d\x01\x2a":
                raise ValueError("no start code")
            width, height = (one & 0x3FFF for one in struct.unpack_from("<HH", data, 6))
        elif kind == b"VP8L" and not width:
            if data[0] != 0x2F:
                raise ValueError("no signature")
            (bits,) = struct.unpack_from("<I", data, 1)
            width, height = 1 + (bits & 0x3FFF), 1 + (bits >> 14 & 0x3FFF)
        if kind in WEBP_KEPT:
            kept.append(kind + struct.pack("<I", size) + data + b"\0" * (size % 2))
        at += 8 + size + size % 2
    if not width:
        raise ValueError("no picture")
    body = b"WEBP" + b"".join(kept)
    return b"RIFF" + struct.pack("<I", len(body)) + body, width, height
