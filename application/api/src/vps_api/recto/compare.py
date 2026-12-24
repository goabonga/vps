# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Compares the two faces of a Factur-X: the page that people read, and the XML of machines.

A value is looked for next to the words that announce it. "different" is only said when the
page shows another value there; when nothing clear is found, the answer is "not found".
"""

import re
import unicodedata
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

from vps_api.recto.invoice import Invoice, Spot
from vps_api.recto.pdf import Box, Page, Row
from vps_api.recto.rules import IBAN_LENGTHS, Fault, is_iban
from vps_api.recto.words import AMOUNTS, DATES, NAMES, amount, day

State = Literal["same", "different", "unclear", "missing"]


@dataclass(frozen=True)
class Seen:
    """A value on the page, and its place."""

    text: str
    page: int
    box: Box


@dataclass
class Match:
    spot: Spot
    state: State
    shown: str
    seen: list[Seen] = field(default_factory=list)


# Amounts: 1 234,56 or 1.234,56 or 1,234.56 or 1234.56. Not a percentage.
AMOUNT = re.compile(
    r"(?<![\w.,/-])(?P<sign>[-−–]\s?)?(?P<value>\d{1,3}(?:[ .,'’]\d{3})+(?:[.,]\d{2})?"
    r"|\d{1,12}[.,]\d{2}|\d{1,12}(?=\s?€))(?!\d|[.,/]\d|\s?%)"
)
# French invoices are read: these are their months, and the words that announce a value.
MONTHS = [
    *("janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout"),
    *("septembre", "octobre", "novembre", "decembre"),
]
DAY = re.compile(
    r"(?<!\d)(?:(?P<d>\d{1,2})[/.-](?P<m>\d{1,2})[/.-](?P<y>\d{4}|\d{2})"
    r"|(?P<y2>\d{4})-(?P<m2>\d{2})-(?P<d2>\d{2})"
    rf"|(?P<d3>\d{{1,2}})(?:er)? (?P<m3>{'|'.join(MONTHS)}) (?P<y3>\d{{4}}))(?!\d)"
)
IBAN = re.compile(r"(?<![A-Z0-9])[A-Z]{2}\d{2}(?:[ \t]?[A-Z0-9]){11,30}")
NUMBER = re.compile(r"[ \t:]*(?=[\w/.-]*\d)([a-z0-9][\w/.-]{0,40})", re.ASCII)

# Without accents and in small letters.
LABELS = {
    "BT-1": r"(?:facture|avoir|invoice|credit note)[ \t]*(?:n[°ºo]\.?|numero|number|no\.|#|:)"
    r"|(?:n[°ºo]\.?|numero)[ \t]*(?:de |d')?[ \t]*(?:facture|avoir|la facture)",
    "BT-2": r"date de (?:la )?facture|date de facturation|date d'emission|facture du|emise? le|invoice date"
    r"|(?<!\w)date(?= ?:)",
    "BT-9": r"echeance|a payer (?:avant|au plus tard)|a regler (?:avant|au plus tard)|date limite de paiement|due date",
    "BT-109": r"total (?:net )?h\.?t\.?(?!\w)|total hors tva|total hors taxes?|montant h\.?t\.?(?!\w)|net h\.?t\.?(?!\w)",
    "BT-110": r"total (?:de la )?tva|montant (?:de la )?tva|tva totale|(?<!\w)tva(?=[ \t(]*\d{1,2}(?:[.,]\d+)? ?%)",
    "BT-112": r"total t\.?t\.?c\.?(?!\w)|montant t\.?t\.?c\.?(?!\w)|total toutes taxes comprises",
    "BT-113": r"deja (?:paye|regle|verse)e?|acomptes?(?: verses?| payes?| regles?| recus?)?(?!\w)",
    "BT-115": r"net a payer|reste a payer|solde a payer|reste du|solde du|montant du|total a payer|a payer(?= ?:)",
}
_ANY = re.compile("|".join(f"(?:{one})" for one in LABELS.values()))
_LABELS = {term: re.compile(pattern) for term, pattern in LABELS.items()}


def fold(text: str) -> str:
    """Small letters without accents. The length never changes: the places stay right."""
    folded = []
    for character in text:
        base = unicodedata.normalize("NFD", character)[0].lower()
        folded.append(base if len(base) == 1 else character)
    return "".join(folded).replace("’", "'")


def read_amount(text: str) -> Decimal | None:
    """The last separator starts the decimals when two digits follow it."""
    digits = re.sub(r"[ '’]", "", text)
    whole, decimals = digits, ""
    if re.search(r"[.,]\d{2}$", digits):
        whole, decimals = digits[:-3], digits[-2:]
    whole = re.sub(r"[.,]", "", whole)
    try:
        return Decimal(f"{whole}.{decimals or '00'}")
    except InvalidOperation:
        return None


@dataclass(frozen=True)
class Found[Value]:
    value: Value
    seen: Seen


class Recto:
    """The text of the pages, and what can be read in it."""

    def __init__(self, pages: list[Page]) -> None:
        self.rows: list[tuple[int, Row, str]] = [
            (number, row, fold(row.text))
            for number, page in enumerate(pages)
            for row in page.rows
        ]
        self.text = "\n".join(text for _, _, text in self.rows)

    def __bool__(self) -> bool:
        return bool(self.rows)

    def see(self, index: int, start: int, end: int) -> Seen | None:
        page, row, _ = self.rows[index]
        box = row.box(start, end)
        return Seen(row.text[start:end].strip(), page, box) if box else None

    def amounts(self, index: int) -> Iterator[Found[Decimal]]:
        for found in AMOUNT.finditer(self.rows[index][2]):
            value = read_amount(found["value"])
            seen = self.see(index, *found.span())
            if value is not None and seen:
                yield Found(-value if found["sign"] else value, seen)

    def days(self, index: int) -> Iterator[Found[date]]:
        for found in DAY.finditer(self.rows[index][2]):
            month = MONTHS.index(found["m3"]) + 1 if found["m3"] else 0
            year = int(found["y"] or found["y2"] or found["y3"])
            try:
                value = date(
                    year + 2000 if year < 100 else year,
                    int(found["m"] or found["m2"] or month),
                    int(found["d"] or found["d2"] or found["d3"]),
                )
            except ValueError:
                continue
            if seen := self.see(index, *found.span()):
                yield Found(value, seen)

    def ibans(self) -> Iterator[Found[str]]:
        """The right ones only: a text in capitals can look like one."""
        for index, (_, row, _) in enumerate(self.rows):
            for found in IBAN.finditer(row.text):
                text = found[0]
                compact = re.sub(r"\s", "", text)
                length = IBAN_LENGTHS.get(compact[:2])
                if length is None or not is_iban(compact[:length]):
                    continue
                end, left = 0, length
                while left:
                    left -= not text[end].isspace()
                    end += 1
                if seen := self.see(index, found.start(), found.start() + end):
                    yield Found(compact[:length], seen)

    def find(self, text: str) -> list[Seen]:
        """Where a text is written, whatever its spaces, accents and capitals."""
        wanted = re.sub(r"\s", "", fold(text))
        if not wanted:
            return []
        places: list[Seen] = []
        for index, (_, _, row) in enumerate(self.rows):
            if len(places) == 3:
                break
            kept = [place for place, one in enumerate(row) if not one.isspace()]
            start = "".join(row[place] for place in kept).find(wanted)
            while start >= 0:
                first, last = kept[start], kept[start + len(wanted) - 1]
                # FA-1 is not in FA-12, nor 20 in 120.
                around = row[first - 1 : first] + row[last + 1 : last + 2]
                if not (around.strip() and around.strip().isalnum()):
                    if seen := self.see(index, first, last + 1):
                        places.append(seen)
                    break
                start = "".join(row[place] for place in kept).find(wanted, start + 1)
        return places

    def announced[Value](
        self, term: str, read: Callable[[int], Iterator[Found[Value]]]
    ) -> list[list[Found[Value]]]:
        """For each place where words announce a term, the values that they may announce:
        on the right up to the next words, or else just below."""
        groups = []
        for index, (page, row, text) in enumerate(self.rows):
            for label in _LABELS[term].finditer(text):
                place = row.box(*label.span())
                if not place:
                    continue
                following = _ANY.search(text, label.end())
                after = row.box(*following.span()) if following else None
                limit = after[0] if after else float("inf")
                values = [
                    one
                    for one in read(index)
                    if place[2] - 1 <= one.seen.box[0] < limit
                ]
                if not values:
                    values = self._below(index, page, place, read)
                if values:
                    groups.append(values)
        return groups

    def elsewhere[Value](
        self,
        value: Value,
        others: list[str],
        read: Callable[[int], Iterator[Found[Value]]],
    ) -> list[Seen]:
        """Where a value is, but for the places where words say that it is something else:
        the total of the invoice is not the amount to pay, even when they are equal."""
        taken = {
            one.seen
            for term in others
            for group in self.announced(term, read)
            for one in group
        }
        return [
            one.seen
            for index in range(len(self.rows))
            for one in read(index)
            if one.value == value and one.seen not in taken
        ]

    def _below[Value](
        self,
        index: int,
        page: int,
        place: Box,
        read: Callable[[int], Iterator[Found[Value]]],
    ) -> list[Found[Value]]:
        """A table with its titles above: the first line below, in the same column."""
        for below in range(index + 1, min(index + 3, len(self.rows))):
            if self.rows[below][0] != page:
                break
            values = [
                one
                for one in read(below)
                if one.seen.box[0] <= place[2] and one.seen.box[2] >= place[0]
            ]
            if values:
                return values
        return []


def _judge[Value](
    spot: Spot,
    value: Value,
    shown: str,
    groups: list[list[Found[Value]]],
    elsewhere: list[Seen],
) -> Match:
    right = [one.seen for group in groups for one in group if one.value == value]
    if right:
        return Match(spot, "same", shown, right[:3])
    # One value only next to the words: nothing else can be meant.
    wrong = [group[0].seen for group in groups if len(group) == 1]
    if wrong:
        return Match(spot, "unclear" if elsewhere else "different", shown, wrong[:3])
    if elsewhere:
        return Match(spot, "same", shown, elsewhere[:3])
    return Match(spot, "missing", shown)


def _amount(recto: Recto, spot: Spot) -> Match | None:
    value = spot.number
    if value is None:
        return None
    if spot.term == "BT-113":
        # An advance is often shown as "- 400,00".
        value = abs(value)
    groups = recto.announced(spot.term, recto.amounts)
    if spot.term == "BT-113":
        groups = [
            [Found(abs(one.value), one.seen) for one in group] for group in groups
        ]
    others = [term for term in LABELS if term in AMOUNTS and term != spot.term]
    elsewhere = recto.elsewhere(value, others, recto.amounts)
    return _judge(spot, value, amount(value), groups, elsewhere)


def _day(recto: Recto, spot: Spot) -> Match | None:
    value = spot.day
    if value is None:
        return None
    others = [term for term in DATES if term != spot.term]
    elsewhere = recto.elsewhere(value, others, recto.days)
    groups = recto.announced(spot.term, recto.days)
    return _judge(spot, value, day(value), groups, elsewhere)


def _number(recto: Recto, spot: Spot) -> Match | None:
    if not spot:
        return None
    if places := recto.find(spot.text):
        return Match(spot, "same", spot.text, places)
    for index, (_, _, text) in enumerate(recto.rows):
        for label in _LABELS["BT-1"].finditer(text):
            found = NUMBER.match(text, label.end())
            seen = recto.see(index, *found.span(1)) if found else None
            if seen:
                return Match(spot, "different", spot.text, [seen])
    return Match(spot, "missing", spot.text)


def _iban(recto: Recto, invoice: Invoice) -> Match | None:
    known = {re.sub(r"\s", "", one.text).upper(): one for one in invoice.accounts}
    if not known:
        return None
    shown = list(recto.ibans())
    spot = invoice.accounts[0]
    if not shown:
        return Match(spot, "missing", spot.text)
    strangers = [one.seen for one in shown if one.value not in known]
    if strangers:
        return Match(spot, "different", spot.text, strangers[:3])
    return Match(known[shown[0].value], "same", spot.text, [shown[0].seen])


def _text(recto: Recto, spot: Spot) -> Match | None:
    if not spot:
        return None
    places = recto.find(spot.text)
    return Match(spot, "same" if places else "missing", spot.text, places)


def compare(invoice: Invoice, pages: list[Page]) -> list[Match]:
    """The fields that people pay by, one by one."""
    recto = Recto(pages)
    if not recto:
        return []
    totals = invoice.totals
    matches = [
        _number(recto, invoice.number),
        _day(recto, invoice.issued),
        _day(recto, invoice.due),
        _text(recto, invoice.seller.name),
        _text(recto, invoice.buyer.name),
        _amount(recto, totals.net),
        _amount(recto, totals.vat),
        _amount(recto, totals.gross),
        _amount(recto, totals.paid) if totals.paid.number else None,
        _amount(recto, totals.payable),
        _iban(recto, invoice),
    ]
    return [one for one in matches if one]


_WHY = {
    "BT-1": "Your customer will look for a number that their software does not know.",
    "BT-2": "The accounts will hold another date than the one that the customer reads.",
    "BT-9": "The customer will not be reminded on the date that they read.",
    "BT-84": "The customer who reads and the software that pays will not send the money to the same place. Check which of the two accounts is yours before you send anything.",
}


def _advance(invoice: Invoice, pages: list[Page]) -> Decimal | None:
    """An advance that the page takes off, and that the file forgets."""
    if invoice.totals.paid.number:
        return None
    recto = Recto(pages)
    for group in recto.announced("BT-113", recto.amounts):
        if len(group) == 1 and group[0].value:
            return abs(group[0].value)
    return None


def faults_of(
    matches: list[Match], invoice: Invoice, pages: list[Page]
) -> Iterator[Fault]:
    """Each difference between the two faces, explained."""
    for match in matches:
        name = NAMES[match.spot.term]
        if match.state == "different":
            seen = match.seen[0].text
            advance = _advance(invoice, pages) if match.spot.term == "BT-115" else None
            if advance and (value := match.spot.number) is not None:
                left = read_amount(seen)
                if left is not None and left == value - advance:
                    yield Fault(
                        f"RV-FACE-{match.spot.term}",
                        "error",
                        "Amount due: the machine ignores the advance",
                        f"The customer reads “{seen}”. The machine reads “{match.shown}”. The gap, {amount(advance)}, is the advance shown on the page: the file does not mention it.",
                        f"Enter {amount(advance)} as an advance already paid, and not as a line of text. The tool must write “already paid” (BT-113), then compute the amount due again.",
                        [match.spot, invoice.totals.paid],
                    )
                    continue
            yield Fault(
                f"RV-FACE-{match.spot.term}",
                "error",
                f"{name}: the two faces disagree",
                f"The customer reads “{seen}”. The machine reads “{match.shown}”. "
                + _WHY.get(
                    match.spot.term,
                    "The customer will pay what they read, and their software will expect something else.",
                ),
                "Do not correct one face only: correct the data in the tool, then make the whole file again. If somebody edited the PDF afterwards, that is the cause.",
                [match.spot],
            )
        elif match.state == "unclear":
            yield Fault(
                f"RV-FACE-{match.spot.term}",
                "warning",
                f"{name}: to read again on the PDF",
                f"The machine reads “{match.shown}”. This value is on the page, but the words that announce it are followed by “{match.seen[0].text}”.",
                "Compare both by eye: the layout may mislead this check.",
                [match.spot],
            )
        elif match.state == "missing":
            yield Fault(
                f"RV-FACE-{match.spot.term}",
                "warning",
                f"{name}: not found on the PDF",
                f"The machine reads “{match.shown}”, and this value was not found in the text of the page.",
                "Check by eye. If the page is an image, or writes this value in another way, there is nothing to correct.",
                [match.spot],
            )


# What the law asks for, on the page or in the notes: its name, the French words that show it,
# how to correct, and a sentence to copy.
MENTIONS = [
    (
        "the penalties for late payment",
        r"penalites?|interets? de retard",
        "Add a sentence with your own rate, for example:",
        "En cas de retard, une pénalité au taux de 12 % l'an est due.",
    ),
    (
        "the compensation of 40 €",
        r"(?<!\d)40(?:[.,]00)? ?(?:€|eur)",
        "Add this sentence:",
        "Indemnité forfaitaire pour frais de recouvrement : 40 €.",
    ),
    (
        "the discount for early payment",
        r"escompte",
        "Add this sentence, if you offer none:",
        "Escompte pour paiement anticipé : néant.",
    ),
]


def missing_mentions(invoice: Invoice, pages: list[Page]) -> Iterator[Fault]:
    """Between French firms only, for what is still to be paid."""
    recto = Recto(pages)
    notes = [invoice.terms.text, *(one.text for one in invoice.notes)]
    text = recto.text + "\n" + fold("\n".join(notes))
    for name, pattern, fix, quote in MENTIONS:
        if not re.search(pattern, text):
            yield Fault(
                "RV-MENTION",
                "warning",
                f"Mention not found: {name}",
                f"An invoice between French companies must mention {name}. Nothing was found, neither on the page nor in the notes of the file.",
                fix,
                quote=quote,
            )
