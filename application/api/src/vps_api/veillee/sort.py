# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Sorts the notices for a firm. There is no score: each notice gets findings, and each
finding says what it read and where.

A finding is `out` (the notice is left out), `ask` (somebody must answer a question first),
`note` (good to know, and nothing is held against the notice), or `ok`. A notice without
`out` nor `ask` is worth an evening. The reading is done lot by lot: a small firm answers for
one lot, and the title of the notice rarely names it.
"""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Literal

from pydantic import BaseModel

from vps_api.veillee.places import Spot, find, kilometres, spots
from vps_api.veillee.profile import Profile
from vps_api.veillee.trades import BY_SLUG, Match, trades_of
from vps_api.veillee.words import french_of, plain
from vps_bdd.models.veillee import Content, Lot, Place

# Fewer whole days than this is too late, and fewer than that is short.
LATE = 3
SHORT = 8
# How much further than the radius a notice is still worth a mention.
WIDER = 1.5
# The worst finding decides.
Level = Literal["ok", "note", "ask", "out"]
WEIGHTS: dict[str, int] = {"ok": 0, "note": 1, "ask": 2, "out": 3}


class Finding(BaseModel):
    """The page turns the code and the values into a sentence."""

    code: str
    level: Level
    values: dict[str, str | int] = {}
    # The words of the notice, never changed.
    quote: str = ""


class Task(BaseModel):
    """Something to prepare. Without a quote, it is usual, but the notice does not say it."""

    code: str
    quote: str = ""


class LotShown(BaseModel):
    number: str
    title: str
    amount: int | None
    mine: bool


class Sorted(BaseModel):
    id: str
    title: str
    buyer: str
    published: date
    deadline: datetime
    days: int
    group: Literal["evening", "ask", "out"]
    # The first reason to leave it out, and whether it is the only one.
    reason: str = ""
    near: bool = False
    kilometres: int | None = None
    findings: list[Finding]
    tasks: list[Task] = []
    lots: list[LotShown] = []
    documents: str = ""
    new: bool = False
    choice: str = ""


@dataclass(frozen=True)
class Open:
    """A notice, as the database or the example gives it."""

    id: str
    title: str
    buyer: str
    published: date
    deadline: datetime
    departments: list[str]
    content: Content
    corrections: list[dict[str, Any]]
    new: bool = False


@dataclass(frozen=True)
class Part:
    """A lot of the trade, or the whole contract when it has no lots."""

    lot: Lot | None
    mine: dict[str, Match]
    others: list[str]


_QUALIFICATION = re.compile(
    r"qualibat|qualifelec|qualipac|quali'?pv|qualibois|qualisol|qualigaz|qualipaysage"
    r"|qualipropre|certibat|\brge\b|\bss ?[34]\b|opqibi"
)
_LOTS = re.compile(r"\blots? (?:n ?° ?)?(\d{1,3}[a-z]?)\b")
_AGAIN = re.compile(
    r"relance|infructueu|insuffisance de concurrence|absence d'offre|declare sans suite"
)
_OPTIONAL = re.compile(r"non obligatoire|pas obligatoire|facultati|n'est pas|conseille")
_MONTHS = [
    plain(month)
    for month in (
        "janvier",
        "février",
        "mars",
        "avril",
        "mai",
        "juin",
        "juillet",
        "août",
        "septembre",
        "octobre",
        "novembre",
        "décembre",
    )
]
_DATE = re.compile(
    rf"\b(\d{{1,2}})(?:er)?(?:[/.](\d{{1,2}})[/.]| ({'|'.join(_MONTHS)}) )(20\d{{2}})\b"
)
_SENTENCES = re.compile(r"[^.;\n]+")
_MENTIONS = (
    (
        "references",
        r"references|travaux executes|travaux similaires|liste des (?:principa|trav)",
    ),
    ("turnover", r"chiffres? d'affaires"),
    ("insurance", r"assurance|decennale"),
    ("staff", r"effectif|titres d'etudes"),
    ("tools", r"outillage|materiel et"),
)


def dates_in(text: str) -> list[date]:
    found = []
    for day, month, name, year in _DATE.findall(plain(text)):
        number = int(month) if month else _MONTHS.index(name) + 1
        try:
            found.append(date(int(year), number, int(day)))
        except ValueError:
            continue
    return found


def parts_of(notice: Open, profile: Profile) -> list[Part]:
    """The lots of the trade. Without lots, the whole contract is one."""
    content = notice.content
    lots: list[Lot | None] = [*content["lots"]] or [None]
    found = []
    for lot in lots:
        match = (
            trades_of(lot["title"], lot["text"], lot["cpv"])
            if lot
            else trades_of(notice.title, content["text"], content["cpv"])
        )
        mine = {slug: match[slug] for slug in profile.trades if slug in match}
        if mine:
            others = [BY_SLUG[s].label for s in match if s not in profile.trades]
            found.append(Part(lot, mine, others))
    return found


def _trade(notice: Open, parts: list[Part]) -> list[Finding]:
    content = notice.content
    if not parts:
        count = len(content["lots"])
        return [Finding(code="trade-none", level="out", values={"lots": count})]
    findings = []
    # A lot of the trade alone is better than one that is shared with others.
    alone = [part for part in parts if not part.others]
    for part in alone or parts:
        match = next(iter(part.mine.values()))
        name = part.lot["title"] if part.lot else notice.title
        number = part.lot["number"] if part.lot else ""
        trade = "; ".join(BY_SLUG[slug].label for slug in part.mine)
        values: dict[str, str | int] = {"lot": number, "title": name, "trade": trade}
        if not part.lot and (match.by == "text" or len(part.others) >= 3):
            findings.append(
                Finding(
                    code="trade-whole",
                    level="out",
                    values={**values, "others": "; ".join(part.others)},
                    quote=match.evidence,
                )
            )
        elif match.by != "title":
            values["by"] = match.by
            findings.append(
                Finding(
                    code="trade-unsure",
                    level="ask",
                    values=values,
                    quote=match.evidence,
                )
            )
        elif part.others:
            findings.append(
                Finding(
                    code="trade-shared",
                    level="ask",
                    values={**values, "others": "; ".join(part.others)},
                    quote=name,
                )
            )
        else:
            findings.append(
                Finding(code="trade-named", level="ok", values=values, quote=name)
            )
    best = min(WEIGHTS[finding.level] for finding in findings)
    return [f for f in findings if WEIGHTS[f.level] == best][:6]


def _refused(notice: Open, parts: list[Part], profile: Profile) -> list[Finding]:
    """What the firm does not want. In a title, it is what the work is about. Further in the
    text it may only be the context, so it is a question."""
    titles = [notice.title, *(part.lot["title"] for part in parts if part.lot)]
    texts = [notice.content["text"], *(part.lot["text"] for part in parts if part.lot)]
    places: tuple[tuple[Level, list[str]], ...] = (
        ("out", titles),
        ("ask", [s.strip() for text in texts for s in _SENTENCES.findall(text)]),
    )
    for level, sentences in places:
        for word in profile.refused:
            pattern = french_of(word)
            for sentence in sentences:
                if re.search(rf"\b{pattern}", plain(sentence)):
                    code = "refused" if level == "out" else "refused-maybe"
                    values: dict[str, str | int] = {"word": word}
                    quote = sentence[:300]
                    return [Finding(code=code, level=level, values=values, quote=quote)]
    return []


def _place(
    notice: Open, parts: list[Part], profile: Profile, centre: Spot
) -> tuple[list[Finding], int | None]:
    """How far the work is: the place of the lot, of the contract, or else of the buyer."""
    content = notice.content
    candidates: list[tuple[str, Place]] = [
        ("site", part.lot["place"]) for part in parts if part.lot
    ]
    candidates += [("site", content["place"]), ("buyer", content["buyer"])]
    for kind, place in candidates:
        spot = find(place["postcode"], place["text"], notice.departments)
        if not spot:
            continue
        distance = kilometres(centre, spot)
        far = distance > profile.radius
        # The buyer may be far from its own works: a region, a landlord.
        level: Level = "ok" if not far else "out" if kind == "site" else "ask"
        if kind == "buyer" and far and distance > WIDER * profile.radius:
            level = "out"
        finding = Finding(
            code=f"place-{kind}",
            level=level,
            values={"kilometres": distance, "radius": profile.radius},
            quote=place["text"],
        )
        return [finding], distance
    values: dict[str, str | int] = {"departments": ", ".join(notice.departments[:8])}
    quote = content["place"]["text"]
    return [
        Finding(code="place-unknown", level="ask", values=values, quote=quote)
    ], None


def _deadline(notice: Open, now: datetime) -> tuple[list[Finding], int]:
    days = int((notice.deadline - now).total_seconds() // 86400)
    values: dict[str, str | int] = {"days": max(0, days)}
    level: Level = "out" if days < LATE else "ask" if days < SHORT else "ok"
    findings = [Finding(code="deadline", level=level, values=values)]
    for correction in notice.corrections[-3:]:
        latest = str(correction.get("latest") or "")
        later = latest > notice.deadline.date().isoformat()
        if later and level != "ok":
            # The new date is in a sentence: a person reads it better than a rule.
            findings[0] = Finding(code="deadline-moved", level="ask", values=values)
        findings.append(
            Finding(
                code="corrected",
                level="ask" if later and level != "ok" else "note",
                values={"notice": str(correction.get("notice", ""))},
                quote=str(correction.get("text", ""))[:600],
            )
        )
    return findings, max(0, days)


def _yearly(amount: int, months: int | None) -> int:
    return round(amount * 12 / months) if months and months > 12 else amount


def _size(notice: Open, parts: list[Part], profile: Profile) -> list[Finding]:
    """What the work weighs in a year of the firm."""
    content = notice.content
    known = [
        (part.lot["amount"], part.lot["months"] or content["months"])
        for part in parts
        if part.lot and part.lot["amount"]
    ]
    whole = not any(part.lot for part in parts)
    if known:
        # The smallest lot of the trade: nobody has to answer for all of them.
        amount, months = min(known, key=lambda k: _yearly(k[0] or 0, k[1]))
    elif whole and content["amount"]:
        amount, months = content["amount"], content["months"]
    else:
        total = content["amount"]
        values: dict[str, str | int] = {"lots": len(content["lots"])}
        if total:
            values["total"] = total
        return [Finding(code="size-unknown", level="note", values=values)]
    yearly = _yearly(amount or 0, months)
    values = {"amount": amount or 0, "yearly": yearly, "months": months or 0}
    if not profile.turnover:
        return [Finding(code="size-alone", level="note", values=values)]
    share = round(100 * yearly / profile.turnover)
    values |= {"share": share, "turnover": profile.turnover}
    if share > 100:
        return [Finding(code="size-out", level="out", values=values)]
    if share > 50:
        return [Finding(code="size-heavy", level="ask", values=values)]
    return [Finding(code="size", level="ok", values=values)]


def _qualification(notice: Open, parts: list[Part], profile: Profile) -> list[Finding]:
    """A certificate that the notice names for this trade, and that the firm did not say."""
    mine = {part.lot["number"].lower() for part in parts if part.lot}
    owned = [plain(q) for q in profile.qualifications]
    for text in notice.content["capacity"]:
        for sentence in re.split(r"[;\n]|\. ", text):
            known = plain(sentence)
            if not _QUALIFICATION.search(known):
                continue
            about = trades_of(sentence, "", [])
            lots = {number.lstrip("0") for number in _LOTS.findall(known)}
            if about and not set(about) & set(profile.trades):
                continue
            if mine and lots and not lots & mine:
                continue
            has = any(q in known for q in owned)
            return [
                Finding(
                    code="qualification-owned" if has else "qualification",
                    level="ok" if has else "ask",
                    quote=sentence.strip()[:400],
                )
            ]
    return []


def _procedure(notice: Open, parts: list[Part], now: datetime) -> list[Finding]:
    content = notice.content
    findings = []
    # Some buyers only say it in the title of a lot.
    lots = [part.lot["title"] for part in parts if part.lot]
    if content["reserved"] or (
        lots and all("marche reserve" in plain(title) for title in lots)
    ):
        findings.append(Finding(code="reserved", level="out"))
    if content["restricted"]:
        findings.append(Finding(code="restricted", level="ask"))
    if content["framework"]:
        findings.append(Finding(code="framework", level="note"))
    if must_visit(content["visit"]):
        days = dates_in(content["visit"])
        gone = bool(days) and max(days) < now.date()
        findings.append(
            Finding(
                code="visit-gone" if gone else "visit",
                level="ask" if gone else "note",
                quote=content["visit"],
            )
        )
    for text in (notice.title, content["text"]):
        for sentence in _SENTENCES.findall(text):
            if _AGAIN.search(plain(sentence)):
                quote = sentence.strip()[:300]
                return [*findings, Finding(code="again", level="ok", quote=quote)]
    return findings


def must_visit(visit: str) -> bool:
    known = plain(visit)
    return "obligatoire" in known and not _OPTIONAL.search(known)


def tasks_of(notice: Open) -> list[Task]:
    """What to prepare, in the order in which it is useful."""
    content = notice.content
    tasks = [Task(code="rules")]
    if content["visit"]:
        code = "visit" if must_visit(content["visit"]) else "visit-maybe"
        tasks.append(Task(code=code, quote=content["visit"]))
    tasks.append(Task(code="candidate"))
    sentences = [s.strip() for text in content["capacity"] for s in text.split("\n")]
    for code, pattern in _MENTIONS:
        quote = next((s for s in sentences if re.search(pattern, plain(s))), "")
        if quote:
            tasks.append(Task(code=code, quote=quote[:400]))
    criteria = content["criteria"]
    technical = re.search(r"techni|memoire|methodolog", plain(criteria))
    tasks.append(Task(code="method", quote=criteria[:600] if technical else ""))
    price_only = criteria and "prix" in plain(criteria) and not technical
    tasks.append(Task(code="price", quote=criteria[:600] if price_only else ""))
    tasks.append(Task(code="send"))
    return tasks


def sort_one(notice: Open, profile: Profile, centre: Spot, now: datetime) -> Sorted:
    parts = parts_of(notice, profile)
    trade = _trade(notice, parts)
    place, distance = _place(notice, parts, profile, centre)
    deadline, days = _deadline(notice, now)
    findings = [*trade, *place, *deadline]
    if parts:
        findings += _refused(notice, parts, profile)
        findings += _size(notice, parts, profile)
        findings += _qualification(notice, parts, profile)
    findings += _procedure(notice, parts, now)
    out = [finding for finding in findings if finding.level == "out"]
    group: Literal["evening", "ask", "out"] = "evening"
    if out:
        group = "out"
    elif any(finding.level == "ask" for finding in findings):
        group = "ask"
    mine = {id(part.lot) for part in parts}
    causes = {finding.code for finding in out}
    return Sorted(
        id=notice.id,
        title=notice.title,
        buyer=notice.buyer,
        published=notice.published,
        deadline=notice.deadline,
        days=days,
        group=group,
        reason=out[0].code if out else "",
        near=len(causes) == 1
        and not causes & {"trade-none", "reserved"}
        and (distance or 0) <= WIDER * profile.radius,
        kilometres=distance,
        findings=findings,
        tasks=[] if out else tasks_of(notice),
        lots=[
            LotShown(
                number=lot["number"],
                title=lot["title"],
                amount=lot["amount"],
                mine=id(lot) in mine,
            )
            for lot in notice.content["lots"]
        ],
        documents=notice.content["documents"],
        new=notice.new,
    )


def once(notices: Iterable[Open]) -> list[Open]:
    """Some buyers send the same notice twice: the last one is kept."""
    kept: dict[tuple[str, str, tuple[str, ...]], Open] = {}
    for notice in sorted(notices, key=lambda n: (n.published, n.id)):
        lots = tuple(lot["title"] for lot in notice.content["lots"])
        kept[plain(notice.buyer), plain(notice.title), lots] = notice
    return list(kept.values())


class Stage(BaseModel):
    """How many notices were left, after each question."""

    code: str
    count: int


class Answer(BaseModel):
    """The whole sorting, with the count of everything that was left out."""

    stages: list[Stage]
    evening: list[Sorted]
    ask: list[Sorted]
    # Left out for one reason only: the firm may change its mind.
    near: list[Sorted]
    # Of the notices in the area: how many for each reason.
    reasons: dict[str, int]
    # Some of the other ones, so that anybody can check them.
    others: list[Sorted]


MAX_NEAR = 30
MAX_OTHERS = 60


def sort_all(
    notices: Iterable[Open],
    profile: Profile,
    everywhere: int,
    now: datetime | None = None,
) -> Answer:
    """Sorts the notices of the area. `everywhere` counts the open ones of the country."""
    now = now or datetime.now(UTC)
    centre = spots()[profile.postcode]
    done = [sort_one(notice, profile, centre, now) for notice in once(notices)]
    out = [item for item in done if item.group == "out"]
    # What is too far and not of the trade was never in the area.
    around = [item for item in done if not _has(item, "place")]
    of_trade = [item for item in around if not _has(item, "trade")]
    evening = [item for item in done if item.group == "evening"]
    ask = [item for item in done if item.group == "ask"]

    def soonest(item: Sorted) -> tuple[datetime, str]:
        return item.deadline, item.id

    near = sorted(
        (item for item in out if item.near),
        key=lambda item: (item.kilometres or 0, *soonest(item)),
    )
    shown = {item.id for item in near[:MAX_NEAR]}
    reasons = Counter(item.reason for item in around if item.group == "out")
    others = [item for item in around if item.group == "out" and item.id not in shown]
    return Answer(
        stages=[
            Stage(code="open", count=max(everywhere, len(done))),
            Stage(code="area", count=len(around)),
            Stage(code="trade", count=len(of_trade)),
            Stage(code="possible", count=len(evening) + len(ask)),
            Stage(code="evening", count=len(evening)),
        ],
        evening=sorted(evening, key=soonest),
        ask=sorted(ask, key=soonest),
        near=near[:MAX_NEAR],
        reasons=dict(reasons.most_common()),
        others=sorted(others, key=soonest)[:MAX_OTHERS],
    )


def _has(item: Sorted, start: str) -> bool:
    return any(f.level == "out" and f.code.startswith(start) for f in item.findings)
