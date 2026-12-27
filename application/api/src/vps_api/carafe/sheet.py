# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""Makes the sheet of a distribution network from its published results.

A network is what the official control calls a distribution unit: the pipes where the water is
held to be the same. Its samples are taken in it, or in a plant upstream that only gives it a
part of its water. What a plant sends and what comes out of a tap are never mixed here.
"""

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from itertools import groupby
from typing import Any, Literal

from pydantic import BaseModel

from vps_api.carafe.names import english
from vps_api.carafe.reading import (
    Bound,
    Kind,
    Verdict,
    compare,
    read_bound,
    read_result,
)

# Bump it when the sheet of the same results changes: the ones that are kept are made again.
READING = 1

Threshold = Literal["limit", "reference"]
THRESHOLDS: tuple[Threshold, Threshold] = ("limit", "reference")
# What the official control says of a sample: compliant, not, under a derogation, not looked at.
Flag = Literal["C", "N", "D", "S", ""]

CONCLUSIONS = 40
# How many results the chart shows, out of a limit or only of a reference.
SERIES = 400
REFERENCE_SERIES = 120

# What people ask about first, by the codes of the national database. The sheet says so when
# one of them was not looked for.
WATCHED: dict[str, tuple[str, ...]] = {
    "ecoli": ("ECOLI", "ECO_NPP", "ECOL_MP"),
    "enterococci": ("STRF", "STRL", "STRNPPE"),
    "nitrates": ("NO3",),
    "pesticides": ("PESTOT",),
    "pfas": ("SPFAS",),
    "lead": ("PB",),
    "vinyl_chloride": ("CLVYL",),
    "arsenic": ("AS",),
    "trihalomethanes": ("THM4",),
    "bromates": ("BRATE",),
    "perchlorate": ("PCLAT",),
    "tfa": ("TFA",),
}


# The French words of a conclusion about who may use the water, and for what. The published texts
# are cut in the middle of words, so they are read without their spaces.
MENTIONS = {
    "infants": r"nourrisson|biberon",
    "pregnancy": r"femmesenceintes",
    "vulnerable": r"populationssensibles",
    "bottled": r"embouteill",
    "boiling": r"bullition|bouillir",
    "advice": r"conseillée?aux|laissercouler|conseillédene",
    "restriction": r"restriction",
    "ban": r"interdi[ct]|impropre|nepas(?:utiliser|consommer)"
    r"|ne(?:doit|peut)pas[eê]tre(?:utilis|consomm)",
    "food": r"usagesalimentaires",
}
# "It did not need a restriction".
UNNEEDED = re.compile(r"pasn[eé]cessit[eé](?:de|une)?(?:la)?restriction")


def mentions(conclusion: str) -> list[str]:
    """What a conclusion says of the use of the water: an advice, a restriction, or its end.

    Water that respects every limit may come with one, for example for infants.
    """
    text = UNNEEDED.sub("", "".join(conclusion.split()).lower())
    return [topic for topic, words in MENTIONS.items() if re.search(words, text)]


@dataclass(frozen=True, slots=True)
class Sample:
    id: str
    day: date
    # The plant upstream, or empty in the network itself.
    plant: str
    town: str
    conclusion: str
    operator: str
    # Germs then chemistry, for the limits then for the references.
    flags: tuple[Flag, Flag, Flag, Flag]


@dataclass(frozen=True, slots=True)
class Measure:
    sample: Sample
    code: str
    name: str
    text: str
    unit: str
    kind: Kind
    number: float | None
    limit: Bound | None
    reference: Bound | None
    limit_verdict: Verdict
    reference_verdict: Verdict

    def verdict(self, threshold: Threshold) -> Verdict:
        return self.limit_verdict if threshold == "limit" else self.reference_verdict

    def bound(self, threshold: Threshold) -> Bound | None:
        return self.limit if threshold == "limit" else self.reference


class Unreadable(ValueError):
    """The answer of the source has not the expected form."""


def words(row: Mapping[str, Any], key: str, size: int = 200) -> str:
    value = row.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise Unreadable(f"{key} is not a text")
    # PostgreSQL refuses this character.
    return value.replace("\0", "").strip()[:size]


def flag(row: Mapping[str, Any], key: str) -> Flag:
    match words(row, key):
        case "C":
            return "C"
        case "N":
            return "N"
        case "D":
            return "D"
        case "S":
            return "S"
    return ""


class Results:
    """The results of one network, read as they arrive and kept in a small form."""

    def __init__(self, network: str) -> None:
        self.network = network
        self.samples: dict[str, Sample] = {}
        self.measures: dict[tuple[str, str, str], Measure] = {}
        # The plants by code: their name, and the part of the water that they give.
        self.plants: dict[str, tuple[str, str]] = {}
        self.name = ""

    def add(self, rows: Iterable[Any]) -> None:
        for row in rows:
            if not isinstance(row, dict):
                raise Unreadable("a result is not an object")
            self.add_one(row)

    def add_one(self, row: Mapping[str, Any]) -> None:
        sample = self.sample(row)
        coded = row.get("resultat_numerique")
        if not isinstance(coded, int | float):
            coded = None
        text, unit = words(row, "resultat_alphanumerique"), words(row, "libelle_unite")
        result = read_result(text, coded)
        limit = read_bound(words(row, "limite_qualite_parametre"))
        reference = read_bound(words(row, "reference_qualite_parametre"))
        code = words(row, "code_parametre_se", 20)
        measure = Measure(
            sample=sample,
            code=code,
            name=words(row, "libelle_parametre") or code,
            text=text,
            unit="" if unit == "SANS OBJET" else unit,
            kind=result.kind,
            number=result.number,
            limit=limit,
            reference=reference,
            limit_verdict=compare(result, limit, unit),
            reference_verdict=compare(result, reference, unit),
        )
        # The same substance may be measured in the field and in the laboratory.
        self.measures[sample.id, code, words(row, "code_lieu_analyse", 5)] = measure

    def sample(self, row: Mapping[str, Any]) -> Sample:
        id = words(row, "code_prelevement", 20)
        if known := self.samples.get(id):
            return known
        try:
            day = date.fromisoformat(words(row, "date_prelevement", 10))
        except ValueError as error:
            raise Unreadable("a sample has no date") from error
        plant = words(row, "code_installation_amont", 20)
        if plant == self.network:
            plant = ""
        self.read_networks(row, plant)
        keys = ("limites_bact", "limites_pc", "references_bact", "references_pc")
        germs, chemistry, germs_reference, chemistry_reference = (
            flag(row, f"conformite_{key}_prelevement") for key in keys
        )
        sample = self.samples[id] = Sample(
            id=id,
            day=day,
            plant=plant,
            town=words(row, "nom_commune"),
            conclusion=words(row, "conclusion_conformite_prelevement", 3000),
            operator=words(row, "nom_distributeur"),
            flags=(germs, chemistry, germs_reference, chemistry_reference),
        )
        return sample

    def read_networks(self, row: Mapping[str, Any], plant: str) -> None:
        share = ""
        networks = row.get("reseaux")
        for network in networks if isinstance(networks, list) else []:
            if isinstance(network, dict) and network.get("code") == self.network:
                self.name = self.name or words(network, "nom")
                share = share or words(network, "debit", 20)
        if plant:
            name = words(row, "nom_installation_amont")
            self.plants.setdefault(plant, (name or plant, share))

    def beyond(self) -> list[str]:
        """The substances that went out of a threshold, the limits first."""
        found: dict[str, int] = {}
        for measure in self.measures.values():
            if measure.limit_verdict == "above":
                found[measure.code] = 0
            elif measure.reference_verdict == "above":
                found.setdefault(measure.code, 1)
        return sorted(found, key=lambda code: (found[code], code))

    def unwatched(self) -> list[str]:
        """The codes of WATCHED that nobody looked for."""
        measured = {m.code for m in self.measures.values() if m.kind != "missing"}
        return [
            code
            for codes in WATCHED.values()
            if not measured.intersection(codes)
            for code in codes
        ]


class Point(BaseModel):
    """Where samples are taken: a plant, or the network when it has no name."""

    id: str
    name: str
    # The part of the water of the network that the plant gives, as published: "59 %".
    share: str
    samples: int
    last: date


class Conclusion(BaseModel):
    """A sample, with what the official control concluded, word for word."""

    id: str
    day: date
    point: str
    town: str
    # In French, word for word.
    text: str
    # The keys of MENTIONS that its words are about.
    mentions: list[str]
    flags: tuple[Flag, Flag, Flag, Flag]
    measures: int


class Reading(BaseModel):
    """The last result of a substance at a point."""

    point: str
    day: date
    text: str
    kind: Kind
    limit: Verdict
    reference: Verdict
    # Over the period: how many results, and how many gave a number or a presence.
    count: int
    quantified: int
    missing: int


class Dot(BaseModel):
    day: date
    point: str
    text: str
    kind: Kind
    number: float | None
    limit: Verdict
    reference: Verdict


class Episode(BaseModel):
    """From the first result out of a threshold to the first one that is back within it."""

    point: str
    threshold: Threshold
    first: date
    # The result before it was within. None: nothing earlier tells, it may be older.
    before: date | None
    # The last result out of the threshold.
    last: date
    # The first one back within it. None: no later result says so.
    back: date | None
    count: int
    # The furthest from what is allowed, as written.
    worst: str


class Change(BaseModel):
    """The threshold itself changed between two samples of a point."""

    point: str
    threshold: Threshold
    day: date
    before: str
    after: str


class Substance(BaseModel):
    code: str
    # The official one, in French, then ours, empty when there is none.
    name: str
    english: str
    unit: str
    # As a person reads them, and as numbers for the chart.
    limit: str
    reference: str
    limit_bound: Bound | None
    reference_bound: Bound | None
    readings: list[Reading]
    episodes: list[Episode]
    changes: list[Change]
    # Only for what went out of a threshold.
    series: list[Dot]


class Watched(BaseModel):
    """One of WATCHED: the code of the substance that answers it, None when nobody looked."""

    key: str
    code: str | None
    # Then, the last time that somebody did, since searched_from.
    older: Reading | None
    unit: str


class Sheet(BaseModel):
    code: str
    name: str
    operator: str
    # The days that the sheet covers, and the first one searched for what exceeded.
    first: date
    last: date
    searched_from: date
    samples: int
    points: list[Point]
    conclusions: list[Conclusion]
    # The last one that speaks of who may use the water, and for what.
    usage: Conclusion | None
    # How many samples of the period the official control found out of the limits, or not.
    outside_limits: int
    outside_references: int
    substances: list[Substance]
    watched: list[Watched]


def written(bound: Bound | None) -> str:
    """A threshold as a person reads it: "0.1 µg/L"."""
    if bound is None:
        return ""

    unit = "" if bound.unit == "SANS OBJET" else f" {bound.unit}"
    if bound.low is not None and bound.high is not None:
        return f"{bound.low:g} to {bound.high:g}{unit}"
    value = bound.high if bound.high is not None else bound.low
    return f"{value or 0:g}{unit}"


def distance(measure: Measure, bound: Bound) -> float:
    """How far a result is from what is allowed. Uncountable is the furthest."""
    if measure.number is None:
        return float("inf")
    over = measure.number - bound.high if bound.high is not None else 0
    under = bound.low - measure.number if bound.low is not None else 0
    return max(over, under)


def episodes(measures: list[Measure], threshold: Threshold) -> list[Episode]:
    """The episodes of a substance at one point, from its results in the order of time.

    Several taps may be sampled on one day: the day is out of the threshold when one of them
    is, and another tap does not close the episode that this one opens.
    """
    found: list[Episode] = []
    current: Episode | None = None
    within: date | None = None
    worst = 0.0
    for day, taken in groupby(measures, key=lambda measure: measure.sample.day):
        results = list(taken)
        above = [m for m in results if m.verdict(threshold) == "above"]
        if not above:
            if any(m.verdict(threshold) == "within" for m in results):
                if current:
                    current.back = day
                    current = None
                within = day
            continue
        if current is None:
            current = Episode(
                point=above[0].sample.plant,
                threshold=threshold,
                first=day,
                before=within,
                last=day,
                back=None,
                count=0,
                worst="",
            )
            found.append(current)
            worst = float("-inf")
        for measure in above:
            bound = measure.bound(threshold)
            far = distance(measure, bound) if bound else 0
            if far > worst:
                current.worst, worst = measure.text, far
        current.last = day
        current.count += len(above)
    return found


def changes(measures: list[Measure], threshold: Threshold) -> list[Change]:
    found: list[Change] = []
    before: Bound | None = None
    for measure in measures:
        bound = measure.bound(threshold)
        if bound is None:
            continue
        if before and (before.low, before.high) != (bound.low, bound.high):
            found.append(
                Change(
                    point=measure.sample.plant,
                    threshold=threshold,
                    day=measure.sample.day,
                    before=written(before),
                    after=written(bound),
                )
            )
        before = bound
    # A threshold that comes and goes is the one of another kind of sample, not a new rule.
    return found if len(found) == 1 else []


def reading(measures: list[Measure]) -> Reading:
    last = measures[-1]
    return Reading(
        point=last.sample.plant,
        day=last.sample.day,
        text=last.text,
        kind=last.kind,
        limit=last.limit_verdict,
        reference=last.reference_verdict,
        count=len(measures),
        quantified=sum(m.kind in ("value", "over", "found") for m in measures),
        missing=sum(m.kind == "missing" for m in measures),
    )


def by_point(measures: Iterable[Measure]) -> dict[str, list[Measure]]:
    points: dict[str, list[Measure]] = defaultdict(list)
    for measure in measures:
        points[measure.sample.plant].append(measure)
    return points


def substance(recent: list[Measure], every: list[Measure]) -> Substance:
    """recent: its results of the period. every: with the older ones, when they were asked."""
    last = recent[-1]
    series: list[Measure] = []
    if any(measure.limit_verdict == "above" for measure in recent):
        series = every[-SERIES:]
    elif any(measure.reference_verdict == "above" for measure in recent):
        series = every[-REFERENCE_SERIES:]
    return Substance(
        code=last.code,
        name=last.name,
        english=english(last.code),
        unit=last.unit,
        limit=written(last.limit),
        reference=written(last.reference),
        limit_bound=last.limit,
        reference_bound=last.reference,
        readings=[reading(found) for found in by_point(recent).values()],
        episodes=[
            episode
            for found in by_point(every).values()
            for threshold in THRESHOLDS
            for episode in episodes(found, threshold)
        ],
        changes=[
            change
            for found in by_point(every).values()
            for threshold in THRESHOLDS
            for change in changes(found, threshold)
        ],
        series=[
            Dot(
                day=measure.sample.day,
                point=measure.sample.plant,
                text=measure.text,
                kind=measure.kind,
                number=measure.number,
                limit=measure.limit_verdict,
                reference=measure.reference_verdict,
            )
            for measure in series
        ],
    )


def chosen(samples: list[Sample]) -> list[Sample]:
    """The samples to quote: the ones out of the limits, then the most recent."""
    out = [s for s in samples if {"N", "D"} & set(s.flags[:2])][:CONCLUSIONS]
    known = {sample.id for sample in out}
    rest = [sample for sample in samples if sample.id not in known]
    kept = out + rest[: max(1, CONCLUSIONS - len(out))]
    return sorted(kept, key=lambda sample: (sample.day, sample.id), reverse=True)


def watch(key: str, code: str | None, every: Mapping[str, list[Measure]]) -> Watched:
    older = [
        measure
        for other in WATCHED[key]
        for measure in every.get(other, [])
        if code is None and measure.kind != "missing"
    ]
    if not older:
        return Watched(key=key, code=code, older=None, unit="")
    last = max(older, key=lambda measure: measure.sample.day)
    return Watched(key=key, code=code, older=reading([last]), unit=last.unit)


def make_sheet(results: Results, first: date, searched_from: date) -> Sheet | None:
    """first: the start of the period. Only what exceeded was asked from searched_from."""
    samples = sorted(
        (sample for sample in results.samples.values() if sample.day >= first),
        key=lambda sample: (sample.day, sample.id),
        reverse=True,
    )
    if not samples:
        return None
    every: dict[str, list[Measure]] = defaultdict(list)
    for measure in results.measures.values():
        every[measure.code].append(measure)
    substances = []
    count: dict[str, int] = defaultdict(int)
    for measures in every.values():
        measures.sort(key=lambda measure: (measure.sample.day, measure.sample.id))
        recent = [measure for measure in measures if measure.sample.day >= first]
        if recent:
            substances.append(substance(recent, measures))
        for measure in recent:
            count[measure.sample.id] += 1
    measured = {
        found.code
        for found in substances
        if any(reading.count > reading.missing for reading in found.readings)
    }
    points: dict[str, list[Sample]] = defaultdict(list)
    for sample in samples:
        points[sample.plant].append(sample)

    def quoted(sample: Sample) -> Conclusion:
        return Conclusion(
            id=sample.id,
            day=sample.day,
            point=sample.plant,
            town=sample.town,
            text=sample.conclusion,
            mentions=mentions(sample.conclusion),
            flags=sample.flags,
            measures=count[sample.id],
        )

    return Sheet(
        code=results.network,
        name=results.name,
        operator=samples[0].operator,
        first=first,
        last=samples[0].day,
        searched_from=searched_from,
        samples=len(samples),
        points=[
            Point(
                id=plant,
                name=results.plants[plant][0] if plant else "",
                share=results.plants[plant][1] if plant else "",
                samples=len(taken),
                last=taken[0].day,
            )
            for plant, taken in sorted(points.items())
        ],
        conclusions=[quoted(sample) for sample in chosen(samples)],
        usage=next((quoted(s) for s in samples if mentions(s.conclusion)), None),
        outside_limits=sum(bool({"N", "D"} & set(s.flags[:2])) for s in samples),
        outside_references=sum("N" in s.flags[2:] for s in samples),
        substances=sorted(
            substances, key=lambda found: (found.english or found.name).casefold()
        ),
        watched=[
            watch(key, next((c for c in codes if c in measured), None), every)
            for key, codes in WATCHED.items()
        ],
    )
