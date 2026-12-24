# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the report on a file."""

import pytest

from vps_api.recto.example import Sheet, cii, example, pdf, workshop_sheet
from vps_api.recto.report import report_on


def test_the_example_shows_what_the_file_forgets() -> None:
    report = report_on(example("workshop-to-correct.pdf"))

    assert [one["code"] for one in report["faults"]] == [
        "RV-FACE-BT-115",
        "RV-FACE-BT-84",
        "RV-ADDRESS",
        "RV-MENTION",
    ]
    assert "advance" in report["faults"][0]["title"]
    # The words to copy on the invoice stay in French, apart from the explanation.
    assert report["faults"][3]["quote"].startswith("Escompte pour paiement")
    seen = {one["term"]: one for one in report["matches"]}["BT-84"]
    assert seen["state"] == "different"
    # The place is a part of the page, on its lower half.
    box = seen["seen"][0]["box"]
    assert 0 < box["left"] < 0.3 and 0.6 < box["top"] < 0.7
    assert report["pages"][0]["image"].startswith("data:image/png;base64,iVBOR")


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        (b"%PDF-1.7", "pdf_broken"),
        (b"PK\x03\x04", "unknown_file"),
        (
            example("workshop-corrected.pdf").replace(
                b"/EmbeddedFiles", b"/EmbeddedFilez"
            ),
            "pdf_without_xml",
        ),
        (pdf(Sheet(), b"<html/>"), "not_an_invoice"),
    ],
)
def test_a_file_that_is_not_an_invoice(content: bytes, problem: str) -> None:
    assert report_on(content)["problem"] == problem


def test_a_page_without_text_is_not_compared() -> None:
    report = report_on(pdf(Sheet(), cii(True).encode()))

    states = {one["code"]: one["state"] for one in report["checks"]}
    assert report["has_text"] is False
    assert states["RV-FACE"] == "skipped"
    assert report["faults"] == []


def test_the_attached_file_must_have_its_name() -> None:
    report = report_on(pdf(workshop_sheet(True), cii(True).encode(), "invoice.xml"))

    assert [one["code"] for one in report["faults"]] == ["RV-ATTACHED"]


def test_the_report_tells_what_was_checked() -> None:
    report = report_on(cii(True).encode())

    states = {one["code"]: one["state"] for one in report["checks"]}
    assert (report["errors"], report["warnings"]) == (0, 0)
    assert states["BR-CO-15"] == "passed"
    assert states["BR-E-10"] == "skipped"
    assert "RV-FACE" not in states
