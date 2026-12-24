# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What is checked in the XML of an invoice, and how each fault is explained.

The codes that start with BR- are the ones of the European standard EN 16931, so that people
can find them again in the answer of another tool. The explanations and the code are ours:
no file of the standard is copied here. The codes that start with RV- are our own checks.
"""

import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from itertools import islice
from typing import Literal

from vps_api.recto.invoice import Invoice, Party, Spot, Vat
from vps_api.recto.words import CENT, NAMES, amount, plain, rounded, small

Level = Literal["error", "warning"]
ZERO = Decimal(0)
# A fault that repeats on each line is told a few times, not a thousand.
MAX_FAULTS = 8

CATEGORIES = {
    "S": "standard or reduced rate",
    "Z": "zero rate",
    "E": "exempt",
    "AE": "reverse charge",
    "K": "supply inside the European Union",
    "G": "export",
    "O": "out of the scope of VAT",
    "L": "Canary Islands",
    "M": "Ceuta and Melilla",
}
# How the standard names the rules of each category.
RULE_OF = {"K": "IC", "L": "AF", "M": "AG"}


def vat_code(category: str, number: str) -> str:
    """BR-S-08 is the eighth rule of the category S. The file may invent a category."""
    if category not in CATEGORIES:
        return "BR-CL-17"
    return f"BR-{RULE_OF.get(category, category)}-{number}"


@dataclass(frozen=True)
class Fault:
    code: str
    level: Level
    title: str
    what: str
    fix: str
    spots: list[Spot] = field(default_factory=list)
    # The words to write as they are, in French.
    quote: str = ""


@dataclass(frozen=True)
class Rule:
    """check gives the faults, or None when the rule does not concern this invoice."""

    code: str
    title: str
    check: Callable[[Invoice], Iterable[Fault] | None]


RULES: list[Rule] = []

Check = Callable[[Invoice], Iterable[Fault] | None]


def rule(code: str, title: str) -> Callable[[Check], Check]:
    def keep(check: Check) -> Check:
        RULES.append(Rule(code, title, check))
        return check

    return keep


def is_french(party: Party) -> bool:
    return party.country.text.upper() == "FR"


# What must be there.


def _required(
    code: str, name: str, why: str, fix: str, find: Callable[[Invoice], Spot]
) -> None:
    def check(invoice: Invoice) -> Iterator[Fault]:
        spot = find(invoice)
        if not spot:
            yield Fault(code, "error", f"Missing: {name}", why, fix, [spot])

    RULES.append(Rule(code, f"Present: {name}", check))


_required(
    "BR-01",
    "the profile of the file",
    "The file does not say which standard it follows. Software does not know how to read it.",
    "The invoicing tool must declare the profile, for example “urn:cen.eu:en16931:2017”.",
    lambda invoice: invoice.profile,
)
_required(
    "BR-02",
    "the invoice number",
    "Without a number, the invoice can be neither followed nor put in the accounts.",
    "Give it a unique number, that follows the one of the previous invoice.",
    lambda invoice: invoice.number,
)
_required(
    "BR-03",
    "the invoice date",
    "Without a date, neither the due date nor the VAT period can be known.",
    "Add the date when the invoice is issued.",
    lambda invoice: invoice.issued,
)
_required(
    "BR-04",
    "the type of document",
    "Nothing says whether this is an invoice or a credit note.",
    "Write 380 for an invoice, 381 for a credit note, 386 for an advance payment invoice.",
    lambda invoice: invoice.kind,
)
_required(
    "BR-05",
    "the currency",
    "The amounts have no currency.",
    "Write the currency of the invoice: EUR for the euro.",
    lambda invoice: invoice.currency,
)
_required(
    "BR-06",
    "the name of the seller",
    "The machine does not know who sends the invoice.",
    "Use the registered name of the company. A sole trader in France writes their name with “EI” (entrepreneur individuel).",
    lambda invoice: invoice.seller.name,
)
_required(
    "BR-07",
    "the name of the customer",
    "The machine does not know who must pay.",
    "Use the registered name of the customer, in their record.",
    lambda invoice: invoice.buyer.name,
)
_required(
    "BR-09",
    "the country of the seller",
    "The country decides the VAT rules. Writing it in the address is not enough.",
    "Give the country by its code of two letters: FR for France.",
    lambda invoice: invoice.seller.country,
)


@rule("BR-11", "Present: the country of the customer")
def buyer_country(invoice: Invoice) -> Iterator[Fault] | None:
    if invoice.level == "MINIMUM":
        return None
    return _buyer_country(invoice)


def _buyer_country(invoice: Invoice) -> Iterator[Fault]:
    if not invoice.buyer.country:
        yield Fault(
            "BR-11",
            "error",
            "Missing: the country of the customer",
            "The country of the customer decides which VAT applies. Writing it in the address is not enough.",
            "In the record of the customer, choose the country: the file must hold its code, FR for France.",
            [invoice.buyer.country],
        )


@rule("BR-16", "Present: at least one line")
def one_line(invoice: Invoice) -> Iterable[Fault] | None:
    if not invoice.has_lines:
        return None
    if invoice.lines:
        return []
    return [
        Fault(
            "BR-16",
            "error",
            "The invoice has no line",
            "The file gives totals, without saying what is sold.",
            "Each product or service must have its line in the file, not only on the PDF.",
        )
    ]


_LINE_FIELDS: list[tuple[str, str, Callable[..., Spot], str]] = [
    ("BR-21", "number", lambda line: line.id, "Number the lines: 1, 2, 3."),
    ("BR-22", "quantity", lambda line: line.quantity, "Write 1 for a fixed price."),
    (
        "BR-23",
        "unit",
        lambda line: line.unit,
        "Choose a unit: C62 for a piece, HUR for an hour, DAY for a day.",
    ),
    (
        "BR-24",
        "amount",
        lambda line: line.net,
        "Add the amount of the line, before VAT.",
    ),
    (
        "BR-25",
        "name",
        lambda line: line.name,
        "Name the product or the service.",
    ),
    ("BR-26", "price", lambda line: line.price, "Add the unit price, before VAT."),
    (
        "BR-CO-04",
        "VAT category",
        lambda line: line.category,
        "Write S for a French VAT of 20, 10, 5.5 or 2.1%, E if you are exempt.",
    ),
]


def _line_rule(code: str, name: str, find: Callable[..., Spot], fix: str) -> None:
    def check(invoice: Invoice) -> Iterable[Fault] | None:
        if not invoice.lines:
            return None
        missing = [
            (line, find(line)) for line in invoice.lines[:10_000] if not find(line)
        ]
        return [
            Fault(
                code,
                "error",
                f"{line.label.capitalize()}: no {name}",
                f"{line.label.capitalize()} of the file has no {name}, even if the PDF shows one.",
                fix,
                [spot],
            )
            for line, spot in missing
        ]

    RULES.append(Rule(code, f"Each line: {name}", check))


for _entry in _LINE_FIELDS:
    _line_rule(*_entry)


@rule("BR-27", "No negative unit price")
def negative_price(invoice: Invoice) -> Iterable[Fault] | None:
    if not invoice.lines:
        return None
    return [
        Fault(
            "BR-27",
            "error",
            f"{line.label.capitalize()}: negative price",
            f"The unit price is {amount(line.price.number)}. The standard does not allow it.",
            "For a discount, keep a positive price and use an allowance or a negative quantity.",
            [line.price],
        )
        for line in invoice.lines
        if line.price.number is not None and line.price.number < 0
    ]


# What is written must be readable.


@rule("RV-NUMBER", "The amounts are numbers")
def readable_amounts(invoice: Invoice) -> Iterator[Fault]:
    spots = invoice.totals.all()
    for line in invoice.lines:
        spots += [line.quantity, line.price, line.net, line.rate]
    for one in invoice.vat:
        spots += [one.base, one.amount, one.rate]
    spots += [one.amount for one in invoice.reductions]
    for spot in spots:
        if spot and spot.number is None:
            yield Fault(
                "RV-NUMBER",
                "error",
                f"{_name(spot)}: this is not a number",
                f"The file holds “{spot.text[:40]}”. A machine expects a number with a point: 1234.56.",
                "The tool wrote the amount as for a person. Remove the spaces and the € sign, and use a point for the decimals.",
                [spot],
            )


@rule("RV-DATE", "The dates exist")
def readable_dates(invoice: Invoice) -> Iterator[Fault]:
    expected = "20270131" if invoice.syntax == "CII" else "2027-01-31"
    for spot in (invoice.issued, invoice.due):
        if spot and spot.day is None:
            yield Fault(
                "RV-DATE",
                "error",
                f"{_name(spot)}: unreadable date",
                f"The file holds “{spot.text[:40]}”, which is not a date in this format.",
                f"For 31 January 2027, write {expected}.",
                [spot],
            )


_DECIMALS = {
    "BT-106": "BR-DEC-09",
    "BT-107": "BR-DEC-10",
    "BT-108": "BR-DEC-11",
    "BT-109": "BR-DEC-12",
    "BT-110": "BR-DEC-13",
    "BT-112": "BR-DEC-14",
    "BT-113": "BR-DEC-16",
    "BT-114": "BR-DEC-17",
    "BT-115": "BR-DEC-18",
    "BT-116": "BR-DEC-19",
    "BT-117": "BR-DEC-20",
    "BT-131": "BR-DEC-23",
}


@rule("BR-DEC", "At most two decimals for the amounts")
def decimals(invoice: Invoice) -> Iterator[Fault]:
    spots = invoice.totals.all() + [line.net for line in invoice.lines]
    for one in invoice.vat:
        spots += [one.base, one.amount]
    for spot in spots:
        if spot.number is not None and len(spot.text.partition(".")[2]) > 2:
            yield Fault(
                _DECIMALS[spot.term],
                "error",
                f"{_name(spot)}: too many decimals",
                f"The file holds {spot.text}. An amount stops at the cent.",
                f"Round before writing: {rounded(spot.number)}. Only the unit prices may have more decimals.",
                [spot],
            )


# The sums.


def _name(spot: Spot) -> str:
    name = NAMES.get(spot.term, spot.term)
    return f"{name} ({spot.of})" if spot.of else name


def _value(spot: Spot) -> Decimal:
    return spot.number if spot.number is not None else ZERO


def _sum(
    code: str,
    title: str,
    parts: list[tuple[str, Spot]],
    total: Spot,
    fix: str,
) -> list[Fault]:
    """The parts, each with its sign, must make the total."""
    present = [(sign, spot) for sign, spot in parts if spot.number is not None]
    expected = rounded(
        sum(
            (_value(spot) if sign == "+" else -_value(spot) for sign, spot in present),
            ZERO,
        )
    )
    told_total = _value(total)
    if told_total == expected:
        return []
    told = " ".join(
        f"{'' if index == 0 and sign == '+' else sign.replace('-', '−') + ' '}"
        f"{amount(_value(spot))} ({small(spot.term)})"
        for index, (sign, spot) in enumerate(present)
    )
    return [
        Fault(
            code,
            "error",
            title,
            f"{told} = {amount(expected)}. The file says {amount(told_total)}: "
            f"the gap is {amount(abs(told_total - expected))}.",
            fix,
            [total, *(spot for _, spot in present)],
        )
    ]


@rule("BR-CO-10", "Sum of the lines")
def sum_of_lines(invoice: Invoice) -> Iterable[Fault] | None:
    total = invoice.totals.lines
    if not invoice.lines:
        return None
    if not total:
        return [
            Fault(
                "BR-12",
                "error",
                "Missing: the sum of the lines",
                "The file does not give the total of the lines before allowances.",
                "Add the sum of the amounts of the lines, before VAT.",
                [total],
            )
        ]
    if total.number is None:
        return None
    nets = [line.net for line in invoice.lines]
    expected = rounded(sum((_value(net) for net in nets), ZERO))
    if expected == total.number:
        return []
    return [
        Fault(
            "BR-CO-10",
            "error",
            "The sum of the lines is wrong",
            f"The lines ({len(nets)}) make {amount(expected)}. The file says "
            f"{amount(total.number)}: the gap is {amount(abs(total.number - expected))}.",
            "Add the amounts of the lines once they are rounded. The tool probably adds them before it rounds them, or a line is missing.",
            [total, *nets[:MAX_FAULTS]],
        )
    ]


def _reductions(invoice: Invoice, charge: bool) -> Iterable[Fault] | None:
    total = invoice.totals.charges if charge else invoice.totals.allowances
    every = [one.amount for one in invoice.reductions if one.is_charge == charge]
    if not every and not total:
        return None
    if total and total.number is None:
        return None
    expected = rounded(sum((_value(one) for one in every), ZERO))
    if _value(total) == expected:
        return []
    word, code = ("charges", "BR-CO-12") if charge else ("allowances", "BR-CO-11")
    return [
        Fault(
            code,
            "error",
            f"The total of the {word} is wrong",
            f"The {word} of the document make {amount(expected)}. The file says {amount(_value(total))}.",
            f"The total of the {word} must count the ones of the document, not the ones of the lines.",
            [total, *every[:MAX_FAULTS]],
        )
    ]


@rule("BR-CO-11", "Total of the allowances")
def allowances(invoice: Invoice) -> Iterable[Fault] | None:
    return _reductions(invoice, False)


@rule("BR-CO-12", "Total of the charges")
def charges(invoice: Invoice) -> Iterable[Fault] | None:
    return _reductions(invoice, True)


def _missing_total(code: str, spot: Spot) -> list[Fault]:
    name = small(spot.term)
    return [
        Fault(
            code,
            "error",
            f"Missing: {name}",
            f"The field “{name}” is not in the file. Seeing it on the PDF is not enough.",
            "The tool must write this total in the XML, even when it is equal to another one.",
            [spot],
        )
    ]


@rule("BR-CO-13", "Total before VAT")
def total_without_vat(invoice: Invoice) -> Iterable[Fault] | None:
    totals = invoice.totals
    if not totals.net:
        return _missing_total("BR-13", totals.net)
    if totals.net.number is None or totals.lines.number is None:
        return None
    parts = [("+", totals.lines), ("-", totals.allowances), ("+", totals.charges)]
    return _sum(
        "BR-CO-13",
        "The total before VAT is wrong",
        parts,
        totals.net,
        "Start from the sum of the lines, take off the allowances and add the charges of the document. A discount already counted in a line is not counted twice.",
    )


@rule("BR-CO-14", "Total VAT")
def total_vat(invoice: Invoice) -> Iterable[Fault] | None:
    total = invoice.totals.vat
    if not invoice.vat or total.number is None:
        return None
    expected = rounded(sum((_value(one.amount) for one in invoice.vat), ZERO))
    if expected == total.number:
        return []
    return [
        Fault(
            "BR-CO-14",
            "error",
            "The total VAT is wrong",
            f"The VAT amounts of the rates make {amount(expected)}. The file says {amount(total.number)}.",
            "Compute the VAT once for each rate, round it, then add. Do not add it line by line.",
            [total, *(one.amount for one in invoice.vat[:MAX_FAULTS])],
        )
    ]


@rule("BR-CO-15", "Total with VAT")
def total_with_vat(invoice: Invoice) -> Iterable[Fault] | None:
    totals = invoice.totals
    if not totals.gross:
        return _missing_total("BR-14", totals.gross)
    if totals.gross.number is None or totals.net.number is None:
        return None
    return _sum(
        "BR-CO-15",
        "The total with VAT is wrong",
        [("+", totals.net), ("+", totals.vat)],
        totals.gross,
        "Compute this total last, from the total before VAT and the VAT, both already rounded.",
    )


@rule("BR-CO-16", "Amount due")
def amount_due(invoice: Invoice) -> Iterable[Fault] | None:
    totals = invoice.totals
    if not totals.payable:
        return _missing_total("BR-15", totals.payable)
    if totals.payable.number is None or totals.gross.number is None:
        return None
    return _sum(
        "BR-CO-16",
        "The amount due is wrong",
        [("+", totals.gross), ("-", totals.paid), ("+", totals.rounding)],
        totals.payable,
        "An advance already paid must be in the field “already paid”, not only in a line of text.",
    )


@rule("RV-LINE", "Quantity × price = amount of the line")
def line_amounts(invoice: Invoice) -> Iterable[Fault] | None:
    if not invoice.lines:
        return None
    return _line_amounts(invoice)


def _line_amounts(invoice: Invoice) -> Iterator[Fault]:
    for line in invoice.lines:
        quantity, price, net = line.quantity.number, line.price.number, line.net.number
        if quantity is None or price is None or net is None:
            continue
        base = line.price_base.number or Decimal(1)
        if base <= 0:
            continue
        extra = sum(
            (
                _value(one.amount) * (1 if one.is_charge else -1)
                for one in line.reductions
            ),
            ZERO,
        )
        expected = rounded(quantity * price / base + extra)
        if abs(expected - net) > CENT:
            of = f" ÷ {plain(base)}" if base != 1 else ""
            more = f" {'+' if extra > 0 else '−'} {amount(abs(extra))}" if extra else ""
            yield Fault(
                "RV-LINE",
                "warning",
                f"{line.label.capitalize()}: the amount does not follow the price",
                f"{plain(quantity)} × {amount(price)}{of}{more} = {amount(expected)}. The file says {amount(net)}.",
                "Write the discount of the line in its field, or give the price after discount.",
                [line.net, line.quantity, line.price],
            )


# The VAT.


def _rate(rate: Spot) -> str:
    return f"{plain(rate.number)}%" if rate.number is not None else "no rate"


@rule("BR-CO-18", "Present: the VAT breakdown")
def vat_details(invoice: Invoice) -> Iterable[Fault] | None:
    if invoice.level == "MINIMUM":
        return None
    if invoice.vat:
        return []
    return [
        Fault(
            "BR-CO-18",
            "error",
            "Missing: the VAT breakdown",
            "The file does not give the base and the VAT amount of each rate.",
            "Even without VAT, there must be a breakdown: the base, the category E and the reason of the exemption.",
        )
    ]


_VAT_FIELDS: list[tuple[str, str, Callable[[Vat], Spot]]] = [
    ("BR-45", "the base", lambda one: one.base),
    ("BR-46", "the amount", lambda one: one.amount),
    ("BR-47", "the category", lambda one: one.category),
    ("BR-48", "the rate", lambda one: one.rate),
]


@rule("BR-45", "Each part of the VAT breakdown is complete")
def vat_fields(invoice: Invoice) -> Iterable[Fault] | None:
    if not invoice.vat:
        return None
    return (
        Fault(
            code,
            "error",
            f"VAT breakdown: {name} is missing",
            f"A part of the VAT breakdown does not have {name}.",
            "Each part must give the category, the rate, the base and the amount, even when it is zero.",
            [find(one)],
        )
        for one in invoice.vat
        for code, name, find in _VAT_FIELDS
        # Out of the scope of the VAT, there is no rate.
        if not find(one) and not (code == "BR-48" and one.category.text == "O")
    )


@rule("BR-47", "Each tax has its name")
def tax_names(invoice: Invoice) -> Iterable[Fault] | None:
    if not invoice.vat and not invoice.lines:
        return None
    every = [("BR-CO-04", line.category, line.tax) for line in invoice.lines]
    every += [("BR-47", one.category, one.tax) for one in invoice.vat]
    return (
        Fault(
            code,
            "error",
            "A tax has no name" if not tax else "A tax is not VAT",
            f"Beside the category {category.text[:10]}, the file must name the tax. "
            + (f"It holds “{tax.text[:20]}”." if tax else "It holds nothing."),
            "The tool must write VAT.",
            [tax],
        )
        for code, category, tax in every
        if category and tax.text.upper() != "VAT"
    )


@rule("BR-CL-17", "The VAT categories exist")
def vat_categories(invoice: Invoice) -> Iterable[Fault] | None:
    if not invoice.vat and not invoice.lines:
        return None
    every = [line.category for line in invoice.lines]
    every += [one.category for one in invoice.vat]
    every += [one.category for one in invoice.reductions]
    return (
        Fault(
            "BR-CL-17",
            "error",
            "An unknown VAT category",
            f"The file holds “{spot.text[:20]}”, which is not a code of the standard.",
            "The most common codes are S (with VAT), E (exempt), AE (reverse charge) and O (out of scope).",
            [spot],
        )
        for spot in every
        # B is the split payment, that only Italy uses.
        if spot and spot.text not in (*CATEGORIES, "B")
    )


@rule("BR-CO-17", "Base × rate = VAT, for each rate")
def vat_amounts(invoice: Invoice) -> Iterable[Fault] | None:
    if not invoice.vat:
        return None
    return _vat_amounts(invoice)


def _vat_amounts(invoice: Invoice) -> Iterator[Fault]:
    for one in invoice.vat:
        base, rate, tax = one.base.number, one.rate.number, one.amount.number
        if one.category.text == "O":
            rate = ZERO
        if base is None or tax is None or rate is None:
            continue
        expected = rounded(base * rate / 100)
        gap = abs(expected - tax)
        if not gap:
            continue
        # The checks published with the standard let less than one unit pass.
        yield Fault(
            "BR-CO-17",
            "error" if gap >= 1 else "warning",
            f"The VAT at {_rate(one.rate)} is wrong"
            if gap >= 1
            else f"The VAT at {_rate(one.rate)} has a rounding gap",
            f"{amount(base)} × {_rate(one.rate)} = {amount(expected)}. The file says {amount(tax)}.",
            "Compute the VAT on the total base of the rate, then round once.",
            [one.amount, one.base, one.rate],
        )


@rule("BR-S-08", "VAT base = lines with the same rate")
def vat_bases(invoice: Invoice) -> Iterable[Fault] | None:
    if not invoice.vat or not invoice.lines:
        return None
    return _vat_bases(invoice)


Key = tuple[str, Decimal]


def _vat_bases(invoice: Invoice) -> Iterator[Fault]:
    def key_of(category: Spot, rate: Spot) -> Key:
        """There is one rate out of the scope of the VAT: none."""
        return category.text, ZERO if category.text == "O" else _value(rate)

    if not all(
        one.category and (one.rate or one.category.text == "O") for one in invoice.vat
    ):
        # Already told: nothing sure can be added.
        return
    sums: dict[Key, Decimal] = {}
    for line in invoice.lines:
        if not line.category:
            continue
        key = key_of(line.category, line.rate)
        sums[key] = sums.get(key, ZERO) + _value(line.net)
    for one in invoice.reductions:
        key = key_of(one.category, one.rate)
        sums[key] = sums.get(key, ZERO) + _value(one.amount) * (
            1 if one.is_charge else -1
        )
    told: dict[Key, Vat] = {}
    for vat in invoice.vat:
        told.setdefault(key_of(vat.category, vat.rate), vat)
    for key, vat in told.items():
        expected = rounded(sums.pop(key, ZERO))
        base = vat.base.number
        if base is None or base == expected:
            continue
        yield Fault(
            vat_code(key[0], "08"),
            "error" if abs(base - expected) >= 1 else "warning",
            f"The VAT base at {_rate(vat.rate)} does not follow the lines",
            f"The lines, allowances and charges at {_rate(vat.rate)} make {amount(expected)}. "
            f"The VAT breakdown says {amount(base)}.",
            "Each line, allowance or charge must have the same rate as the part of the breakdown that counts it.",
            [vat.base, *(line.net for line in invoice.lines[:MAX_FAULTS])],
        )
    for (category, rate), total in sums.items():
        name = CATEGORIES.get(category, "unknown category")
        lines = [
            line
            for line in invoice.lines
            if key_of(line.category, line.rate) == (category, rate)
        ]
        known = any(one.category.text == category for one in invoice.vat)
        yield Fault(
            "RV-RATE" if known else vat_code(category, "01"),
            "error",
            f"The VAT breakdown forgets the rate of {plain(rate)}%",
            f"Lines, allowances or charges ({name}, {plain(rate)}%) make {amount(rounded(total))}, "
            "but the VAT breakdown does not have this rate.",
            "Add this rate to the VAT breakdown, or correct the rate of these lines.",
            [line.rate for line in lines[:MAX_FAULTS]],
        )


@rule("BR-S-05", "The rate follows the VAT category")
def vat_rates(invoice: Invoice) -> Iterable[Fault] | None:
    if not invoice.vat and not invoice.lines:
        return None
    return _vat_rates(invoice)


def _vat_rates(invoice: Invoice) -> Iterator[Fault]:
    for line in invoice.lines:
        category, rate = line.category.text, line.rate.number
        if category == "S" and not rate:
            yield Fault(
                "BR-S-05",
                "error",
                f"{line.label.capitalize()}: standard rate without a rate",
                "The category S means “with VAT”, but the rate is zero or absent.",
                "Write the rate, or the category E with a reason if you charge no VAT.",
                [line.rate, line.category],
            )
        elif category in ("Z", "E", "AE", "K", "G") and rate:
            yield Fault(
                vat_code(category, "05"),
                "error",
                f"{line.label.capitalize()}: a rate for a sale without VAT",
                f"The category {category} ({CATEGORIES[category]}) needs a rate of 0, not {plain(rate)}%.",
                "Set the rate to 0, or the category to S if VAT is due.",
                [line.rate, line.category],
            )


@rule("BR-E-10", "Reason of a sale without VAT")
def exemption_reasons(invoice: Invoice) -> Iterable[Fault] | None:
    without = [
        one for one in invoice.vat if one.category.text in ("E", "AE", "K", "G", "O")
    ]
    if not without:
        return None
    return [
        Fault(
            vat_code(one.category.text, "10"),
            "error",
            "Sale without VAT: the reason is missing",
            f"The VAT is 0 (category {one.category.text}, {CATEGORIES[one.category.text]}) and the file does not say why.",
            "Write the reason in its field, not only at the bottom of the PDF. This is the text of the French small business exemption (franchise en base).",
            [one.reason, one.category],
            "TVA non applicable, article 293 B du CGI",
        )
        for one in without
        if not one.reason and not one.reason_code
    ]


@rule("BR-S-02", "VAT number of who charges VAT")
def seller_vat_id(invoice: Invoice) -> Iterable[Fault] | None:
    if not any(line.category.text == "S" for line in invoice.lines):
        return None
    if invoice.seller.vat_id or invoice.seller.tax_id:
        return []
    return [
        Fault(
            "BR-S-02",
            "error",
            "VAT charged without a VAT number",
            "The invoice charges VAT, but does not hold the VAT number of the seller.",
            "Add your VAT number in the settings of the company. With the French small business exemption (franchise en base), charge no VAT.",
            [invoice.seller.vat_id],
        )
    ]


# Who, and where the money goes.


def _digits_only(text: str) -> str:
    return re.sub(r"[\s.]", "", text)


def luhn(digits: str) -> bool:
    """The key of a SIREN and of a SIRET."""
    total = 0
    for index, digit in enumerate(reversed(digits)):
        value = int(digit) * (2 if index % 2 else 1)
        total += value - 9 if value > 9 else value
    return total % 10 == 0


# Its offices have numbers of their own, that do not follow the key.
LA_POSTE = "356000000"


def is_siren(text: str) -> bool:
    return bool(re.fullmatch(r"\d{9}", text, re.ASCII)) and luhn(text)


@rule("BR-CO-26", "An identifier of the seller")
def seller_identifier(invoice: Invoice) -> list[Fault]:
    seller = invoice.seller
    if seller.legal_id or seller.vat_id or seller.other_id:
        return []
    return [
        Fault(
            "BR-CO-26",
            "error",
            "Nothing identifies the seller",
            "The file has neither a SIREN, the number of a French company, nor a VAT number. A name is not enough for a machine.",
            "Add your SIREN in the settings of the company.",
            [seller.legal_id],
        )
    ]


@rule("RV-SIREN", "The SIREN numbers may exist")
def sirens(invoice: Invoice) -> Iterable[Fault] | None:
    parties = [one for one in (invoice.seller, invoice.buyer) if is_french(one)]
    return [fault for party in parties for fault in _siren(party)] if parties else None


def _siren(party: Party) -> Iterator[Fault]:
    spot = party.legal_id
    digits = _digits_only(spot.text)
    who = "seller" if party.name.term == "BT-27" else "customer"
    if not spot:
        yield Fault(
            "RV-SIREN",
            "warning",
            f"Missing: the SIREN of the {who}",
            "Between French companies, the SIREN (the company number of 9 digits) of the seller is mandatory, and the one of the customer becomes so with electronic invoices. It also serves to find the recipient.",
            "Complete the record with the 9 digits of the SIREN. Ignore this remark if the customer is a private person.",
            [spot],
        )
    elif re.fullmatch(r"\d{14}", digits, re.ASCII) and spot.scheme != "0009":
        yield Fault(
            "RV-SIREN",
            "error" if spot.scheme == "0002" else "warning",
            f"A SIRET instead of the SIREN of the {who}",
            f"“{spot.text}” has 14 digits: it is a SIRET, the number of one site. The legal identifier must be the SIREN, the number of the company.",
            f"Keep the first 9 digits: {digits[:9]}.",
            [spot],
        )
    elif re.fullmatch(r"\d{9}", digits, re.ASCII) and not luhn(digits):
        yield Fault(
            "RV-SIREN",
            "error",
            f"The SIREN of the {who} is wrong",
            f"“{spot.text}” is the number of no company: its last digit, which is a check, does not match the others.",
            "A digit was probably copied wrong. Check the number with the company.",
            [spot],
        )
    elif not re.fullmatch(r"\d{9}|\d{14}", digits, re.ASCII):
        yield Fault(
            "RV-SIREN",
            "warning",
            f"The SIREN of the {who} does not have 9 digits",
            f"The file holds “{spot.text[:40]}”.",
            "Write the 9 digits of the SIREN, without any other text.",
            [spot],
        )


@rule("BR-CO-09", "The VAT numbers")
def vat_ids(invoice: Invoice) -> Iterable[Fault] | None:
    parties = [one for one in (invoice.seller, invoice.buyer) if one.vat_id]
    return [fault for party in parties for fault in _vat_id(party)] if parties else None


def _vat_id(party: Party) -> Iterator[Fault]:
    spot = party.vat_id
    text = _digits_only(spot.text).upper()
    who = "seller" if party.name.term == "BT-27" else "customer"
    if not re.match(r"[A-Z]{2}|1A", text):
        yield Fault(
            "BR-CO-09",
            "error",
            f"The VAT number of the {who} has no country",
            f"“{spot.text[:40]}” must start with the two letters of the country.",
            "Write FR, the key of two characters, then the SIREN.",
            [spot],
        )
        return
    french = re.fullmatch(r"FR(\d{2})(\d{9})", text, re.ASCII)
    if not french:
        return
    key, siren = french.groups()
    if int(key) != (12 + 3 * (int(siren) % 97)) % 97:
        right = (12 + 3 * (int(siren) % 97)) % 97
        yield Fault(
            "RV-VAT",
            "error",
            f"The VAT number of the {who} is wrong",
            f"In “{spot.text}”, the key {key} does not match the SIREN {siren}.",
            f"For this SIREN, the computed number is FR{right:02d}{siren}. First check which of the two is right.",
            [spot],
        )
    legal = _digits_only(party.legal_id.text)[:9]
    if is_siren(legal) and legal != siren:
        yield Fault(
            "RV-VAT",
            "error",
            f"Two companies for one {who}",
            f"The VAT number holds the SIREN {siren}, but the invoice gives the SIREN {legal}.",
            "One of the two probably comes from another record. Copy both from a document of the company.",
            [spot, party.legal_id],
        )


@rule("RV-ADDRESS", "The electronic addresses for invoices")
def addresses(invoice: Invoice) -> Iterable[Fault] | None:
    if not (is_french(invoice.seller) and is_french(invoice.buyer)):
        return None
    return _addresses(invoice)


def _addresses(invoice: Invoice) -> Iterator[Fault]:
    for party, who in ((invoice.seller, "seller"), (invoice.buyer, "customer")):
        spot = party.address
        if not spot:
            yield Fault(
                "RV-ADDRESS",
                "warning",
                f"Missing: the electronic address of the {who}",
                "It says to which platform the invoice goes. Your platform may add it when it sends.",
                "In France, it is most often the SIREN, with the code 0225. Ask the customer which one they chose.",
                [spot],
            )
        elif not spot.scheme:
            yield Fault(
                "BR-62" if spot.term == "BT-34" else "BR-63",
                "error",
                f"The electronic address of the {who} has no type",
                f"“{spot.text[:60]}”: nothing says whether this is a SIREN, an email or something else.",
                "Add the attribute schemeID: 0225 for a French invoicing address.",
                [spot],
            )
        elif spot.scheme == "0225" and re.fullmatch(r"\d{14}", spot.text, re.ASCII):
            yield Fault(
                "RV-ADDRESS",
                "warning",
                f"A SIRET is the electronic address of the {who}",
                f"“{spot.text}” has 14 digits: it is a SIRET, the number of one site. If the company only declared its SIREN, the invoice will not arrive.",
                f"Unless the company asked otherwise, try {spot.text[:9]}, the 9 digits of the SIREN.",
                [spot],
            )


IBAN_LENGTHS = {
    **{"FR": 27, "MC": 27, "BE": 16, "DE": 22, "ES": 24, "IT": 27, "LU": 20, "PT": 25},
    **{"NL": 18, "IE": 22, "AT": 20, "CH": 21, "GB": 22, "LT": 20, "PL": 28},
}


def is_iban(text: str) -> bool:
    """Whether the length and the key are right."""
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", text, re.ASCII):
        return False
    if len(text) != IBAN_LENGTHS.get(text[:2], len(text)):
        return False
    moved = text[4:] + text[:4]
    return int("".join(str(int(one, 36)) for one in moved)) % 97 == 1


@rule("RV-IBAN", "The key of the IBAN")
def ibans(invoice: Invoice) -> Iterable[Fault] | None:
    if not invoice.accounts:
        return None
    return [
        Fault(
            "RV-IBAN",
            "error",
            "The IBAN is wrong",
            f"“{spot.text}” does not pass the check of its key: a bank will refuse it.",
            "Copy the IBAN again from a bank statement.",
            [spot],
        )
        for spot in invoice.accounts
        if re.match(r"[A-Za-z]{2}\d{2}", spot.text)
        and not is_iban(_digits_only(spot.text).upper())
    ]


@rule("BR-61", "An account for a transfer")
def transfer_account(invoice: Invoice) -> Iterable[Fault] | None:
    transfers = [spot for spot in invoice.means if spot.text in ("30", "58")]
    if not transfers:
        return None
    if invoice.accounts:
        return []
    return [
        Fault(
            "BR-61",
            "error",
            "Transfer requested, without an account",
            "The file says that the invoice is paid by transfer, but gives no IBAN.",
            "Add the IBAN in the payment settings. A picture of the bank details on the PDF is not enough.",
            transfers[:1],
        )
    ]


@rule("RV-DUE", "A due date")
def due_date(invoice: Invoice) -> Iterable[Fault] | None:
    payable = invoice.totals.payable.number
    if payable is None or payable <= 0 or invoice.level == "MINIMUM":
        return None
    if invoice.due:
        if (
            invoice.due.day
            and invoice.issued.day
            and invoice.due.day < invoice.issued.day
        ):
            return [
                Fault(
                    "RV-DUE",
                    "warning",
                    "The due date is before the invoice",
                    "The invoice had to be paid before it was issued.",
                    "Check both dates. For an invoice already settled, fill in “already paid” instead.",
                    [invoice.due, invoice.issued],
                )
            ]
        return []
    return [
        Fault(
            "RV-DUE",
            "warning",
            "Missing: the due date",
            "Something is left to pay, without a limit date in the file. In France, the due date is mandatory."
            + (" The payment terms are free text." if invoice.terms else ""),
            "Add the due date in its field, even for a payment on receipt.",
            [invoice.due],
        )
    ]


@rule("RV-PROFILE", "A profile accepted in France")
def french_profile(invoice: Invoice) -> Iterable[Fault] | None:
    if not is_french(invoice.seller) or not invoice.profile:
        return None
    if invoice.level not in ("MINIMUM", "BASIC WL", "BASIC"):
        return []
    return [
        Fault(
            "RV-PROFILE",
            "warning",
            f"The profile {invoice.level} says too little",
            f"The file declares the profile {invoice.level}. The association that publishes Factur-X only accepts in France the profiles EN 16931 and EXTENDED, and BASIC WL until 1 September 2027.",
            "In the tool, choose the profile EN 16931 (sometimes named COMFORT).",
            [invoice.profile],
        )
    ]


def check(invoice: Invoice) -> tuple[list[Fault], list[tuple[str, str, str]]]:
    """The faults, and what was checked: its code, its title and how it ended."""
    faults: list[Fault] = []
    done: list[tuple[str, str, str]] = []
    for one in RULES:
        result = one.check(invoice)
        if result is None:
            done.append((one.code, one.title, "skipped"))
            continue
        found = list(islice(result, MAX_FAULTS))
        done.append((one.code, one.title, "fault" if found else "passed"))
        faults += found
    return faults, done


_TITLES = {
    **{one.code: one.title for one in RULES},
    **{f"BR-{number}": "A total is absent" for number in range(12, 16)},
    **{
        f"BR-{number}": "A part of the VAT breakdown is incomplete"
        for number in range(45, 49)
    },
    **{f"BR-{number}": "An electronic address without a type" for number in (62, 63)},
    "RV-RATE": "A rate absent from the VAT breakdown",
    "RV-VAT": "A wrong VAT number",
    "RV-MENTION": "A mandatory mention not found",
    "RV-ATTACHED": "The name of the file attached to the PDF",
}
_SAME_RULE = {"01": "BR-CO-18", "05": "BR-S-05", "08": "BR-S-08", "10": "BR-E-10"}


def title_of(code: str) -> str:
    """What a code is about, for a logbook that only keeps the codes."""
    if code.startswith("RV-FACE-"):
        return f"{NAMES.get(code[8:], code[8:])}: PDF and XML differ"
    if code in _TITLES:
        return _TITLES[code]
    if code.startswith("BR-DEC-"):
        return _TITLES["BR-DEC"]
    return _TITLES.get(_SAME_RULE.get(code[-2:], ""), code)
