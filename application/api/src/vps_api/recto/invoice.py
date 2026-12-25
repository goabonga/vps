# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""One invoice, whatever the format of its XML: UN/CEFACT CII (the one of Factur-X) or UBL.

The names of the fields are the terms of the European standard EN 16931: BT-112 is the total
with VAT. A field that is missing keeps the place where it should be.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from vps_api.recto.xmltree import CREDIT_NOTE, INVOICE, RSM, Node, XmlError

NUMBER = re.compile(r"[+-]?\d{1,15}(\.\d{0,10})?|[+-]?\.\d{1,10}", re.ASCII)
# What is read of a text: the rest would only fill the answer.
MAX_VALUE = 300


@dataclass(frozen=True)
class Spot:
    """A field: its term, its text, and where it is, or should be."""

    term: str
    text: str
    path: str
    line: int
    scheme: str = ""
    of: str = ""

    def __bool__(self) -> bool:
        return bool(self.text)

    @property
    def number(self) -> Decimal | None:
        """Its amount, nothing when it is not one."""
        return Decimal(self.text) if NUMBER.fullmatch(self.text) else None

    @property
    def day(self) -> date | None:
        """Its date: 20270131 in CII, 2027-01-31 in UBL."""
        found = re.fullmatch(r"(\d{4})-?(\d{2})-?(\d{2})", self.text, re.ASCII)
        try:
            return date(*map(int, found.groups())) if found else None
        except ValueError:
            return None


class Place:
    """An element, and its path from the root. It may not exist."""

    def __init__(self, node: Node | None, path: str, line: int, of: str = "") -> None:
        self.node = node
        self.path = path
        self.line = line
        self.of = of

    def __bool__(self) -> bool:
        return self.node is not None

    def at(self, path: str) -> "Place":
        """The first element of this path. When there is none, where it should be."""
        node, line = self.node, self.line
        for step in path.split("/"):
            node = node.find(step) if node else None
            line = node.line if node else line
        return Place(node, f"{self.path}/{path}", line, self.of)

    def every(self, path: str) -> Iterator["Place"]:
        """Every element of this path. Only its last step is repeated."""
        parent, _, last = path.rpartition("/")
        place = self.at(parent) if parent else self
        if place.node:
            for number, node in enumerate(place.node.find_all(last), 1):
                yield Place(node, f"{place.path}/{last}[{number}]", node.line, self.of)

    def spot(self, term: str, path: str = "", scheme: str = "schemeID") -> Spot:
        place = self.at(path) if path else self
        node = place.node
        text = " ".join(node.text.split())[:MAX_VALUE] if node else ""
        name = node.attributes.get(scheme, "")[:MAX_VALUE] if node else ""
        return Spot(term, text, place.path, place.line, name, self.of)


@dataclass
class Party:
    name: Spot
    legal_id: Spot
    vat_id: Spot
    tax_id: Spot
    other_id: Spot
    address: Spot
    country: Spot
    has_postal_address: bool


@dataclass
class Reduction:
    """An allowance, or a charge."""

    is_charge: bool
    amount: Spot
    category: Spot
    rate: Spot


@dataclass
class Line:
    label: str
    id: Spot
    name: Spot
    quantity: Spot
    unit: Spot
    price: Spot
    price_base: Spot
    net: Spot
    category: Spot
    rate: Spot
    tax: Spot
    reductions: list[Reduction]


@dataclass
class Vat:
    base: Spot
    amount: Spot
    category: Spot
    rate: Spot
    tax: Spot
    reason: Spot
    reason_code: Spot


@dataclass
class Totals:
    lines: Spot
    allowances: Spot
    charges: Spot
    net: Spot
    vat: Spot
    gross: Spot
    paid: Spot
    rounding: Spot
    payable: Spot

    def all(self) -> list[Spot]:
        return list(vars(self).values())


