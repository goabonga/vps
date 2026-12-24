# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Everything that the page tells about a file. Nothing is kept, and nothing is sent."""

import base64
from typing import Any

from vps_api.recto.compare import Match, compare, faults_of, missing_mentions
from vps_api.recto.invoice import Invoice, Spot, read_invoice
from vps_api.recto.pdf import NAMES as XML_NAMES
from vps_api.recto.pdf import Page, Pdf, PdfError, read_pdf
from vps_api.recto.rules import Fault, check, is_french
from vps_api.recto.words import NAMES, shown
from vps_api.recto.xmltree import XmlError, read_xml

# The lines that the page shows. All of them are checked.
MAX_LINES = 40


def _spot(spot: Spot) -> dict[str, Any]:
    return {
        "term": spot.term,
        "name": NAMES.get(spot.term, spot.term),
        "of": spot.of,
        "value": shown(spot.term, spot.text, spot.number, spot.day),
        "path": spot.path,
        "line": spot.line,
    }


def _fault(fault: Fault) -> dict[str, Any]:
    return {
        "code": fault.code,
        "level": fault.level,
        "title": fault.title,
        "what": fault.what,
        "fix": fault.fix,
        "quote": fault.quote,
        "spots": [_spot(spot) for spot in fault.spots],
    }


def _match(match: Match, pages: list[Page]) -> dict[str, Any]:
    """The places are parts of the page: they fit its image, whatever its size."""
    seen = []
    for one in match.seen:
        page = pages[one.page]
        left, top, right, bottom = one.box
        box = {
            "left": round(left / page.width, 4),
            "top": round(top / page.height, 4),
            "width": round((right - left) / page.width, 4),
            "height": round((bottom - top) / page.height, 4),
        }
        seen.append({"page": one.page, "text": one.text, "box": box})
    return {
        "term": match.spot.term,
        "name": NAMES[match.spot.term],
        "state": match.state,
        "verso": match.shown,
        "seen": seen,
    }


def _verso(invoice: Invoice) -> list[dict[str, Any]]:
    """The invoice, as machines read it."""
    totals = invoice.totals
    groups: list[tuple[str, list[Spot]]] = [
        ("Document", [invoice.number, invoice.kind, invoice.issued, invoice.due]),
        (
            "Seller",
            [
                invoice.seller.name,
                invoice.seller.legal_id,
                invoice.seller.vat_id,
                invoice.seller.address,
                invoice.seller.country,
            ],
        ),
        (
            "Customer",
            [
                invoice.buyer.name,
                invoice.buyer.legal_id,
                invoice.buyer.vat_id,
                invoice.buyer.address,
                invoice.buyer.country,
            ],
        ),
    ]
    for line in invoice.lines[:MAX_LINES]:
        spots = [line.name, line.quantity, line.price, line.net, line.rate]
        groups.append((line.label.capitalize(), spots))
    for one in invoice.vat[:MAX_LINES]:
        groups.append(("VAT", [one.category, one.rate, one.base, one.amount]))
    groups.append(("Payment", invoice.accounts[:3] or [Spot("BT-84", "", "", 0)]))
    needed = (totals.lines, totals.net, totals.vat, totals.gross, totals.payable)
    groups.append(("Totals", [one for one in totals.all() if one or one in needed]))
    return [
        {"title": title, "fields": [_spot(spot) for spot in spots]}
        for title, spots in groups
    ]


def _outcome(faults: list[Fault]) -> str:
    return "fault" if faults else "passed"


def report_on(content: bytes) -> dict[str, Any]:
    """The report, or {"problem": why there is none}."""
    try:
        return _report(content)
    except PdfError as error:
        return {"problem": error.code, "line": 0}
    except XmlError as error:
        return {"problem": error.code, "line": error.line}


def _report(content: bytes) -> dict[str, Any]:
    pdf: Pdf | None = None
    xml = content
    # A PDF may start with a few other bytes.
    if b"%PDF-" in content[:1024]:
        pdf = read_pdf(content)
        if pdf.xml is None:
            raise PdfError("pdf_without_xml")
        xml = pdf.xml
    elif not content.lstrip(b"\xef\xbb\xbf\xff\xfe\0 \t\r\n").startswith(b"<"):
        raise XmlError("unknown_file")
    invoice = read_invoice(read_xml(xml))
    faults, checks = check(invoice)
    pages = pdf.pages if pdf else []
    matches: list[Match] = []

    def add(code: str, title: str, found: list[Fault] | None) -> None:
        checks.append((code, title, "skipped" if found is None else _outcome(found)))
        faults.extend(found or [])

    has_text = any(page.rows for page in pages)
    if pdf:
        matches = compare(invoice, pages)
        found = list(faults_of(matches, invoice, pages)) if has_text else None
        add("RV-FACE", "The PDF and the XML say the same thing", found)
        add("RV-ATTACHED", "The name of the file attached to the PDF", _attachment(pdf))
    due = invoice.totals.payable.number
    french = is_french(invoice.seller) and is_french(invoice.buyer)
    wanted = french and bool(due and due > 0) and (has_text or not pdf)
    mentions = list(missing_mentions(invoice, pages)) if wanted else None
    add("RV-MENTION", "The mentions about late and early payment", mentions)
    # The contradictions first, then the other errors: sorted() keeps the order.
    faults = sorted(
        faults,
        key=lambda one: (one.level != "error", not one.code.startswith("RV-FACE")),
    )
    return {
        "kind": "factur-x" if pdf else invoice.syntax.lower(),
        "syntax": invoice.syntax,
        "level": invoice.level,
        "page_count": pdf.page_count if pdf else 0,
        "has_text": has_text,
        "pages": [
            {
                "ratio": round(page.width / page.height, 4),
                "image": "data:image/png;base64,"
                + base64.b64encode(page.image).decode(),
            }
            for page in pages
            if page.image
        ],
        "faults": [_fault(one) for one in faults],
        "errors": sum(one.level == "error" for one in faults),
        "warnings": sum(one.level == "warning" for one in faults),
        "matches": [_match(one, pages) for one in matches],
        "verso": _verso(invoice),
        "line_count": len(invoice.lines),
        "checks": [
            {"code": code, "title": title, "state": state}
            for code, title, state in checks
        ],
    }


def _attachment(pdf: Pdf) -> list[Fault]:
    if pdf.xml_name.lower() in XML_NAMES:
        return []
    return [
        Fault(
            "RV-ATTACHED",
            "error",
            "The attached file does not have the right name",
            f"The XML is attached to the PDF under the name “{pdf.xml_name}”. Many programs will not find it.",
            "For Factur-X, the attached file must be named exactly factur-x.xml.",
        )
    ]
