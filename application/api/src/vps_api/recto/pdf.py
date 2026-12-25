# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What a PDF shows: its pages as images, its text with its places, and the XML it carries.

PDFium, the reader of Chromium, does the work. It is native code on a file that may be
hostile: only the separate process of sandbox.py calls this module.
"""

import struct
import zlib
from dataclasses import dataclass, field

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

# An invoice is short. The rest is told as not read.
MAX_PAGES = 10
MAX_IMAGES = 3
MAX_CHARACTERS = 30_000
MAX_ATTACHMENTS = 20
MAX_XML = 5 * 1024 * 1024
IMAGE_WIDTH = 1000
IMAGE_HEIGHT = 1500

NAMES = ("factur-x.xml", "xrechnung.xml", "zugferd-invoice.xml")


class PdfError(Exception):
    """Why the PDF cannot be used: a code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


Box = tuple[float, float, float, float]


@dataclass
class Row:
    """Characters on a same line, from left to right, each with its box in points."""

    text: str = ""
    boxes: list[Box | None] = field(default_factory=list)

    def add(self, character: str, box: Box | None) -> None:
        self.text += character
        self.boxes.append(box)

    def box(self, start: int, end: int) -> Box | None:
        """What surrounds a part of the row."""
        boxes = [one for one in self.boxes[start:end] if one]
        if not boxes:
            return None
        return (
            min(one[0] for one in boxes),
            min(one[1] for one in boxes),
            max(one[2] for one in boxes),
            max(one[3] for one in boxes),
        )


@dataclass
class Page:
    width: float
    height: float
    rows: list[Row]
    image: bytes | None = None


@dataclass
class Pdf:
    pages: list[Page]
    page_count: int
    xml: bytes | None
    xml_name: str


def read_pdf(content: bytes) -> Pdf:
    try:
        document = pdfium.PdfDocument(content)
    except pdfium.PdfiumError as error:
        locked = "password" in str(error).lower()
        raise PdfError("pdf_locked" if locked else "pdf_broken") from error
    try:
        name, xml = _attached_xml(document)
        count = len(document)
        if not count:
            raise PdfError("pdf_broken")
        pages = []
        characters = 0
        for index in range(min(count, MAX_PAGES)):
            page = document[index]
            read, size = _read_page(page, index < MAX_IMAGES, characters)
            characters += size
            pages.append(read)
            page.close()
        return Pdf(pages, count, xml, name)
    except pdfium.PdfiumError as error:
        raise PdfError("pdf_broken") from error


def _attached_xml(document: pdfium.PdfDocument) -> tuple[str, bytes | None]:
    """The XML of the invoice: the one with a known name first."""
    found = []
    for index in range(min(document.count_attachments(), MAX_ATTACHMENTS)):
        attachment = document.get_attachment(index)
        name = attachment.get_name()
        if name.lower().endswith(".xml"):
            found.append((name, attachment))
    found.sort(key=lambda one: one[0].lower() not in NAMES)
    if not found:
        return "", None
    name, attachment = found[0]
    content = bytes(attachment.get_data())
    if len(content) > MAX_XML:
        raise PdfError("xml_too_large")
    return name[:100], content


def _placed(box: Box, turn: int, size: tuple[float, float], origin: Box) -> Box:
    """A box from the top left corner of the page as it is shown."""
    left, bottom, right, top = box
    left, right = left - origin[0], right - origin[0]
    bottom, top = bottom - origin[1], top - origin[1]
    width, height = size
    if turn == 90:
        return bottom, left, top, right
    if turn == 180:
        return width - right, bottom, width - left, top
    if turn == 270:
        return width - top, height - right, width - bottom, height - left
    return left, height - top, right, height - bottom


def _read_page(page: pdfium.PdfPage, image: bool, before: int) -> tuple[Page, int]:
    size = page.get_size()
    if not (1 <= size[0] <= 20_000 and 1 <= size[1] <= 20_000):
        raise PdfError("pdf_broken")
    text = page.get_textpage()
    turn, origin = page.get_rotation(), page.get_bbox()
    count = min(text.count_chars(), MAX_CHARACTERS - before)
    characters: list[tuple[str, Box]] = []
    for index in range(count):
        code = pdfium_c.FPDFText_GetUnicode(text, index)
        # PDFium adds spaces and ends of lines of its own: _rows makes them from the places.
        if code <= 32 or code == 0xA0 or code > 0x10FFFF or 0xD800 <= code < 0xE000:
            continue
        box = _placed(text.get_charbox(index, loose=True), turn, size, origin)
        characters.append((chr(code), box))
    text.close()
    picture = _png(page, size) if image else None
    return Page(size[0], size[1], _rows(characters), picture), count


def _rows(characters: list[tuple[str, Box]]) -> list[Row]:
    """Puts together what is on a same line. A tab stands for the gap between two columns."""
    lines: list[tuple[float, float, list[tuple[str, Box]]]] = []
    for character, box in sorted(characters, key=lambda one: one[1][1] + one[1][3]):
        middle = (box[1] + box[3]) / 2
        height = box[3] - box[1]
        if lines and abs(middle - lines[-1][0]) <= 0.35 * max(height, lines[-1][1]):
            lines[-1][2].append((character, box))
        else:
            lines.append((middle, height, [(character, box)]))
    rows = []
    for _, height, line in lines:
        row = Row()
        end: float | None = None
        for character, box in sorted(line, key=lambda one: one[1][0]):
            if end is not None:
                gap = (box[0] - end) / (height or 1)
                if gap > 0.9:
                    row.add("\t", None)
                elif gap > 0.12:
                    row.add(" ", None)
            row.add(character, box)
            end = max(box[2], end or 0)
        rows.append(row)
    return rows


def _png(page: pdfium.PdfPage, size: tuple[float, float]) -> bytes:
    scale = min(IMAGE_WIDTH / size[0], IMAGE_HEIGHT / size[1])
    bitmap = page.render(scale=scale, rev_byteorder=True, grayscale=False)
    raw, stride, channels = bytes(bitmap.buffer), bitmap.stride, bitmap.n_channels
    rows = bytearray()
    for y in range(bitmap.height):
        line = raw[y * stride : y * stride + bitmap.width * channels]
        rows += b"\0" + line
    kind = {1: 0, 3: 2, 4: 6}[channels]
    header = struct.pack(">IIBBBBB", bitmap.width, bitmap.height, 8, kind, 0, 0, 0)
    bitmap.close()

    def chunk(name: bytes, data: bytes) -> bytes:
        total = zlib.crc32(name + data)
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", total)

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes(rows), 6))
        + chunk(b"IEND", b"")
    )
