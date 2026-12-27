# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The trades, how people name them, and how the buyers do.

People may describe themselves in English or in French. The notices are in French, so the words
that are looked for in them are French too. A buyer names a lot with words ("Lot 7 - Plomberie sanitaires") and with a code of the common
vocabulary (CPV, 45330000). The words win: many buyers give the same code to every lot. The
code only speaks when the title of a lot names no trade.
"""

import re
from dataclasses import dataclass

from vps_api.veillee.words import plain


@dataclass(frozen=True)
class Trade:
    slug: str
    label: str
    # The one who does it, as somebody presents himself, in English then in French.
    people: str
    # What a buyer writes, in French. Both are looked for at the start of a word, without accents.
    works: str
    # The first digits of the CPV codes.
    cpv: tuple[str, ...]


TRADES = (
    Trade(
        "plumbing",
        "Plumbing, heating, ventilation",
        r"plumb|heating|hvac|air conditioning"
        r"|plombier|plomberie|chauffagiste|climaticien|frigoriste",
        r"plomberie|(?<!diagnostic )sanitaires?\b(?! et sociaux)|chauffage|chaufferie|chaudiere|ventilation"
        r"|cvc|vmc\b|climatisation|genie climatique|pompes? a chaleur|traitement d'air"
        r"|calorifuge|thermique[s]? et aeraulique|ecs\b|plb\b|cvps",
        ("4533", "5072"),
    ),
    Trade(
        "electricity",
        "Electrical work, low-voltage systems",
        r"electrician|electrical|solar panel"
        r"|electricien|electricite|domoticien",
        r"electricite|courants? f(?:ort|aible)|cfo\b|cfa\b|eclairage|photovoltai"
        r"|electrique|alarme|videosurveillance|videoprotection|controle d'acces|ssi\b",
        ("4531", "09331"),
    ),
    Trade(
        "painting",
        "Painting, wall coverings",
        r"painter|painting|decorator"
        r"|peintre|peinture",
        r"peinture|revetements? mura|papier peint|tapisserie",
        ("45442", "45451"),
    ),
    Trade(
        "flooring",
        "Tiling, flooring",
        r"tiler|tiling|floor"
        r"|carreleur|carrelage|solier|parqueteur|moquettiste",
        r"carrelage|faience|sols? souple|revetements? (?:de|des|du) sol|parquet|linoleum|chapes?\b"
        r"|sols? (?:dur|pvc|coule|mince|en resine|resine)|resines? de sol|revetements? de sols?|moquette|revetements? sols?",
        ("45431", "45432", "4543"),
    ),
    Trade(
        "plastering",
        "Plastering, partitions, insulation",
        r"plaster|drywall|dry lining|(?<!external )insulation"
        r"|platrier|plaquiste|platrerie|isolation interieure",
        r"platrerie|cloison|(?:faux[ -]?)?plafonds?\b|doublage|isolation(?! thermique"
        r" (?:par l')?exter)|platre|plaques? de platre",
        ("4541", "45421141", "45421146", "45421152"),
    ),
    Trade(
        "joinery",
        "Joinery: wood, PVC, aluminium",
        r"joiner|cabinet ?maker|window fitter|glazier"
        r"|menuisier|menuiserie|agenceur|ebeniste|poseur de fenetres",
        r"menuiserie|agencement|fenetre|volets?\b|bardage bois"
        r"|portes (?:de garage|coupe|auto|inter|exter|sect|palier|blind|d'entree|et )"
        r"|porte (?:d'|auto|sect|coupe)"
        r"|mobilier (?:bois|sur mesure|fixe)|occultation|vitrerie|stores?\b|ebenisterie"
        r"|protections? solaires?",
        ("4542", "45441"),
    ),
    Trade(
        "masonry",
        "Masonry, structural work",
        r"mason|bricklay|structural work"
        r"|macon\b|macons\b|maconnerie|gros[ -]oeuvre|tailleur de pierre",
        r"maconnerie|gros[ -](?:oe|\?)uvre|beton arme|pierre de taille|genie civil"
        r"|reprises? structurelle|fondations?\b|taille de pierre|dallage",
        ("45223", "45262"),
    ),
    Trade(
        "roofing",
        "Roofing, waterproofing",
        r"roofer|roofing|waterproofing"
        r"|couvreur|couverture|zingueur|etancheur",
        r"couverture|zinguerie|etancheite|toiture|ardoise|tuile|bac acier",
        ("452612", "452614", "452619"),
    ),
    Trade(
        "carpentry",
        "Carpentry, timber frames",
        r"carpent|timber frame"
        r"|charpentier|charpente|ossature bois",
        r"charpente(?! metal)|ossature bois|structure bois",
        ("4526110", "45422"),
    ),
    Trade(
        "metalwork",
        "Locksmithing, metalwork",
        r"metalwork|locksmith|welder|blacksmith"
        r"|serrurier|metallier|metallerie|serrurerie|ferronnier|ferronnerie|chaudronnier"
        r"|soudeur",
        r"serrurerie|metallerie|ferronnerie|charpente metal|garde[ -]corps|clotures? metal"
        r"|structure metal|portails?\b",
        ("4542116", "4526240", "4534"),
    ),
    Trade(
        "facade",
        "Facades, external insulation",
        r"cladding|render|external insulation"
        r"|facadier|ravaleur|ravalement|facade",
        r"facade|ravalement|enduits? exterieur|isolation thermique (?:par l')?exter|ite\b"
        r"|bardage",
        ("45443", "45321", "4526267"),
    ),
    Trade(
        "earthworks",
        "Earthworks, roads, pipes",
        r"earthwork|groundwork|road ?work|paving|drainage"
        r"|terrassier|terrassement|travaux publics|vrd\b|voirie|canalisateur|paveur",
        r"terrassement|voirie|v\.?r\.?d\b|reseaux? (?:humide|divers|sec|d'eau|d'ass|eu\b|ep\b)"
        r"|enrobe|assainissement|canalisation|chaussee|trottoir|amenagements? exterieur"
        r"|eau potable|pavage|bordure",
        ("4511", "4523"),
    ),
    Trade(
        "landscaping",
        "Green spaces, landscaping",
        r"landscap|garden|green spaces|tree surgeon"
        r"|paysagiste|jardinier|espaces? verts?|elagueur|elagage|paysage",
        r"espaces? verts?|paysag|plantation|elagage|abattage d'arbre|engazonnement|tonte"
        r"|vegetalis|fauchage|debroussaill",
        ("451127", "773", "77211"),
    ),
    Trade(
        "demolition",
        "Demolition, asbestos removal",
        r"asbestos removal|dismantl"
        r"|demolisseur|demolition|desamiantage|desamianteur|curage",
        r"demolition|deconstruction|desamiantage|curage|deplombage|depose\b|retrait d'amiante"
        r"|amiante",
        ("45110", "45111", "45262660"),
    ),
    Trade(
        "cleaning",
        "Cleaning of premises",
        r"clean"
        r"|nettoyage|proprete|agent d'entretien|laveur de vitres",
        r"nettoyage|menage|proprete|vitrerie et|lavage des vitres|bionettoyage",
        ("909",),
    ),
)
# Lifts, sprinklers, playgrounds: the code is near the one of a trade, the work is not.
OTHER_WORK = ("45313", "45343", "45112723", "45111291", "45262220", "45223800")
BY_SLUG = {trade.slug: trade for trade in TRADES}
_PEOPLE = {t.slug: re.compile(rf"\b(?:{t.people})\w*") for t in TRADES}
_WORKS = {t.slug: re.compile(rf"\b(?:{t.works})") for t in TRADES}
_CLEANING = re.compile(r"\bnettoyage (?:d(?:e|es|u|ifficilement)\b|d'|et entretien)")


@dataclass(frozen=True)
class Match:
    """Why a text is of a trade."""

    # "title", "text" or "code".
    by: str
    # The words of the notice, or its code.
    evidence: str


def found_in(text: str) -> dict[str, str]:
    """The trades that a text of a buyer names, each with its first words."""
    known = plain(text)
    if cleaning := _CLEANING.search(known):
        # Windows, toilets or solar panels: what is cleaned is not another trade.
        return {"cleaning": cleaning[0]}
    found = {slug: pattern.search(known) for slug, pattern in _WORKS.items()}
    return {slug: match[0] for slug, match in found.items() if match}


def named_by(text: str) -> dict[str, str]:
    """The trades that somebody says he has, in his order, with the words that say so."""
    known = plain(text)
    found = [(slug, p.search(known)) for slug, p in _PEOPLE.items()]
    matches = sorted(
        ((match.start(), slug, match[0]) for slug, match in found if match)
    )
    return {slug: words for _, slug, words in matches}


def coded(codes: list[str]) -> dict[str, str]:
    """The trades of CPV codes, the most precise prefix first."""
    found: dict[str, str] = {}
    for code in codes:
        if code.startswith(OTHER_WORK):
            continue
        best = 0
        slugs: list[str] = []
        for trade in TRADES:
            size = max((len(p) for p in trade.cpv if code.startswith(p)), default=0)
            if size and size >= best:
                slugs = [*(slugs if size == best else []), trade.slug]
                best = size
        for slug in slugs:
            found.setdefault(slug, code)
    return found


def trades_of(title: str, text: str, codes: list[str]) -> dict[str, Match]:
    """The trades of a lot, or of a contract without lots."""
    if by_title := found_in(title):
        return {slug: Match("title", words) for slug, words in by_title.items()}
    if by_code := coded(codes):
        return {slug: Match("code", code) for slug, code in by_code.items()}
    return {slug: Match("text", words) for slug, words in found_in(text).items()}
