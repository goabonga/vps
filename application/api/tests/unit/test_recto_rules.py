# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the rules: a right invoice has no fault, and each change has its own."""

import re

import pytest

from vps_api.recto.example import cii, ubl
from vps_api.recto.invoice import read_invoice
from vps_api.recto.rules import Fault, check, is_iban, is_siren, title_of
from vps_api.recto.xmltree import read_xml


def faults(text: str) -> list[Fault]:
    return check(read_invoice(read_xml(text.encode())))[0]


def codes(text: str) -> set[str]:
    return {fault.code for fault in faults(text)}


def changed(old: str, new: str, text: str | None = None) -> str:
    text = text or cii(True)
    assert old in text
    return text.replace(old, new)


def without(tag: str) -> str:
    """The right invoice, without the first element of this name."""
    text, count = re.subn(
        rf"<(ram:{tag})\b[^>]*>.*?</\1>", "", cii(True), count=1, flags=re.S
    )
    assert count
    return text


def test_a_right_invoice_has_no_fault() -> None:
    assert faults(cii(True)) == []


def test_the_example_in_ubl_has_the_faults_that_it_announces() -> None:
    assert codes(ubl()) == {"BR-11", "BR-CO-14", "BR-CO-15", "RV-VAT", "RV-IBAN"}


@pytest.mark.parametrize(
    ("tag", "code"),
    [
        ("GuidelineSpecifiedDocumentContextParameter", "BR-01"),
        ("InvoiceCurrencyCode", "BR-05"),
        ("CountryID", "BR-09"),
        ("LineID", "BR-21"),
        ("BilledQuantity", "BR-22"),
        ("ChargeAmount", "BR-26"),
        ("TaxBasisTotalAmount", "BR-13"),
        ("GrandTotalAmount", "BR-14"),
        ("DuePayableAmount", "BR-15"),
        ("BasisAmount", "BR-45"),
        ("CalculatedAmount", "BR-46"),
        ("PayeePartyCreditorFinancialAccount", "BR-61"),
        ("SpecifiedTradePaymentTerms", "RV-DUE"),
        ("URIUniversalCommunication", "RV-ADDRESS"),
        ("SpecifiedLegalOrganization", "RV-SIREN"),
    ],
)
def test_what_is_missing_is_told(tag: str, code: str) -> None:
    found = {fault.code: fault for fault in faults(without(tag))}

    assert code in found
    assert all(spot.line for spot in found[code].spots)


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        (
            ">480.00</ram:LineTotal",
            ">481.00</ram:LineTotal",
            {"BR-CO-10", "BR-S-08", "RV-LINE"},
        ),
        (">304.00</ram:TaxTotal", ">304.01</ram:TaxTotal", {"BR-CO-14", "BR-CO-15"}),
        (
            ">304.00</ram:Calculated",
            ">305.00</ram:Calculated",
            {"BR-CO-14", "BR-CO-17"},
        ),
        ("1324.00", "1324.001", {"BR-CO-16", "BR-DEC-18"}),
        ("1324.00", "1 324,00 €", {"RV-NUMBER"}),
        ("20270114", "20270231", {"RV-DATE"}),
        ("20270114", "20261201", {"RV-DUE"}),
        ("FR52000", "FR53000", {"RV-IBAN"}),
        ("FR59000412007", "FR60000412007", {"RV-VAT"}),
        ("FR96000731505", "FR59000412007", {"RV-VAT"}),
        ("FR96000731505", "96000731505", {"BR-CO-09"}),
        ('"0002">000731505', '"0002">000731506', {"RV-SIREN"}),
        ('"0002">000731505', '"0002">00073150500012', {"RV-SIREN"}),
        ('"0225">000731505', '"0225">00073150500012', {"RV-ADDRESS"}),
        (' schemeID="0225">000412007', ">000412007", {"BR-62"}),
        ("urn:cen.eu:en16931:2017", "urn:factur-x.eu:1p0:basicwl", {"RV-PROFILE"}),
    ],
)
def test_what_is_wrong_is_told(old: str, new: str, expected: set[str]) -> None:
    assert codes(changed(old, new)) == expected


def test_a_sum_is_explained_with_its_numbers() -> None:
    fault = faults(changed(">1824.00<", ">1842.00<"))[0]

    assert fault.code == "BR-CO-15"
    assert "= 1,824.00" in fault.what
    assert "1,842.00" in fault.what
    assert "18.00" in fault.what


def test_an_invoice_without_vat_needs_a_reason() -> None:
    text = cii(True).replace("CategoryCode>S<", "CategoryCode>E<")

    assert {"BR-E-05", "BR-E-10"} <= codes(text)


def test_a_rate_that_the_details_forget_is_told() -> None:
    text = cii(True).replace("Percent>20.00<", "Percent>10.00<", 1)

    assert "RV-RATE" in codes(text)


def test_a_fault_of_each_line_is_not_told_a_thousand_times() -> None:
    line = "<ram:IncludedSupplyChainTradeLineItem/>"
    end = "</rsm:SupplyChainTradeTransaction>"

    found = faults(changed(end, line * 1000 + end))

    assert len([fault for fault in found if fault.code == "BR-22"]) == 8


def test_an_invented_category_does_not_make_a_code() -> None:
    found = codes(cii(True).replace("CategoryCode>S<", "CategoryCode>&lt;b&gt;long<"))

    assert "BR-CL-17" in found
    assert all(len(code) <= 20 for code in found)


@pytest.mark.parametrize(
    ("text", "right"),
    [
        ("FR5200000000010000000101200", True),
        ("FR5200000000010000000101201", False),
        ("FR520000000001000000010120", False),
        ("", False),
        ("FR٥2000000000100000001012", False),
    ],
)
def test_the_key_of_an_iban(text: str, right: bool) -> None:
    assert is_iban(text) is right


def test_the_key_of_a_siren() -> None:
    assert is_siren("000412007")
    assert not is_siren("000412008")
    assert not is_siren("٠٠٠٤١٢٠٠٧")


@pytest.mark.parametrize(
    ("code", "title"),
    [
        ("BR-CO-15", "Total with VAT"),
        ("BR-IC-10", "Reason of a sale without VAT"),
        ("BR-DEC-18", "At most two decimals for the amounts"),
        ("RV-FACE-BT-84", "IBAN to pay: PDF and XML differ"),
        ("BR-99", "BR-99"),
    ],
)
def test_a_code_has_a_title(code: str, title: str) -> None:
    assert title_of(code) == title