@dataclass
class Invoice:
    syntax: str
    profile: Spot
    number: Spot
    issued: Spot
    kind: Spot
    currency: Spot
    due: Spot
    terms: Spot
    seller: Party
    buyer: Party
    totals: Totals
    accounts: list[Spot] = field(default_factory=list)
    means: list[Spot] = field(default_factory=list)
    notes: list[Spot] = field(default_factory=list)
    lines: list[Line] = field(default_factory=list)
    reductions: list[Reduction] = field(default_factory=list)
    vat: list[Vat] = field(default_factory=list)

    @property
    def level(self) -> str:
        """The profile of Factur-X, or "" when it is not one of them."""
        name = self.profile.text.lower()
        if "extended" in name:
            return "EXTENDED"
        if name.endswith("basicwl"):
            return "BASIC WL"
        if name.endswith("minimum"):
            return "MINIMUM"
        if name.endswith("basic"):
            return "BASIC"
        return "EN 16931" if name.startswith("urn:cen.eu:en16931:2017") else ""

    @property
    def has_lines(self) -> bool:
        """Whether its profile has lines."""
        return self.level not in ("MINIMUM", "BASIC WL")


def read_invoice(root: Node) -> Invoice:
    kind = (root.namespace, root.name)
    if kind == (RSM, "CrossIndustryInvoice"):
        return _cii(Place(root, "/rsm:CrossIndustryInvoice", root.line))
    if kind in ((INVOICE, "Invoice"), (CREDIT_NOTE, "CreditNote")):
        return _ubl(Place(root, f"/{root.name}", root.line), root.name)
    raise XmlError("not_an_invoice", root.line)


# UN/CEFACT Cross Industry Invoice.


def _cii_party(place: Place, seller: bool) -> Party:
    terms = (
        ("BT-27", "BT-30", "BT-31", "BT-32", "BT-29", "BT-34", "BT-40")
        if seller
        else ("BT-44", "BT-47", "BT-48", "", "BT-46", "BT-49", "BT-55")
    )
    ids = [
        one.spot("", "ram:ID") for one in place.every("ram:SpecifiedTaxRegistration")
    ]
    missing = place.spot("", "ram:SpecifiedTaxRegistration/ram:ID")

    def tax(term: str, scheme: str) -> Spot:
        found = next((one for one in ids if one.scheme == scheme), None)
        text = found.text if found else ""
        where = found or missing
        return Spot(term, text, where.path, where.line, scheme)

    other = place.spot(terms[4], "ram:ID")
    return Party(
        name=place.spot(terms[0], "ram:Name"),
        legal_id=place.spot(terms[1], "ram:SpecifiedLegalOrganization/ram:ID"),
        vat_id=tax(terms[2], "VA"),
        tax_id=tax(terms[3], "FC"),
        other_id=other or place.spot(terms[4], "ram:GlobalID"),
        address=place.spot(terms[5], "ram:URIUniversalCommunication/ram:URIID"),
        country=place.spot(terms[6], "ram:PostalTradeAddress/ram:CountryID"),
        has_postal_address=bool(place.at("ram:PostalTradeAddress")),
    )


def _cii_reductions(settlement: Place, tax: str, line: bool) -> list[Reduction]:
    reductions = []
    for one in settlement.every("ram:SpecifiedTradeAllowanceCharge"):
        is_charge = one.spot("", "ram:ChargeIndicator/udt:Indicator").text in (
            "true",
            "1",
        )
        terms = (
            ("BT-99", "BT-102", "BT-103") if is_charge else ("BT-92", "BT-95", "BT-96")
        )
        if line:
            terms = ("BT-141" if is_charge else "BT-136", "", "")
        reductions.append(
            Reduction(
                is_charge,
                one.spot(terms[0], "ram:ActualAmount"),
                one.spot(terms[1], f"{tax}/ram:CategoryCode"),
                one.spot(terms[2], f"{tax}/ram:RateApplicablePercent"),
            )
        )
    return reductions


