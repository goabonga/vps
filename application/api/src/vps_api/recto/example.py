# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The examples of the page: real files, that anybody can download and send back.

Every company is invented: no SIREN starts with 000, and no bank has the code 00000. The PDF is
only good enough for an example: it is not the PDF/A-3 that Factur-X asks for.
"""

import zlib
from collections.abc import Callable
from decimal import Decimal
from functools import cache

SELLER = ("Atelier Brindille", "000412007", "FR59000412007")
BUYER = ("Librairie du Quai Vert", "000731505", "FR96000731505")
BUYER_SIRET = "00073150500012"
IBAN = "FR5200000000010000000101200"
OLD_IBAN = "FR9300000000020000000774500"
# What the law asks for, in the words of a French invoice.
NOTES = (
    "En cas de retard : pénalités au taux de 12 % l'an, et indemnité forfaitaire "
    "de 40 € pour frais de recouvrement."
)
DISCOUNT = "Escompte pour paiement anticipé : néant."
LINES = [
    ("Custom oak table", 1, "980.00", "980.00"),
    ("Straw-seat chair", 4, "120.00", "480.00"),
    ("Delivery and fitting", 1, "60.00", "60.00"),
]


def _cii_line(number: int, name: str, quantity: int, price: str, net: str) -> str:
    return f"""
    <ram:IncludedSupplyChainTradeLineItem>
      <ram:AssociatedDocumentLineDocument><ram:LineID>{number}</ram:LineID></ram:AssociatedDocumentLineDocument>
      <ram:SpecifiedTradeProduct><ram:Name>{name}</ram:Name></ram:SpecifiedTradeProduct>
      <ram:SpecifiedLineTradeAgreement>
        <ram:NetPriceProductTradePrice><ram:ChargeAmount>{price}</ram:ChargeAmount></ram:NetPriceProductTradePrice>
      </ram:SpecifiedLineTradeAgreement>
      <ram:SpecifiedLineTradeDelivery><ram:BilledQuantity unitCode="C62">{quantity}</ram:BilledQuantity></ram:SpecifiedLineTradeDelivery>
      <ram:SpecifiedLineTradeSettlement>
        <ram:ApplicableTradeTax>
          <ram:TypeCode>VAT</ram:TypeCode>
          <ram:CategoryCode>S</ram:CategoryCode>
          <ram:RateApplicablePercent>20.00</ram:RateApplicablePercent>
        </ram:ApplicableTradeTax>
        <ram:SpecifiedTradeSettlementLineMonetarySummation>
          <ram:LineTotalAmount>{net}</ram:LineTotalAmount>
        </ram:SpecifiedTradeSettlementLineMonetarySummation>
      </ram:SpecifiedLineTradeSettlement>
    </ram:IncludedSupplyChainTradeLineItem>"""


def _cii_party(kind: str, who: tuple[str, str, str], address: str) -> str:
    name, siren, vat = who
    place = (
        ("4 rue des Copeaux", "Villebois")
        if who is SELLER
        else ("9 quai Vert", "Portelune")
    )
    return f"""
      <ram:{kind}TradeParty>
        <ram:Name>{name}</ram:Name>
        <ram:SpecifiedLegalOrganization><ram:ID schemeID="0002">{siren}</ram:ID></ram:SpecifiedLegalOrganization>
        <ram:PostalTradeAddress>
          <ram:PostcodeCode>00100</ram:PostcodeCode>
          <ram:LineOne>{place[0]}</ram:LineOne>
          <ram:CityName>{place[1]}</ram:CityName>
          <ram:CountryID>FR</ram:CountryID>
        </ram:PostalTradeAddress>
        <ram:URIUniversalCommunication><ram:URIID schemeID="0225">{address}</ram:URIID></ram:URIUniversalCommunication>
        <ram:SpecifiedTaxRegistration><ram:ID schemeID="VA">{vat}</ram:ID></ram:SpecifiedTaxRegistration>
      </ram:{kind}TradeParty>"""


def cii(fixed: bool) -> str:
    """The XML of the workshop. Before it is fixed, the tool forgot the advance, kept the
    previous bank account, and sends to a number that the customer did not declare."""
    lines = "".join(_cii_line(number, *line) for number, line in enumerate(LINES, 1))
    paid = "\n        <ram:TotalPrepaidAmount>500.00</ram:TotalPrepaidAmount>"
    note = NOTES + (f" {DISCOUNT}" if fixed else "")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100" xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100" xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
  <rsm:ExchangedDocumentContext>
    <ram:GuidelineSpecifiedDocumentContextParameter><ram:ID>urn:cen.eu:en16931:2017</ram:ID></ram:GuidelineSpecifiedDocumentContextParameter>
  </rsm:ExchangedDocumentContext>
  <rsm:ExchangedDocument>
    <ram:ID>F-2026-0142</ram:ID>
    <ram:TypeCode>380</ram:TypeCode>
    <ram:IssueDateTime><udt:DateTimeString format="102">20261215</udt:DateTimeString></ram:IssueDateTime>
    <ram:IncludedNote><ram:Content>{note}</ram:Content></ram:IncludedNote>
  </rsm:ExchangedDocument>
  <rsm:SupplyChainTradeTransaction>{lines}
    <ram:ApplicableHeaderTradeAgreement>{_cii_party("Seller", SELLER, SELLER[1])}{_cii_party("Buyer", BUYER, BUYER[1] if fixed else BUYER_SIRET)}
    </ram:ApplicableHeaderTradeAgreement>
    <ram:ApplicableHeaderTradeDelivery/>
    <ram:ApplicableHeaderTradeSettlement>
      <ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>
      <ram:SpecifiedTradeSettlementPaymentMeans>
        <ram:TypeCode>58</ram:TypeCode>
        <ram:PayeePartyCreditorFinancialAccount><ram:IBANID>{IBAN if fixed else OLD_IBAN}</ram:IBANID></ram:PayeePartyCreditorFinancialAccount>
      </ram:SpecifiedTradeSettlementPaymentMeans>
      <ram:ApplicableTradeTax>
        <ram:CalculatedAmount>304.00</ram:CalculatedAmount>
        <ram:TypeCode>VAT</ram:TypeCode>
        <ram:BasisAmount>1520.00</ram:BasisAmount>
        <ram:CategoryCode>S</ram:CategoryCode>
        <ram:RateApplicablePercent>20.00</ram:RateApplicablePercent>
      </ram:ApplicableTradeTax>
      <ram:SpecifiedTradePaymentTerms>
        <ram:DueDateDateTime><udt:DateTimeString format="102">20270114</udt:DateTimeString></ram:DueDateDateTime>
      </ram:SpecifiedTradePaymentTerms>
      <ram:SpecifiedTradeSettlementHeaderMonetarySummation>
        <ram:LineTotalAmount>1520.00</ram:LineTotalAmount>
        <ram:TaxBasisTotalAmount>1520.00</ram:TaxBasisTotalAmount>
        <ram:TaxTotalAmount currencyID="EUR">304.00</ram:TaxTotalAmount>
        <ram:GrandTotalAmount>1824.00</ram:GrandTotalAmount>{paid if fixed else ""}
        <ram:DuePayableAmount>{"1324.00" if fixed else "1824.00"}</ram:DuePayableAmount>
      </ram:SpecifiedTradeSettlementHeaderMonetarySummation>
    </ram:ApplicableHeaderTradeSettlement>
  </rsm:SupplyChainTradeTransaction>
</rsm:CrossIndustryInvoice>
"""


