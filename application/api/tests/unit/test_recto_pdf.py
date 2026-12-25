# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the reading of a PDF."""

import pytest

from vps_api.recto.example import Sheet, cii, example, pdf
from vps_api.recto.pdf import PdfError, read_pdf


def test_the_text_the_image_and_the_xml_of_a_pdf_are_read() -> None:
    file = read_pdf(example("workshop-corrected.pdf"))

    (page,) = file.pages
    assert "Atelier Brindille" in page.rows[0].text
    assert page.image and page.image.startswith(b"\x89PNG")
    assert file.xml == cii(True).encode()


def test_a_pdf_without_text_has_no_row() -> None:
    assert read_pdf(pdf(Sheet(), b"<a/>")).pages[0].rows == []


@pytest.mark.parametrize(
    "content", [b"", b"%PDF-1.7", example("workshop-corrected.pdf")[:900]]
)
def test_a_broken_pdf_is_refused(content: bytes) -> None:
    with pytest.raises(PdfError):
        read_pdf(content)