def _cii_line(place: Place, number: int) -> Line:
    place.of = f"line {number}"
    settlement = place.at("ram:SpecifiedLineTradeSettlement")
    price = "ram:SpecifiedLineTradeAgreement/ram:NetPriceProductTradePrice"
    quantity = "ram:SpecifiedLineTradeDelivery/ram:BilledQuantity"
    sum_ = "ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount"
    billed = place.spot("BT-129", quantity)
    unit = place.spot("BT-130", quantity, "unitCode")
    return Line(
        label=place.of,
        id=place.spot("BT-126", "ram:AssociatedDocumentLineDocument/ram:LineID"),
        name=place.spot("BT-153", "ram:SpecifiedTradeProduct/ram:Name"),
        quantity=billed,
        unit=Spot(
            "BT-130", unit.scheme, f"{unit.path}/@unitCode", unit.line, "", place.of
        ),
        price=place.spot("BT-146", f"{price}/ram:ChargeAmount"),
        price_base=place.spot("BT-149", f"{price}/ram:BasisQuantity"),
        net=settlement.spot("BT-131", sum_),
        category=settlement.spot("BT-151", "ram:ApplicableTradeTax/ram:CategoryCode"),
        rate=settlement.spot(
            "BT-152", "ram:ApplicableTradeTax/ram:RateApplicablePercent"
        ),
        tax=settlement.spot("BT-151", "ram:ApplicableTradeTax/ram:TypeCode"),
        reductions=_cii_reductions(settlement, "ram:CategoryTradeTax", True),
    )


def _cii(root: Place) -> Invoice:
    document = root.at("rsm:ExchangedDocument")
    trade = root.at("rsm:SupplyChainTradeTransaction")
    agreement = trade.at("ram:ApplicableHeaderTradeAgreement")
    settlement = trade.at("ram:ApplicableHeaderTradeSettlement")
    sums = settlement.at("ram:SpecifiedTradeSettlementHeaderMonetarySummation")
    currency = settlement.spot("BT-5", "ram:InvoiceCurrencyCode")
    taxes = [
        one.spot("BT-110", scheme="currencyID")
        for one in sums.every("ram:TaxTotalAmount")
    ]
    # The other one, if any, is in the currency of the accounts (BT-111).
    tax = next((one for one in taxes if one.scheme == currency.text), None)
    means = list(settlement.every("ram:SpecifiedTradeSettlementPaymentMeans"))
    account = "ram:PayeePartyCreditorFinancialAccount"
    accounts = [
        one.spot("BT-84", f"{account}/ram:IBANID")
        or one.spot("BT-84", f"{account}/ram:ProprietaryID")
        for one in means
    ]
    guideline = "ram:GuidelineSpecifiedDocumentContextParameter/ram:ID"
    terms = settlement.at("ram:SpecifiedTradePaymentTerms")
    lines = trade.every("ram:IncludedSupplyChainTradeLineItem")
    return Invoice(
        syntax="CII",
        profile=root.at("rsm:ExchangedDocumentContext").spot("BT-24", guideline),
        number=document.spot("BT-1", "ram:ID"),
        issued=document.spot("BT-2", "ram:IssueDateTime/udt:DateTimeString", "format"),
        kind=document.spot("BT-3", "ram:TypeCode"),
        currency=currency,
        due=terms.spot("BT-9", "ram:DueDateDateTime/udt:DateTimeString", "format"),
        terms=terms.spot("BT-20", "ram:Description"),
        seller=_cii_party(agreement.at("ram:SellerTradeParty"), True),
        buyer=_cii_party(agreement.at("ram:BuyerTradeParty"), False),
        totals=Totals(
            lines=sums.spot("BT-106", "ram:LineTotalAmount"),
            allowances=sums.spot("BT-107", "ram:AllowanceTotalAmount"),
            charges=sums.spot("BT-108", "ram:ChargeTotalAmount"),
            net=sums.spot("BT-109", "ram:TaxBasisTotalAmount"),
            vat=tax or sums.spot("BT-110", "ram:TaxTotalAmount", "currencyID"),
            gross=sums.spot("BT-112", "ram:GrandTotalAmount"),
            paid=sums.spot("BT-113", "ram:TotalPrepaidAmount"),
            rounding=sums.spot("BT-114", "ram:RoundingAmount"),
            payable=sums.spot("BT-115", "ram:DuePayableAmount"),
        ),
        accounts=[one for one in accounts if one],
        means=[one.spot("BT-81", "ram:TypeCode") for one in means],
        notes=[
            one.spot("BT-22", "ram:Content")
            for one in document.every("ram:IncludedNote")
        ],
        lines=[_cii_line(line, number) for number, line in enumerate(lines, 1)],
        reductions=_cii_reductions(settlement, "ram:CategoryTradeTax", False),
        vat=[
            Vat(
                base=one.spot("BT-116", "ram:BasisAmount"),
                amount=one.spot("BT-117", "ram:CalculatedAmount"),
                category=one.spot("BT-118", "ram:CategoryCode"),
                rate=one.spot("BT-119", "ram:RateApplicablePercent"),
                tax=one.spot("BT-118", "ram:TypeCode"),
                reason=one.spot("BT-120", "ram:ExemptionReason"),
                reason_code=one.spot("BT-121", "ram:ExemptionReasonCode"),
            )
            for one in settlement.every("ram:ApplicableTradeTax")
        ],
    )