def _ubl_party(role: str, name: str, siren: str, vat: str, country: str) -> str:
    return f"""
  <cac:{role}><cac:Party>
    <cbc:EndpointID schemeID="0225">{siren}</cbc:EndpointID>
    <cac:PostalAddress>
      <cbc:StreetName>2 place des Fourneaux</cbc:StreetName>
      <cbc:CityName>Villebois</cbc:CityName>
      <cbc:PostalZone>00100</cbc:PostalZone>{country}
    </cac:PostalAddress>
    <cac:PartyTaxScheme><cbc:CompanyID>{vat}</cbc:CompanyID><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:PartyTaxScheme>
    <cac:PartyLegalEntity><cbc:RegistrationName>{name}</cbc:RegistrationName><cbc:CompanyID schemeID="0002">{siren}</cbc:CompanyID></cac:PartyLegalEntity>
  </cac:Party></cac:{role}>"""


def _ubl_line(number: int, name: str, quantity: int, price: str, net: str) -> str:
    return f"""
  <cac:InvoiceLine>
    <cbc:ID>{number}</cbc:ID>
    <cbc:InvoicedQuantity unitCode="C62">{quantity}</cbc:InvoicedQuantity>
    <cbc:LineExtensionAmount currencyID="EUR">{net}</cbc:LineExtensionAmount>
    <cac:Item>
      <cbc:Name>{name}</cbc:Name>
      <cac:ClassifiedTaxCategory><cbc:ID>S</cbc:ID><cbc:Percent>10</cbc:Percent><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:ClassifiedTaxCategory>
    </cac:Item>
    <cac:Price><cbc:PriceAmount currencyID="EUR">{price}</cbc:PriceAmount></cac:Price>
  </cac:InvoiceLine>"""


