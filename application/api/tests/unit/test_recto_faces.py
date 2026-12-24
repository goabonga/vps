# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the two faces: PDF files are made here, then read."""

from decimal import Decimal

import pytest

from vps_api.recto.compare import Match, compare, fold, read_amount
from vps_api.recto.example import (
    IBAN,
    OLD_IBAN,
    Sheet,
    cii,
    pdf,
    workshop_sheet,
)
from vps_api.recto.invoice import read_invoice
from vps_api.recto.pdf import read_pdf
from vps_api.recto.xmltree import read_xml


def matches(sheet: Sheet, xml: str | None = None) -> dict[str, Match]:
    text = xml or cii(True)
    file = read_pdf(pdf(sheet, text.encode()))
    found = compare(read_invoice(read_xml(text.encode())), file.pages)
    return {one.spot.term: one for one in found}


def sheet_of(*lines: str) -> Sheet:
    sheet = Sheet()
    for number, line in enumerate(lines):
        sheet.write(50, 100 + 30 * number, line)
    return sheet


def test_the_two_faces_of_a_right_invoice_agree() -> None:
    found = matches(workshop_sheet(True))

    assert {one.state for one in found.values()} == {"same"}
    assert len(found) == 11


@pytest.mark.parametrize(
    ("line", "state"),
    [
        ("Net à payer : 1 324,00 €", "same"),
        ("NET À PAYER 1.324,00 EUR", "same"),
        ("Reste à payer 1,324.00", "same"),
        ("Total TTC 1 824,00   Net à payer 1 324,00", "same"),
        ("Net à payer : 1 342,00 €", "different"),
        # The right value is there, but the words announce another one.
        ("Net à payer : 1 342,00 €, soit 1 324,00", "same"),
        ("Thank you for your visit", "missing"),
        # A percentage, a longer number and a reference are not amounts.
        ("Net à payer 20,00 % REF-1324.00.7", "missing"),
    ],
)
def test_an_amount_is_read_next_to_its_words(line: str, state: str) -> None:
    assert matches(sheet_of(line))["BT-115"].state == state


def test_a_value_announced_as_another_one_is_not_enough() -> None:
    """The total is on the page, but the amount to pay is another one."""
    sheet = sheet_of("Total TTC 1 324,00", "Net à payer 900,00")

    assert matches(sheet)["BT-115"].state == "different"


def test_a_value_may_be_below_its_words() -> None:
    sheet = Sheet()
    for x, title, value in (
        (50, "Total HT", "1 520,00"),
        (300, "Total TTC", "1 900,00"),
    ):
        sheet.write(x, 100, title)
        sheet.write(x, 116, value)

    found = matches(sheet)

    assert found["BT-109"].state == "same"
    assert found["BT-112"].state == "different"
    assert found["BT-112"].seen[0].text == "1 900,00"


@pytest.mark.parametrize(
    ("line", "state"),
    [
        ("Date : 15/12/2026", "same"),
        ("Facture du 15 décembre 2026", "same"),
        ("Date de facture 2026-12-15", "same"),
        ("Date : 16/12/2026", "different"),
        ("Date : 99/99/2026", "missing"),
    ],
)
def test_a_date_is_read_in_every_way(line: str, state: str) -> None:
    assert matches(sheet_of(line))["BT-2"].state == state


def test_the_number_of_the_invoice() -> None:
    assert matches(sheet_of("Facture n° F-2026-0142"))["BT-1"].state == "same"
    # The start of a longer number is another number.
    longer = matches(sheet_of("Facture n° F-2026-01425"))["BT-1"]
    assert (longer.state, longer.seen[0].text) == ("different", "F-2026-01425")


def test_another_account_on_the_page_is_a_contradiction() -> None:
    spaced = " ".join(OLD_IBAN[start : start + 4] for start in range(0, 27, 4))

    assert matches(sheet_of(f"IBAN {IBAN}"))["BT-84"].state == "same"
    assert (
        matches(sheet_of(f"IBAN {spaced} BIC ABCDEFGH"))["BT-84"].state == "different"
    )
    # A text in capitals, or a wrong key, is not an account.
    assert (
        matches(sheet_of("FR99 AAAA BBBB CCCC DDDD EEEE 123"))["BT-84"].state
        == "missing"
    )


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("1 234,56", "1234.56"),
        ("1,234.56", "1234.56"),
        ("1.234", "1234.00"),
        ("12,5", "125.00"),
    ],
)
def test_read_amount(text: str, number: str) -> None:
    assert read_amount(text) == Decimal(number)


def test_folding_keeps_the_places() -> None:
    text = "Échéance İ ﬁn"

    assert len(fold(text)) == len(text)
    assert fold(text).startswith("echeance")