# OASIS Universal Business Language.


def _ubl_party(place: Place, seller: bool) -> Party:
    terms = (
        ("BT-27", "BT-30", "BT-31", "BT-32", "BT-29", "BT-34", "BT-40")
        if seller
        else ("BT-44", "BT-47", "BT-48", "", "BT-46", "BT-49", "BT-55")
    )
    vat = other = None
    for one in place.every("cac:PartyTaxScheme"):
        scheme = one.spot("", "cac:TaxScheme/cbc:ID").text.upper()
        if scheme == "VAT":
            vat = vat or one.spot(terms[2], "cbc:CompanyID")
        else:
            other = other or one.spot(terms[3], "cbc:CompanyID")
    missing = "cac:PartyTaxScheme/cbc:CompanyID"
    absent = place.spot("", missing)
    name = "cac:PartyLegalEntity/cbc:RegistrationName"
    return Party(
        name=place.spot(terms[0], name),
        legal_id=place.spot(terms[1], "cac:PartyLegalEntity/cbc:CompanyID"),
        vat_id=vat or Spot(terms[2], "", absent.path, absent.line),
        tax_id=other or Spot(terms[3], "", absent.path, absent.line),
        other_id=place.spot(terms[4], "cac:PartyIdentification/cbc:ID"),
        address=place.spot(terms[5], "cbc:EndpointID"),
        country=place.spot(
            terms[6], "cac:PostalAddress/cac:Country/cbc:IdentificationCode"
        ),
        has_postal_address=bool(place.at("cac:PostalAddress")),
    )


def _ubl_reductions(place: Place, line: bool) -> list[Reduction]:
    reductions = []
    for one in place.every("cac:AllowanceCharge"):
        is_charge = one.spot("", "cbc:ChargeIndicator").text in ("true", "1")
        terms = (
            ("BT-99", "BT-102", "BT-103") if is_charge else ("BT-92", "BT-95", "BT-96")
        )
        if line:
            terms = ("BT-141" if is_charge else "BT-136", "", "")
        reductions.append(
            Reduction(
                is_charge,
                one.spot(terms[0], "cbc:Amount"),
                one.spot(terms[1], "cac:TaxCategory/cbc:ID"),
                one.spot(terms[2], "cac:TaxCategory/cbc:Percent"),
            )
        )
    return reductions


def _ubl_line(place: Place, number: int, quantity: str) -> Line:
    place.of = f"line {number}"
    unit = place.spot("BT-130", quantity, "unitCode")
    return Line(
        label=place.of,
        id=place.spot("BT-126", "cbc:ID"),
        name=place.spot("BT-153", "cac:Item/cbc:Name"),
        quantity=place.spot("BT-129", quantity),
        unit=Spot(
            "BT-130", unit.scheme, f"{unit.path}/@unitCode", unit.line, "", place.of
        ),
        price=place.spot("BT-146", "cac:Price/cbc:PriceAmount"),
        price_base=place.spot("BT-149", "cac:Price/cbc:BaseQuantity"),
        net=place.spot("BT-131", "cbc:LineExtensionAmount"),
        category=place.spot("BT-151", "cac:Item/cac:ClassifiedTaxCategory/cbc:ID"),
        rate=place.spot("BT-152", "cac:Item/cac:ClassifiedTaxCategory/cbc:Percent"),
        tax=place.spot(
            "BT-151", "cac:Item/cac:ClassifiedTaxCategory/cac:TaxScheme/cbc:ID"
        ),
        reductions=_ubl_reductions(place, True),
    )