def ubl() -> str:
    """The XML of a caterer, whose tool rounds the VAT on each line and keeps old records."""
    country = "\n      <cac:Country><cbc:IdentificationCode>FR</cbc:IdentificationCode></cac:Country>"
    seller = ("Marmite et Compagnie", "000286401", "FR86000286401", country)
    lines = [
        ("Working lunch", 7, "14.95", "104.65"),
        ("Coffee and petits fours", 7, "3.35", "23.45"),
        ("Tableware hire", 1, "18.45", "18.45"),
    ]
    items = "".join(_ubl_line(number, *line) for number, line in enumerate(lines, 1))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2" xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:CustomizationID>urn:cen.eu:en16931:2017</cbc:CustomizationID>
  <cbc:ID>2026-318</cbc:ID>
  <cbc:IssueDate>2026-12-18</cbc:IssueDate>
  <cbc:DueDate>2027-01-17</cbc:DueDate>
  <cbc:InvoiceTypeCode>380</cbc:InvoiceTypeCode>
  <cbc:Note>{NOTES} {DISCOUNT}</cbc:Note>
  <cbc:DocumentCurrencyCode>EUR</cbc:DocumentCurrencyCode>{_ubl_party("AccountingSupplierParty", *seller)}{_ubl_party("AccountingCustomerParty", BUYER[0], BUYER[1], "FR69000731505", "")}
  <cac:PaymentMeans>
    <cbc:PaymentMeansCode>58</cbc:PaymentMeansCode>
    <cac:PayeeFinancialAccount><cbc:ID>FR5200000000010000000101201</cbc:ID></cac:PayeeFinancialAccount>
  </cac:PaymentMeans>
  <cac:TaxTotal>
    <cbc:TaxAmount currencyID="EUR">14.67</cbc:TaxAmount>
    <cac:TaxSubtotal>
      <cbc:TaxableAmount currencyID="EUR">146.55</cbc:TaxableAmount>
      <cbc:TaxAmount currencyID="EUR">14.66</cbc:TaxAmount>
      <cac:TaxCategory><cbc:ID>S</cbc:ID><cbc:Percent>10</cbc:Percent><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:TaxCategory>
    </cac:TaxSubtotal>
  </cac:TaxTotal>
  <cac:LegalMonetaryTotal>
    <cbc:LineExtensionAmount currencyID="EUR">146.55</cbc:LineExtensionAmount>
    <cbc:TaxExclusiveAmount currencyID="EUR">146.55</cbc:TaxExclusiveAmount>
    <cbc:TaxInclusiveAmount currencyID="EUR">161.21</cbc:TaxInclusiveAmount>
    <cbc:PayableAmount currencyID="EUR">161.21</cbc:PayableAmount>
  </cac:LegalMonetaryTotal>{items}
