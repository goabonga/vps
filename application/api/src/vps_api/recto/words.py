# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""How the page writes an amount, a date and the name of a field."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")

NAMES = {
    "BT-1": "Invoice number",
    "BT-2": "Invoice date",
    "BT-3": "Type of document",
    "BT-5": "Currency",
    "BT-9": "Due date",
    "BT-20": "Payment terms",
    "BT-22": "Note",
    "BT-24": "Declared profile",
    "BT-27": "Seller name",
    "BT-29": "Seller identifier",
    "BT-30": "Seller SIREN",
    "BT-31": "Seller VAT number",
    "BT-32": "Seller tax number",
    "BT-34": "Seller electronic address",
    "BT-40": "Seller country",
    "BT-44": "Customer name",
    "BT-46": "Customer identifier",
    "BT-47": "Customer SIREN",
    "BT-48": "Customer VAT number",
    "BT-49": "Customer electronic address",
    "BT-55": "Customer country",
    "BT-81": "Means of payment",
    "BT-84": "IBAN to pay",
    "BT-92": "Allowance",
    "BT-95": "VAT category of the allowance",
    "BT-96": "VAT rate of the allowance",
    "BT-99": "Charge",
    "BT-102": "VAT category of the charge",
    "BT-103": "VAT rate of the charge",
    "BT-106": "Sum of the lines",
    "BT-107": "Total of the allowances",
    "BT-108": "Total of the charges",
    "BT-109": "Total before VAT",
    "BT-110": "Total VAT",
    "BT-112": "Total with VAT",
    "BT-113": "Already paid",
    "BT-114": "Rounding",
    "BT-115": "Amount due",
    "BT-116": "VAT base",
    "BT-117": "VAT amount",
    "BT-118": "VAT category",
    "BT-119": "VAT rate",
    "BT-120": "Reason of the exemption",
    "BT-121": "Code of the reason of the exemption",
    "BT-126": "Line number",
    "BT-129": "Quantity",
    "BT-130": "Unit",
    "BT-131": "Amount of the line",
    "BT-136": "Allowance of the line",
    "BT-141": "Charge of the line",
    "BT-146": "Unit price",
    "BT-149": "Quantity of the price",
    "BT-151": "VAT category of the line",
    "BT-152": "VAT rate of the line",
    "BT-153": "Item",
}

AMOUNTS = {
    *("BT-92", "BT-99", "BT-106", "BT-107", "BT-108", "BT-109", "BT-110", "BT-112"),
    *("BT-113", "BT-114", "BT-115", "BT-116", "BT-117", "BT-131", "BT-136", "BT-141"),
    "BT-146",
}
DATES = {"BT-2", "BT-9"}
# The locale of the server does not decide.
MONTHS = [
    *("January", "February", "March", "April", "May", "June", "July", "August"),
    *("September", "October", "November", "December"),
]


def small(term: str) -> str:
    """The name of a field, inside a sentence. SIREN, VAT and IBAN stay in capitals."""
    name = NAMES[term]
    return name if name[:2].isupper() else name[0].lower() + name[1:]


def rounded(number: Decimal) -> Decimal:
    """To the cent, as on an invoice: a half goes up."""
    return number.quantize(CENT, ROUND_HALF_UP)


def amount(number: Decimal) -> str:
    """1668 becomes "1,668.00". No decimal is hidden."""
    decimals = max(2, -int(number.as_tuple().exponent))
    return f"{number:,.{decimals}f}"


def plain(number: Decimal) -> str:
    """20.00 becomes "20"."""
    text = f"{number:f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def day(value: date) -> str:
    return f"{value.day} {MONTHS[value.month - 1]} {value.year}"


def shown(term: str, text: str, number: Decimal | None, value: date | None) -> str:
    """The text of a field, as people write it."""
    if term in AMOUNTS and number is not None:
        return amount(number)
    if term in DATES and value is not None:
        return day(value)
    return text
