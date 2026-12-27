# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Reads one record of the BOAMP, in each of the three shapes that open notices have.

`FNSimple` is the national form, `EFORMS` the European one, and `MAPA` an older free form. The
rest of the application only sees a Content. What a notice does not say stays empty: nothing is
guessed here. The names, the telephones and the addresses of people are left out.
"""

import html
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from vps_bdd.models.veillee import Content, Correction, Lot, Place

PARIS = ZoneInfo("Europe/Paris")
MAX_LOTS = 200
IDENTIFIER = re.compile(r"\d{2}-\d{1,8}")
_DEPARTMENT = re.compile(r"\d{2,3}|2[AB]")
_POSTCODE = re.compile(r"(?<![\d.,/-])(\d{2}) ?(\d{3})(?![\d.,/-]\d|\d| ?(?:€|euro))")
_MONTHS = (
    *("janv", "fév", "mars", "avr", "mai", "juin"),
    *("juil", "août", "sept", "oct", "nov", "déc"),
)
_DAY = re.compile(
    r"\b(\d{1,2})(?:er)?(?:[/.](\d{1,2})[/.]| "
    rf"({'|'.join(_MONTHS)})[a-zûé]*\.? )(20\d{{2}})\b",
    re.IGNORECASE,
)
_LOT = re.compile(
    r"^\s*(?:lot\s*)?(?:n\s*[°ºo]\s*)?0*(\d{1,3}[a-z]?)\s*(?:[:.)–—-]\s*|\s+(?=\S))",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"[^.;\n]+")
_EMAIL = re.compile(r"\S+@\S+")
_PHONE = re.compile(r"(?:\+33|\b0)[ .()0-9-]{8,16}\d")

_NAME = r"[A-ZÀ-Ý][\w'’-]*\.?"
_PERSON = re.compile(
    rf"\b(?:M\.|MM\.|Mr|Mme|Mlle|Monsieur|Madame)(?: (?:{_NAME}|de|du|le|la)){{1,4}}"
)
_CONTACT = re.compile(
    rf"(?i:(contacter|contact|auprès de|s'adresser à)(\s*:?\s*))(?:{_NAME} ?){{2,4}}"
)


@dataclass
class Notice:
    """A record that was read, before it is written."""

    id: str
    published: date
    deadline: datetime | None
    title: str
    buyer: str
    departments: list[str]
    content: Content
    # The notices that this one replaces.
    replaces: list[str] = field(default_factory=list)


def clean(value: object, size: int) -> str:
    """The text of a field: some buyers escape it twice, and PostgreSQL refuses \\x00."""
    if isinstance(value, dict):
        value = value.get("#text")
    if not isinstance(value, str):
        return ""
    text = html.unescape(html.unescape(value)).replace("\x00", "")
    text = text.encode("utf-8", "replace").decode()
    lines = (" ".join(line.split()) for line in text.splitlines())
    text = "\n".join(line for line in lines if line)
    return text if len(text) <= size else text[: size - 1].rstrip() + "…"


def without_people(text: str) -> str:
    """Removes what names or reaches a person, when it can be recognized.

    The official notice has it, one click away.
    """
    text = _PHONE.sub("[…]", _EMAIL.sub("[…]", text))
    return _CONTACT.sub(r"\1\2[…] ", _PERSON.sub("[…]", text)).strip()


def many(value: object) -> list[Any]:
    """An element that may be alone, or repeated, or missing."""
    if value is None or value == "":
        return []
    return value if isinstance(value, list) else [value]


def at(value: Any, *path: str) -> Any:
    """What is under a path, of the first element when it is repeated."""
    for name in path:
        if isinstance(value, list):
            value = value[0] if value else None
        if not isinstance(value, dict):
            return None
        value = value.get(name)
    return value


def has(value: Any, name: str) -> bool:
    """Whether an element is there: `{"oui": ""}` is a yes."""
    return isinstance(value, dict) and name in value


def euros(value: object) -> int | None:
    """An amount: buyers write 0 or 1 when they do not want to say."""
    text = clean(value, 40).replace(" ", "").replace(",", ".")
    try:
        amount = float(text)
    except ValueError:
        return None
    return int(amount) if 500 <= amount < 1e11 else None


def place(*texts: object) -> Place:
    text = ", ".join(filter(None, (clean(text, 200) for text in texts)))
    # "FRI12 - Gironde": the code of the region is for machines.
    text = re.sub(r"^FR[A-Z0-9]{0,3} ?- ?", "", " ".join(text.split()))
    found = _POSTCODE.search(text)
    return {"text": text, "postcode": found and found[1] + found[2]}


def months_of(value: object, unit: str = "MONTH") -> int | None:
    text = clean(value, 20)
    if not re.fullmatch(r"\d{1,5}", text):
        return None
    number = int(text)
    if unit == "DAY":
        number = max(1, round(number / 30))
    elif unit == "WEEK":
        number = max(1, round(number / 4.3))
    elif unit == "YEAR":
        number *= 12
    return number if 0 < number <= 600 else None


def numbered(text: str, position: int) -> tuple[str, str]:
    """`04 : Charpente bois` is the lot 4, "Charpente bois"."""
    found = _LOT.match(text)
    if found and text[found.end() :].strip():
        return found[1].upper(), text[found.end() :].strip()
    return str(position), text


def lot_of(position: int, raw: str, **values: Any) -> Lot:
    """National notices have one field for the number, the title and the description."""
    number, rest = numbered(raw, position)
    title = re.split(r"\n|\. (?=[A-ZÀ-Ý])", rest, maxsplit=1)[0].strip(" .:-")
    lot: Lot = {
        "number": number,
        "title": " ".join(clean(title or rest, 300).split()),
        "text": without_people(rest) if rest != title else "",
        "cpv": [],
        "place": {"text": "", "postcode": None},
        "amount": None,
        "months": None,
    }
    lot.update(values)  # type: ignore[typeddict-item]
    return lot


def codes(*values: object) -> list[str]:
    found = (clean(value, 20)[:8] for value in values)
    return list(dict.fromkeys(c for c in found if re.fullmatch(r"\d{8}", c)))[:20]


def visit_of(texts: list[str]) -> str:
    """The sentence about visiting the site: the one that obliges, or the first."""
    sentences = [
        " ".join(sentence.split())
        for text in texts
        for sentence in _SENTENCE.findall(text)
        if re.search(r"\bvisites?\b", sentence, re.IGNORECASE)
        # Not the certificates "that can be visited", nor a medical one.
        and not re.search(r"visites? m[ée]dicale", sentence, re.IGNORECASE)
    ]
    obliging = [s for s in sentences if re.search(r"obligatoire", s, re.IGNORECASE)]
    return clean(next(iter(obliging or sentences), ""), 400)


def link(*values: object) -> str:
    """The first address that a page may show as a link."""
    for value in values:
        address = clean(value, 600)
        if re.fullmatch(r"https?://[^\s\"'<>\\]+", address) and "…" not in address:
            return address
    return ""


def _empty(text: object, title: str) -> Content:
    return {
        "text": without_people(clean(text, 3000)) if clean(text, 3000) != title else "",
        "cpv": [],
        "place": {"text": "", "postcode": None},
        "buyer": {"text": "", "postcode": None},
        "amount": None,
        "months": None,
        "split": False,
        "lots": [],
        "restricted": False,
        "reserved": False,
        "framework": False,
        "capacity": [],
        "criteria": "",
        "visit": "",
        "documents": "",
    }


def _quotes(*values: object) -> list[str]:
    texts = (without_people(clean(value, 1500)) for value in values)
    return list(dict.fromkeys(filter(None, texts)))[:12]


def _amount(value: Any) -> int | None:
    """The amount, or the top of the range: the worst case for a small firm."""
    high = euros(at(value, "fourchette", "valeurHaute"))
    return euros(at(value, "valeur")) or high


def _national(data: dict[str, Any], title: str) -> tuple[Content, datetime | None]:
    notice = at(data, "FNSimple", "initial")
    market = at(notice, "natureMarche")
    procedure = at(notice, "procedure")
    more = at(notice, "informComplementaire")
    talk = at(notice, "communication")
    content = _empty(at(market, "description"), title)
    cpv = at(market, "codeCPV", "objetPrincipal", "classPrincipale")
    extra = clean(at(more, "autresInformComplementaire"), 3000)
    visit = clean(at(more, "oui", "visiteDetail"), 600)
    content |= {
        "cpv": codes(cpv),
        "place": place(at(market, "lieuExecution")),
        "buyer": place(
            at(data, "FNSimple", "organisme", "cp"),
            at(data, "FNSimple", "organisme", "ville"),
        ),
        "amount": _amount(at(market, "valeurEstimee")),
        "months": months_of(at(market, "dureeMois")),
        "split": has(at(market, "lotsMarche"), "oui"),
        # "R" is for restreinte, "O" for ouverte.
        "restricted": has(procedure, "procedureAdapteeR")
        or has(at(procedure, "nbCandidatReduit"), "oui"),
        "reserved": has(at(market, "reservationMarche"), "oui"),
        "framework": has(at(procedure, "techAchat"), "accordCadre"),
        "capacity": _quotes(
            *(
                at(procedure, name)
                for name in ("capaciteTech", "capaciteEcoFin", "capaciteExercice")
            ),
            *(
                sentence
                for sentence in _SENTENCE.findall(extra)
                if re.search(r"qualibat|qualifi|certifi", sentence, re.IGNORECASE)
            ),
        ),
        "criteria": without_people(clean(at(procedure, "criteresAttrib"), 1500)),
        # The field is for the visit, but often only says "see the rules".
        "visit": without_people(
            f"Visite : {visit}"
            if visit and "visite" not in visit.lower()
            else visit or visit_of([extra, content["text"]])
        ),
        "documents": link(at(talk, "urlDocConsul"), at(talk, "urlProfilAch")),
    }
    for position, lot in enumerate(many(at(notice, "lots", "lot"))[:MAX_LOTS], start=1):
        text = clean(at(lot, "description"), 1500)
        if text:
            content["lots"].append(
                lot_of(
                    position,
                    text,
                    cpv=codes(at(lot, "codeCPV", "objetPrincipal", "classPrincipale")),
                    place=place(at(lot, "lieuExecutionLivraison")),
                    amount=_amount(at(lot, "estimationValeur")),
                )
            )
    return content, _local(at(procedure, "dateReceptionOffres"))


def _old(data: dict[str, Any], title: str) -> tuple[Content, datetime | None]:
    notice = at(data, "MAPA", "initial")
    subject = at(notice, "description")
    more = at(notice, "renseignements", "rensgComplt")
    content = _empty(
        "\n".join(
            filter(
                None,
                (
                    clean(at(subject, "objet"), 1500),
                    clean(at(notice, "caracteristiques", "principales"), 1500),
                ),
            )
        ),
        title,
    )
    where = at(subject, "lieuExecutionLivraison")
    criteria = [
        f"{clean(at(item, 'critere'), 200)} : {clean(at(item, 'criterePCT'), 5)} %"
        for item in many(at(notice, "criteres", "criterePondere"))[:20]
    ]
    content |= {
        "place": place(at(where, "cp"), at(where, "ville")),
        "buyer": place(
            at(data, "MAPA", "organisme", "adr", "cp"),
            at(data, "MAPA", "organisme", "adr", "ville"),
        ),
        "months": months_of(at(notice, "duree", "nbMois")),
        "split": has(notice, "lots"),
        "capacity": _quotes(
            *(
                at(notice, "justifications", name)
                for name in ("chiffresAffaires", "effectifs", "listeTravaux", "autres")
            )
        ),
        "criteria": "\n".join(criteria),
        "visit": without_people(visit_of([clean(more, 3000), content["text"]])),
        "documents": link(at(data, "MAPA", "organisme", "urlProfilAcheteur")),
    }
    for position, lot in enumerate(many(at(notice, "lots", "lot"))[:MAX_LOTS], start=1):
        text = clean(at(lot, "description"), 1500) or clean(at(lot, "intitule"), 300)
        if text:
            content["lots"].append(lot_of(position, text))
    return content, _local(at(notice, "delais", "receptionOffres"))


def _european(data: dict[str, Any], title: str) -> tuple[Content, datetime | None]:
    notice = at(data, "EFORMS", "ContractNotice")
    project = at(notice, "cac:ProcurementProject")
    content = _empty(at(project, "cbc:Description"), title)
    parts = many(at(notice, "cac:ProcurementProjectLot"))[:MAX_LOTS]
    procedure = clean(at(notice, "cac:TenderingProcess", "cbc:ProcedureCode"), 40)
    content |= {
        "cpv": _classes(project),
        "place": _location(project),
        "buyer": _buyer(notice),
        "amount": _estimate(project),
        "split": len(parts) > 1,
        "restricted": procedure
        in ("restricted", "neg-w-call", "comp-dial", "innovation"),
    }
    deadlines, capacity, criteria, texts = [], [], [], [content["text"]]
    for position, part in enumerate(parts, start=1):
        own = at(part, "cac:ProcurementProject")
        terms = at(part, "cac:TenderingTerms")
        name = clean(at(own, "cbc:Name"), 300)
        text = without_people(clean(at(own, "cbc:Description"), 1500))
        given = clean(at(own, "cbc:ID"), 10)
        number, name = numbered(name, position)
        if re.fullmatch(r"0*\d{1,3}[a-zA-Z]?", given):
            number = given.lstrip("0") or "0"
        period = at(own, "cac:PlannedPeriod", "cbc:DurationMeasure")
        unit = str(at(period, "@unitCode") or "MONTH")
        months = months_of(period, unit)
        content["months"] = content["months"] or months
        content["documents"] = content["documents"] or link(
            at(
                terms,
                *("cac:CallForTendersDocumentReference", "cac:Attachment"),
                *("cac:ExternalReference", "cbc:URI"),
            )
        )
        if len(parts) > 1:
            content["lots"].append(
                lot_of(
                    position,
                    name or text or title,
                    number=number,
                    title=" ".join((name or title).split()),
                    text=text if text != name else "",
                    cpv=_classes(own),
                    place=_location(own),
                    amount=_estimate(own),
                    months=months,
                )
            )
        else:
            content["amount"] = content["amount"] or _estimate(own)
            content["cpv"] = list(dict.fromkeys(content["cpv"] + _classes(own)))
        for request in many(at(terms, "cac:TendererQualificationRequest")):
            for item in many(at(request, "cac:SpecificTendererRequirement")):
                code = at(item, "cbc:TendererRequirementTypeCode")
                kind = str(at(code, "@listName") or "")
                if kind == "reserved-procurement" and clean(code, 40) != "none":
                    content["reserved"] = True
                capacity.append(clean(at(item, "cbc:Description"), 1500))
        for weighing in many(at(terms, "cac:AwardingTerms", "cac:AwardingCriterion")):
            for item in many(at(weighing, "cac:SubordinateAwardingCriterion")):
                criteria += [clean(at(item, "cbc:Description"), 400)]
        texts += [text, clean(at(own, "cbc:Note"), 1500)]
        texts += [
            clean(at(item, "cbc:Description"), 1500)
            for item in many(at(terms, "cac:ContractExecutionRequirement"))
        ]
        systems = many(at(part, "cac:TenderingProcess", "cac:ContractingSystem"))
        content["framework"] |= any(
            clean(at(system, "cbc:ContractingSystemTypeCode"), 20).startswith("fa-")
            for system in systems
        )
        end = at(part, "cac:TenderingProcess", "cac:TenderSubmissionDeadlinePeriod")
        deadlines.append(
            _offset(
                clean(at(end, "cbc:EndDate"), 40), clean(at(end, "cbc:EndTime"), 40)
            )
        )
    content["capacity"] = _quotes(*capacity)
    content["criteria"] = clean("\n".join(_quotes(*criteria)), 1500)
    content["visit"] = without_people(visit_of(texts))
    return content, min((d for d in deadlines if d), default=None)


def _classes(project: Any) -> list[str]:
    nodes = many(at(project, "cac:MainCommodityClassification"))
    nodes += many(at(project, "cac:AdditionalCommodityClassification"))
    return codes(*(at(node, "cbc:ItemClassificationCode") for node in nodes))


def _estimate(project: Any) -> int | None:
    total = at(project, "cac:RequestedTenderTotal")
    amount = at(total, "cbc:EstimatedOverallContractAmount")
    return euros(amount) if at(amount, "@currencyID") in (None, "EUR") else None


def _location(project: Any) -> Place:
    for item in many(at(project, "cac:RealizedLocation")):
        address = at(item, "cac:Address")
        found = place(
            at(address, "cbc:PostalZone"),
            at(address, "cbc:CityName"),
            None
            if at(address, "cbc:CityName")
            else at(item, "cbc:Description") or at(address, "cbc:Description"),
        )
        if found["text"]:
            return found
    return {"text": "", "postcode": None}


def _organisations(notice: Any) -> Iterator[Any]:
    extension = at(
        notice,
        *("ext:UBLExtensions", "ext:UBLExtension", "ext:ExtensionContent"),
        *("efext:EformsExtension", "efac:Organizations"),
    )
    for item in many(at(extension, "efac:Organization")):
        yield at(item, "efac:Company")


def _buyer(notice: Any) -> Place:
    party = at(notice, "cac:ContractingParty", "cac:Party", "cac:PartyIdentification")
    wanted = clean(at(party, "cbc:ID"), 20)
    for company in _organisations(notice):
        if clean(at(company, "cac:PartyIdentification", "cbc:ID"), 20) == wanted:
            address = at(company, "cac:PostalAddress")
            return place(at(address, "cbc:PostalZone"), at(address, "cbc:CityName"))
    return {"text": "", "postcode": None}


def _local(value: object) -> datetime | None:
    """A time without a zone is the one of the clocks of Paris.

    The field `datelimitereponse` of the API says that this same hour is in UTC, which is one
    or two hours too late: it is not used when the notice itself has a time.
    """
    try:
        moment = datetime.fromisoformat(clean(value, 40))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=PARIS)
    return moment.astimezone(UTC)


def _offset(day: str, hour: str) -> datetime | None:
    """`2027-01-26+01:00` and `12:00:00+01:00`."""
    try:
        moment = datetime.combine(
            date.fromisoformat(day[:10]), time.fromisoformat(hour or "12:00:00")
        )
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=PARIS)
    return moment.astimezone(UTC)


SHAPES = {"FNSimple": _national, "EFORMS": _european, "MAPA": _old}


def parsed(record: dict[str, Any]) -> dict[str, Any]:
    try:
        data = json.loads(record.get("donnees") or "{}")
    except (TypeError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def linked(record: dict[str, Any]) -> list[str]:
    """The identifiers of the earlier notices that a record is about."""
    return [
        value
        for value in many(record.get("annonce_lie"))[:20]
        if isinstance(value, str) and IDENTIFIER.fullmatch(value)
    ]


def day_of(record: dict[str, Any]) -> date | None:
    try:
        return date.fromisoformat(str(record.get("dateparution"))[:10])
    except ValueError:
        return None


def read(record: dict[str, Any]) -> Notice | None:
    """A call for tenders, nothing when it cannot be used."""
    identifier = record.get("idweb")
    published = day_of(record)
    if (
        not isinstance(identifier, str)
        or not IDENTIFIER.fullmatch(identifier)
        or not published
    ):
        return None
    title = " ".join(clean(record.get("objet"), 600).split()) or "Sans titre"
    data = parsed(record)
    content, deadline = _empty("", title), None
    for name, shape in SHAPES.items():
        if name in data:
            content, deadline = shape(data, title)
            break
    departments = [
        value
        for value in many(record.get("code_departement"))[:110]
        if isinstance(value, str) and _DEPARTMENT.fullmatch(value)
    ]
    return Notice(
        id=identifier,
        published=published,
        deadline=deadline or _local(record.get("datelimitereponse")),
        title=title,
        buyer=clean(record.get("nomacheteur"), 300) or "Buyer not named",
        departments=departments,
        content=content,
        replaces=linked(record) if record.get("etat") == "RECTIFICATIF" else [],
    )


def correction_of(record: dict[str, Any]) -> Correction | None:
    """What a correcting notice says, in the words of the buyer."""
    identifier = record.get("idweb")
    published = day_of(record)
    if (
        not isinstance(identifier, str)
        or not IDENTIFIER.fullmatch(identifier)
        or not published
    ):
        return None
    data = parsed(record)
    text = clean(at(data, "FNSimple", "rectificatif", "infosRectif"), 1500)
    correction: Correction = {
        "notice": identifier,
        "published": published.isoformat(),
        "text": without_people(text),
    }
    days = []
    for day, month, name, year in _DAY.findall(text):
        number = int(month) if month else _MONTHS.index(name.lower()) + 1
        try:
            days.append(date(int(year), number, int(day)))
        except ValueError:
            continue
    if days:
        correction["latest"] = max(days).isoformat()
    return correction
