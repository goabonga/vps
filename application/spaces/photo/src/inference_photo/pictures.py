# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Reads the picture of a request, and writes the one of the answer with its mark."""

import io
import json
import warnings
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageCms, ImageDraw, ImageFont, UnidentifiedImageError

Pixels = NDArray[np.uint8]

MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 24_000_000
MIN_SIDE = 64
MAX_SIDE = 12_000
FORMATS = ("JPEG", "PNG", "WEBP")

# A picture that says to be larger than this is not decoded at all.
Image.MAX_IMAGE_PIXELS = MAX_PIXELS

SOURCES = "http://cv.iptc.org/newscodes/digitalsourcetype/"


class PictureError(Exception):
    """What is wrong with the picture, for the customer."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Picture:
    pixels: Pixels
    icc: bytes | None


def read(content: bytes) -> Picture:
    """The pixels, upright, in sRGB. Its metadata go no further: they may say where it was taken."""
    if len(content) > MAX_BYTES:
        raise PictureError("too-large", "the picture must weigh 15 MB at most")
    try:
        with warnings.catch_warnings():
            # Between one and two times the limit, Pillow only warns.
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image: Image.Image = Image.open(io.BytesIO(content), formats=FORMATS)
            width, height = image.size
            if width * height > MAX_PIXELS or max(width, height) > MAX_SIDE:
                raise PictureError("too-large", "24 megapixels at most")
            if min(width, height) < MIN_SIDE:
                raise PictureError("too-small", "each side needs 64 pixels")
            image.load()
    except PictureError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise PictureError("too-large", "24 megapixels at most") from error
    except (
        UnidentifiedImageError,
        OSError,
        SyntaxError,
        ValueError,
        EOFError,
    ) as error:
        raise PictureError(
            "not-a-picture", "a JPEG, PNG or WebP picture is needed"
        ) from error
    orientation = image.getexif().get(0x0112, 1)
    image = in_srgb(image)
    if turn := TURNS.get(orientation):
        image = image.transpose(turn)
    return Picture(np.asarray(image, dtype=np.uint8), None)


TURNS = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}


def in_srgb(image: Image.Image) -> Image.Image:
    """The colours that a browser would show: the phones often write in Display P3."""
    profile = image.info.get("icc_profile")
    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        # What is transparent becomes white, as on the page of a shop.
        image = image.convert("RGBA")
        white = Image.new("RGBA", image.size, "white")
        image = Image.alpha_composite(white, image)
    if profile and image.mode in ("RGB", "RGBA"):
        try:
            source = ImageCms.ImageCmsProfile(io.BytesIO(profile))
            srgb = ImageCms.createProfile("sRGB")
            image = image.convert("RGB")
            converted = ImageCms.profileToProfile(image, source, srgb)
            return converted if converted else image
        except (ImageCms.PyCMSError, OSError):
            # A broken profile: the numbers are taken as they are.
            pass
    return image.convert("RGB")


def mark(done: str, source: str) -> bytes:
    """What was done to the picture, where the software that shows it looks (XMP, of IPTC)."""
    return (
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description rdf:about=""'
        ' xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/"'
        ' xmlns:dc="http://purl.org/dc/elements/1.1/"'
        ' xmlns:xmp="http://ns.adobe.com/xap/1.0/"'
        f' Iptc4xmpExt:DigitalSourceType="{SOURCES}{source}"'
        ' xmp:CreatorTool="inference-photo">'
        '<dc:description><rdf:Alt><rdf:li xml:lang="x-default">'
        f"{escape(done)}</rdf:li></rdf:Alt></dc:description>"
        "</rdf:Description></rdf:RDF></x:xmpmeta>"
    ).encode()


def write(pixels: Pixels, done: str, source: str, output: str = "jpeg") -> bytes:
    """The file of the answer. The mark is always there: nothing in the api removes it."""
    image = Image.fromarray(pixels)
    stream = io.BytesIO()
    xmp = mark(done, source)
    if output == "png":
        from PIL.PngImagePlugin import PngInfo

        info = PngInfo()
        info.add_itxt("XML:com.adobe.xmp", xmp.decode())
        image.save(stream, "PNG", pnginfo=info, compress_level=3)
    else:
        image.save(stream, "JPEG", quality=93, subsampling=0, xmp=xmp)
    return stream.getvalue()


def note(pixels: Pixels, text: str) -> Pixels:
    """Adds a line under the picture that says what was done. It covers nothing."""
    height, width = pixels.shape[:2]
    size = max(14, round(min(width, height) / 45))
    band = Image.new("RGB", (width, round(size * 2)), (24, 24, 24))
    font = ImageFont.load_default(size)
    ImageDraw.Draw(band).text(
        (size, size), text, font=font, fill=(240, 240, 240), anchor="lm"
    )
    return np.vstack([pixels[:, :, :3], np.asarray(band, dtype=np.uint8)])


def report(values: dict[str, Any]) -> str:
    return json.dumps(values, separators=(",", ":"))
