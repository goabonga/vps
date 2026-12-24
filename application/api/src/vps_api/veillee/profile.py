# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What somebody says of a firm, in plain words, and what the sorting understands of it.

"I am a plumber in Rennes, €400,000 turnover, up to 40 km." French is understood too. Each
thing that is understood comes with the words that say it, so that the page can show them and
let them be corrected. What is not said is not guessed: it is supposed, and says so.
"""

import re
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from vps_api.veillee.places import Town, same_name, spots, towns
from vps_api.veillee.trades import BY_SLUG, found_in, named_by
from vps_api.veillee.words import plain

MAX_TEXT = 1500
DEFAULT_RADIUS = 40

# No character that nobody sees: PostgreSQL refuses some of them.
VISIBLE = r"^[^\x00-\x1f\x7f-\x9f]*$"
Word = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=3, max_length=40, pattern=VISIBLE
    ),
]


def _known(slug: str) -> str:
    if slug not in BY_SLUG:
        raise ValueError("this trade is unknown")
    return slug


Slug = Annotated[str, StringConstraints(max_length=40), AfterValidator(_known)]


def _on_the_map(postcode: str) -> str:
    if postcode not in spots():
        raise ValueError("this postal code is unknown")
    return postcode


class Profile(BaseModel):
    """What the notices are sorted with. There is no name of a firm, nor of a person."""

    model_config = ConfigDict(extra="forbid")

    trades: Annotated[list[Slug], Field(min_length=1, max_length=6)]
    postcode: Annotated[str, AfterValidator(_on_the_map)]
    town: Annotated[str, StringConstraints(max_length=80, pattern=VISIBLE)] = ""
    radius: Annotated[int, Field(ge=5, le=200)] = DEFAULT_RADIUS
    turnover: Annotated[int | None, Field(ge=1000, le=100_000_000)] = None
    qualifications: Annotated[list[Word], Field(max_length=15)] = []
    refused: Annotated[list[Word], Field(max_length=10)] = []


class Understood(BaseModel):
    """A profile that may be incomplete, with the words of each part."""

    trades: list[str] = []
    postcode: str = ""
    town: str = ""
    radius: int = DEFAULT_RADIUS
    turnover: int | None = None
    qualifications: list[str] = []
    refused: list[str] = []
    # The words that say each part: a part without words is supposed, or missing.
    said: dict[str, str] = {}
    # Other towns of the same name: "Saint-Denis (974)".
    namesakes: list[dict[str, str]] = []


# "€480,000", "480 000 €", "1.2 million euros", "85k€".
_MONEY = re.compile(
    r"(€ ?|\beur )?\b(\d{1,3}(?:[ .,]\d{3})+(?!\d)|\d+(?:[.,]\d+)?) ?"
    r"(millions?|m€|m d'euros?|m\b|k€|k\b|ke\b|mille|thousand|keuros?|€|euros?|eur\b)?"
)
_RADIUS = re.compile(r"\b(\d{1,3}) ?(?:km|kilomet(?:re|er)s?|bornes)\b")
_POSTCODE = re.compile(r"\b(\d{5})\b(?! ?(?:€|euro|k))")
_DEPARTMENT = re.compile(
    r"\((\d{2,3}|2[ab])\)|\b(?:dans l[ea]|in the|department) (\d{2,3}|2[ab])\b"
)
_QUALIFICATION = re.compile(
    r"\bqualibat(?: (?:rge|\d{4}))*|\bqualifelec\b|\bqualipac\b|\bqualisol\b|\bqualibois\b"
    r"|\bqualipv\b|\bqualigaz\b|\bqualipaysage\b|\brge\b|\bss ?[34]\b|\bqualipropre\b"
    r"|\bcertibat\b|\beco artisan\b|\bopqibi\b"
)
_REFUSAL = re.compile(
    r"\b(?:pas d[e']|pas l[ea]s?|sauf|jamais d[e']|ni"
    r"|(?:no|not|never|without|except|nor)\b(?! (?:more|further|beyond)\b))"
    r" ?([^,.;:()\n]{3,60})"
)
# The words before the name of a town.
_BEFORE = {
    "in",
    "near",
    "around",
    "at",
    "from",
    "outside",
    "a",
    "au",
    "sur",
    "de",
    "vers",
    "pres",
    "autour",
    "chez",
    "secteur",
    "la",
    "le",
}


def _money(text: str) -> tuple[int, str] | None:
    """The turnover is the largest amount: the others are contracts."""
    best: tuple[int, str] | None = None
    for match in _MONEY.finditer(text):
        sign, digits, unit = match[1], match[2], match[3] or ""
        if not sign and unit in ("", "m"):
            continue
        if re.fullmatch(r"\d{1,3}(?:[ .,]\d{3})+", digits):
            amount = float(re.sub(r"[ .,]", "", digits))
        else:
            amount = float(digits.replace(",", "."))
        if unit.startswith(("million", "m€", "m d")) or unit == "m":
            amount *= 1_000_000
        elif unit.startswith(("k", "mille", "thousand")):
            amount *= 1000
        if 1000 <= amount <= 100_000_000 and (best is None or amount > best[0]):
            best = int(amount), match[0].strip()
    return best


def _town(text: str) -> tuple[Town, tuple[Town, ...], str] | None:
    """The longest name of a town, first after a word such as "in" or "près de"."""
    words = re.findall(r"[a-z0-9]+", same_name(text))
    best: tuple[tuple[int, int, int], tuple[Town, ...], str] | None = None
    for start in range(len(words)):
        for size in range(min(6, len(words) - start), 0, -1):
            name = " ".join(words[start : start + size])
            same = towns().get(name)
            if not same:
                continue
            introduced = start > 0 and words[start - 1] in _BEFORE
            # "Trois" is a number and "Sens" a meaning: a word that is also a town needs to be introduced.
            if introduced or start == 0 and len(words) == size:
                score = (1, size, same[0].people)
                if best is None or score > best[0]:
                    best = score, same, name
            break
    if best is None:
        return None
    return best[1][0], best[1][1:], best[2]


def _largest_of(department: str) -> Town | None:
    candidates = [
        town
        for same in towns().values()
        for town in same
        if town.department == department
    ]
    return max(candidates, key=lambda town: town.people, default=None)


def understand(text: str) -> Understood:
    known = plain(text[:MAX_TEXT])
    result = Understood()
    said = result.said

    # What is refused must not be taken for a trade: "no painting".
    refusals = [
        part.strip()
        for match in _REFUSAL.finditer(known)
        for part in re.split(
            r"\bni (?:de |d')?|\bet (?:pas )?(?:de |d')?|\bou |\b(?:n?or|and)\b (?:no )?",
            match[1],
        )
    ]
    refusals = [
        re.sub(
            r"^(?:(?:(?:les?|la|des?|du|do|doing|any|the|for|in|on) )+|[ld]')", "", part
        ).strip()[:40]
        for part in refusals
    ]
    result.refused = list(
        dict.fromkeys(
            part
            for part in refusals
            if len(part) >= 3 and not re.search(r"\d|\bplus\b|\bloin\b", part)
        )
    )[:10]
    if result.refused:
        said["refused"] = ", ".join(result.refused)
    rest = _REFUSAL.sub(" , ", known)

    named = named_by(rest) or found_in(rest)
    result.trades = list(named)[:6]
    if named:
        said["trades"] = ", ".join(named[slug] for slug in result.trades)

    if match := _RADIUS.search(rest):
        result.radius = min(200, max(5, int(match[1])))
        said["radius"] = match[0]

    if money := _money(rest):
        result.turnover, said["turnover"] = money

    found = [match[0].strip() for match in _QUALIFICATION.finditer(rest)]
    result.qualifications = [_shown(q) for q in dict.fromkeys(found)][:15]
    if found:
        said["qualifications"] = ", ".join(result.qualifications)

    _where(rest, result)
    return result


def _shown(qualification: str) -> str:
    if qualification.startswith(("rge", "ss", "opq")):
        return qualification.upper().replace(" ", "")
    return qualification.capitalize().replace(" rge", " RGE")


def _where(text: str, result: Understood) -> None:
    for match in _POSTCODE.finditer(text):
        if spot := spots().get(match[1]):
            result.postcode, result.said["postcode"] = match[1], match[1]
            result.town = spot.towns[0][0] if spot.towns else ""
            return
    department = _DEPARTMENT.search(text)
    wanted = (department[1] or department[2]).upper() if department else ""
    if found := _town(text):
        town, others, words = found
        for other in others:
            if other.department == wanted:
                town = other
        result.postcode, result.town = town.postcode, town.name
        result.said["postcode"] = words
        if not wanted:
            result.namesakes = [
                {
                    "town": other.name,
                    "postcode": other.postcode,
                    "department": other.department,
                }
                for other in others[:5]
            ]
    elif wanted and (largest := _largest_of(wanted)):
        # A department has no middle where people live: its largest town will do.
        result.postcode, result.town = largest.postcode, largest.name
        result.said["postcode"] = f"department {wanted}"
