# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Writes in a picture or a sound that a machine made it, in a form that programs read.

It is a note in the file: whoever wants to remove it can. The pixels and the sound do not
change.
"""

import struct
import zlib

PNG = b"\x89PNG\r\n\x1a\n"
# The word of the IPTC for what a model made from nothing, and for what it changed.
SOURCES = "http://cv.iptc.org/newscodes/digitalsourcetype/"
MADE = SOURCES + "trainedAlgorithmicMedia"
CHANGED = SOURCES + "compositeWithTrainedAlgorithmicMedia"
XMP = (
    '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
    'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" '
    'xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/" '
    'xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmp:CreatorTool="{model}">'
    "<Iptc4xmpExt:DigitalSourceType>{source}</Iptc4xmpExt:DigitalSourceType>"
    "</rdf:Description></rdf:RDF></x:xmpmeta>"
)
SAID = b"Made by a machine (AI-generated voice)"


def picture(content: bytes, model: str, changed: bool = False) -> bytes:
    """A PNG with the note after its header."""
    end = 8 + 8 + 13 + 4
    if content[:8] != PNG or len(content) < end:
        raise ValueError("not a PNG")
    said = XMP.format(model=model, source=CHANGED if changed else MADE).encode()
    data = b"iTXt" + b"XML:com.adobe.xmp" + bytes(5) + said
    check = struct.pack(">I", zlib.crc32(data))
    chunk = struct.pack(">I", len(data) - 4) + data + check
    return content[:end] + chunk + content[end:]


def sound(content: bytes, model: str) -> bytes:
    """A WAV with the note at its end."""
    if content[:4] != b"RIFF" or content[8:12] != b"WAVE":
        raise ValueError("not a WAV")
    fields = b""
    for name, value in ((b"ICMT", SAID), (b"ISFT", model.encode())):
        value += b"\0" * (2 - len(value) % 2)
        fields += name + struct.pack("<I", len(value)) + value
    note = b"LIST" + struct.pack("<I", len(fields) + 4) + b"INFO" + fields
    whole = content + b"\0" * (len(content) % 2) + note
    return whole[:4] + struct.pack("<I", len(whole) - 8) + whole[8:]