</Invoice>
"""


# A PDF, with the fonts that every reader has.


def _width(text: str, size: float) -> float:
    """The width of an amount in Helvetica."""
    narrow = {",": 278, " ": 278, ".": 278, "-": 333}
    return sum(narrow.get(one, 556) for one in text) * size / 1000


class Sheet:
    """A page A4, whose places are counted from the top left corner."""

    def __init__(self) -> None:
        self.commands: list[str] = []

    def write(
        self, x: float, y: float, text: str, size: float = 10, bold: bool = False
    ) -> None:
        shown = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        font = "F2" if bold else "F1"
        self.commands.append(f"BT /{font} {size} Tf {x} {842 - y} Td ({shown}) Tj ET")

    def amount(self, x: float, y: float, value: str, bold: bool = False) -> None:
        """Ends at x, and is written as in French: 1 824,00 €."""
        text = f"{Decimal(value):,.2f} €".replace(",", " ").replace(".", ",")
        self.write(round(x - _width(text, 10), 2), y, text, bold=bold)

    def rule(self, y: float, start: float = 50) -> None:
        self.commands.append(f"0.6 w {start} {842 - y} m 545 {842 - y} l S")


def pdf(sheet: Sheet, xml: bytes, name: str = "factur-x.xml") -> bytes:
    """The sheet, with the XML as an attached file."""
    content = zlib.compress("\n".join(sheet.commands).encode("cp1252"))
    font = "<< /Type /Font /Subtype /Type1 /BaseFont /{} /Encoding /WinAnsiEncoding >>"
    packed = zlib.compress(xml)
    objects = [
        f"<< /Type /Catalog /Pages 2 0 R /AF [8 0 R] /Names << /EmbeddedFiles << /Names [({name}) 8 0 R] >> >> >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>",
        (f"<< /Filter /FlateDecode /Length {len(content)} >>", content),
        font.format("Helvetica"),
        font.format("Helvetica-Bold"),
        (
            f"<< /Type /EmbeddedFile /Subtype /text#2Fxml /Filter /FlateDecode /Length {len(packed)} /Params << /Size {len(xml)} >> >>",
            packed,
        ),
        f"<< /Type /Filespec /F ({name}) /UF ({name}) /AFRelationship /Alternative /EF << /F 7 0 R /UF 7 0 R >> >>",
    ]
    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    places = []
    for number, item in enumerate(objects, 1):
        places.append(len(out))
        head, stream = item if isinstance(item, tuple) else (item, None)
        out += f"{number} 0 obj\n{head}\n".encode()
        if stream is not None:
            out += b"stream\n" + stream + b"\nendstream\n"
        out += b"endobj\n"
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{place:010d} 00000 n \n".encode() for place in places)
    size = len(objects) + 1
    out += (
        f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
    )
    return bytes(out)


def workshop_sheet(fixed: bool) -> Sheet:
    """What the customer reads. It is right in both files. Its labels are in French, as on the
    invoice of a French company: the comparison looks for these words."""
    sheet = Sheet()
    sheet.write(50, 70, SELLER[0], 20, bold=True)
    sheet.write(50, 88, "4 rue des Copeaux, 00100 Villebois")
    sheet.write(50, 102, f"SIREN {SELLER[1]}   TVA {SELLER[2]}")
    sheet.write(340, 70, "Facture n° F-2026-0142", 14, bold=True)
    sheet.write(340, 88, "Date : 15/12/2026")
    sheet.write(340, 102, "Échéance : 14/01/2027")
    sheet.write(340, 150, BUYER[0], 11, bold=True)
    sheet.write(340, 165, "9 quai Vert, 00100 Portelune")
    sheet.write(340, 179, f"SIREN {BUYER[1]}")
    sheet.rule(230)
    for x, title in (
        (50, "Désignation"),
        (330, "Qté"),
        (385, "Prix HT"),
        (490, "Montant"),
    ):
        sheet.write(x, 246, title, 9, bold=True)
    sheet.rule(254)
    y = 276
    for name, quantity, price, net in LINES:
        sheet.write(50, y, name)
        sheet.write(334, y, str(quantity))
        sheet.amount(430, y, price)
        sheet.amount(545, y, net)
        y += 22
    sheet.rule(y - 4)
    for title, value, bold in (
        ("Total HT", "1520.00", False),
        ("TVA 20 %", "304.00", False),
        ("Total TTC", "1824.00", True),
        ("Acompte versé", "-500.00", False),
        ("Net à payer", "1324.00", True),
    ):
        y += 20
        sheet.write(340, y, title, bold=bold)
        sheet.amount(545, y, value, bold=bold)
    sheet.write(50, 520, "Paiement par virement", 10, bold=True)
    groups = " ".join(IBAN[start : start + 4] for start in range(0, len(IBAN), 4))
    sheet.write(50, 536, f"IBAN {groups}")
    sheet.write(50, 740, NOTES, 8)
    if fixed:
        sheet.write(50, 752, DISCOUNT, 8)
    sheet.write(50, 790, "Example document: every company is invented.", 8)
    return sheet


def _workshop(fixed: bool) -> bytes:
    return pdf(workshop_sheet(fixed), cii(fixed).encode())


EXAMPLES: dict[str, Callable[[], bytes]] = {
    "workshop-to-correct.pdf": lambda: _workshop(False),
    "workshop-corrected.pdf": lambda: _workshop(True),
    "caterer.xml": lambda: ubl().encode(),
}


@cache
def example(name: str) -> bytes:
    return EXAMPLES[name]()