def _ubl(root: Place, name: str) -> Invoice:
    credit = name == "CreditNote"
    quantity = "cbc:CreditedQuantity" if credit else "cbc:InvoicedQuantity"
    sums = root.at("cac:LegalMonetaryTotal")
    currency = root.spot("BT-5", "cbc:DocumentCurrencyCode")
    taxes = list(root.every("cac:TaxTotal"))
    amounts = [one.spot("BT-110", "cbc:TaxAmount", "currencyID") for one in taxes]
    tax = next((one for one in amounts if one.scheme == currency.text), None)
    means = list(root.every("cac:PaymentMeans"))
    accounts = [one.spot("BT-84", "cac:PayeeFinancialAccount/cbc:ID") for one in means]
    due = root.spot("BT-9", "cbc:DueDate")
    if not due:
        due = root.spot("BT-9", "cac:PaymentMeans/cbc:PaymentDueDate") or due
    lines = root.every(f"cac:{name}Line")
    return Invoice(
        syntax="UBL",
        profile=root.spot("BT-24", "cbc:CustomizationID"),
        number=root.spot("BT-1", "cbc:ID"),
        issued=root.spot("BT-2", "cbc:IssueDate"),
        kind=root.spot("BT-3", f"cbc:{name}TypeCode"),
        currency=currency,
        due=due,
        terms=root.spot("BT-20", "cac:PaymentTerms/cbc:Note"),
        seller=_ubl_party(root.at("cac:AccountingSupplierParty/cac:Party"), True),
        buyer=_ubl_party(root.at("cac:AccountingCustomerParty/cac:Party"), False),
        totals=Totals(
            lines=sums.spot("BT-106", "cbc:LineExtensionAmount"),
            allowances=sums.spot("BT-107", "cbc:AllowanceTotalAmount"),
            charges=sums.spot("BT-108", "cbc:ChargeTotalAmount"),
            net=sums.spot("BT-109", "cbc:TaxExclusiveAmount"),
            vat=tax or root.spot("BT-110", "cac:TaxTotal/cbc:TaxAmount", "currencyID"),
            gross=sums.spot("BT-112", "cbc:TaxInclusiveAmount"),
            paid=sums.spot("BT-113", "cbc:PrepaidAmount"),
            rounding=sums.spot("BT-114", "cbc:PayableRoundingAmount"),
            payable=sums.spot("BT-115", "cbc:PayableAmount"),
        ),
        accounts=[one for one in accounts if one],
        means=[one.spot("BT-81", "cbc:PaymentMeansCode") for one in means],
        notes=[one.spot("BT-22") for one in root.every("cbc:Note")],
        lines=[
            _ubl_line(line, number, quantity) for number, line in enumerate(lines, 1)
        ],
        reductions=_ubl_reductions(root, False),
        vat=[
            Vat(
                base=one.spot("BT-116", "cbc:TaxableAmount"),
                amount=one.spot("BT-117", "cbc:TaxAmount"),
                category=one.spot("BT-118", "cac:TaxCategory/cbc:ID"),
                rate=one.spot("BT-119", "cac:TaxCategory/cbc:Percent"),
                tax=one.spot("BT-118", "cac:TaxCategory/cac:TaxScheme/cbc:ID"),
                reason=one.spot("BT-120", "cac:TaxCategory/cbc:TaxExemptionReason"),
                reason_code=one.spot(
                    "BT-121", "cac:TaxCategory/cbc:TaxExemptionReasonCode"
                ),
            )
            for total in taxes
            for one in total.every("cac:TaxSubtotal")
        ],
    )
