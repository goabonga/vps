# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the fields of an invoice, in its two languages."""

import pytest

from vps_api.recto.example import cii, ubl
from vps_api.recto.invoice import read_invoice
from vps_api.recto.xmltree import XmlError, read_xml


def test_another_xml_is_not_an_invoice() -> None:
    with pytest.raises(XmlError) as error:
        read_invoice(read_xml(b"<html/>"))

    assert error.value.code == "not_an_invoice"


def test_a_cii_invoice_is_read_with_its_places() -> None:
    text = cii(True)

    invoice = read_invoice(read_xml(text.encode()))

    assert (invoice.syntax, invoice.level) == ("CII", "EN 16931")
    assert invoice.seller.vat_id.text == "FR59000412007"
    assert [line.name.text for line in invoice.lines][1] == "Straw-seat chair"
    payable = invoice.totals.payable
    assert payable.text == "1324.00"
    assert "DuePayableAmount" in text.splitlines()[payable.line - 1]
    assert payable.path.endswith("/ram:DuePayableAmount")


def test_a_ubl_invoice_is_read_with_its_places() -> None:
    text = ubl()

    invoice = read_invoice(read_xml(text.encode()))

    assert (invoice.syntax, invoice.level) == ("UBL", "EN 16931")
    assert invoice.due.day and invoice.due.day.isoformat() == "2027-01-17"
    assert invoice.vat[0].amount.text == "14.66"
    # A field that is missing tells where it should be: in the address.
    country = invoice.buyer.country
    assert not country
    assert "<cac:PostalAddress>" in text.splitlines()[country.line - 1]


def test_a_utf_16_file_is_read() -> None:
    text = cii(True).replace("UTF-8", "UTF-16")

    assert read_invoice(read_xml(text.encode("utf-16"))).number.text == "F-2026-0142"
