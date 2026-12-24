# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the reading of the XML, which may be hostile."""

import pytest

from vps_api.recto.xmltree import MAX_DEPTH, XmlError, read_xml

ENTITIES = b'<!DOCTYPE a [<!ENTITY b "c"><!ENTITY d "&b;&b;&b;">]><a>&d;</a>'
OUTSIDE = b'<!DOCTYPE a [<!ENTITY b SYSTEM "file:///etc/passwd">]><a>&b;</a>'


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (ENTITIES, "xml_doctype"),
        (OUTSIDE, "xml_doctype"),
        (b'<!DOCTYPE a SYSTEM "http://127.0.0.1/a.dtd"><a/>', "xml_doctype"),
        (b"<a>&b;</a>", "xml_broken"),
        (b"<a>\n<b></a>", "xml_broken"),
        (b"", "xml_broken"),
        (b'<?xml version="1.0" encoding="nothing"?><a/>', "xml_broken"),
        (b"<a>" * (MAX_DEPTH + 1), "xml_too_large"),
        (b"<a>" + b"<b/>" * 100_000 + b"</a>", "xml_too_large"),
    ],
)
def test_a_hostile_xml_is_refused(content: bytes, code: str) -> None:
    with pytest.raises(XmlError) as error:
        read_xml(content)

    assert error.value.code == code


def test_an_error_tells_its_line() -> None:
    with pytest.raises(XmlError) as error:
        read_xml(b"<a>\n<b>\n</a>")

    assert error.value.line == 3
