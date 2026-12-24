# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Finds, in a new report, the faults that are already known."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from vps_api.reprise.documents import Element, Survey
from vps_api.reprise.history import Outcome
from vps_api.reprise.traits import (
    MARGIN,
    MAYBE,
    SAME,
    Likeness,
    Traits,
    compare,
    gather,
    traits_of,
)

# How many known faults of its rule a component is compared with.
MAX_COMPARED = 50
MAX_PAIRS = 5000
# How many elements that pass are compared with the corrected faults, for a whole report.
MAX_LOOKS = 100_000


@dataclass
class Place:
    """A component on a page."""

    count: int = 0
    doubt: bool = True
    element: Element = field(default_factory=lambda: Element("", ""))


@dataclass
class Group:
    """The occurrences of a report that have the same cause: a rule and a component."""

    rule: str
    key: bytes
    traits: Traits
    pages: dict[str, Place] = field(default_factory=dict)


@dataclass(frozen=True)
class KnownMark:
    """How a fault looked once. A fault has one more mark each time that it changes."""

    mark: int
    fault: int
    rule: str
    key: bytes
    traits: Traits


@dataclass
class KnownFault:
    """Where a fault still is, and the last pages where it was."""

    open_pages: set[str] = field(default_factory=set)
    pages: set[str] = field(default_factory=set)
    # No report was ever certain of it.
    doubt: bool = False


@dataclass
class Match:
    """A component of the report, and the known fault that it is."""

    group: Group
    mark: KnownMark | None = None
    # The same key, or only alike.
    exact: bool = False
    likeness: Likeness = field(default_factory=Likeness)
    # Not sure enough: a person is asked.
    maybe: KnownMark | None = None


def group(survey: Survey) -> list[Group]:
    """Gathers the occurrences of the report, whatever their page."""
    members: dict[tuple[str, bytes], list[Traits]] = defaultdict(list)
    groups: dict[tuple[str, bytes], Group] = {}
    for path, page in survey.pages.items():
        for hit in page.hits:
            traits = traits_of(hit.element)
            key = traits.key(hit.rule)
            known = groups.setdefault((hit.rule, key), Group(hit.rule, key, traits))
            place = known.pages.setdefault(path, Place(element=hit.element))
            place.count += 1
            place.doubt = place.doubt and hit.doubt
            if len(members[hit.rule, key]) < 50:
                members[hit.rule, key].append(traits)
    for identity, known in groups.items():
        known.traits = gather(members[identity])
    return join(list(groups.values()))


def join(groups: list[Group]) -> list[Group]:
    """axe gives the shortest selector of each element, so the surroundings of a component are
    known on some pages and not on others: it is still one component."""
    whole: dict[tuple[object, ...], Group] = {}
    for one in sorted(groups, key=lambda one: -len(one.pages)):
        if one.traits.around:
            whole.setdefault(identity_of(one), one)
    kept = []
    for one in groups:
        other = whole.get(identity_of(one)) if one.traits.classes else None
        if one.traits.around or other is None:
            kept.append(one)
            continue
        for path, place in one.pages.items():
            known = other.pages.setdefault(path, Place(element=place.element))
            known.count += place.count
            known.doubt = known.doubt and place.doubt
        other.traits = gather([other.traits, one.traits])
    return kept


def identity_of(one: Group) -> tuple[object, ...]:
    traits = one.traits
    return (one.rule, traits.tag, traits.kind, traits.classes, traits.names)


def match(
    groups: list[Group],
    marks: list[KnownMark],
    faults: dict[int, KnownFault],
    survey: Survey,
) -> list[Match]:
    """First the components that did not change, then the ones that look alike.

    Only a fault that is missing may be recognised under a new look: one that is still where it
    was cannot be somewhere else too.
    """
    by_key = {(mark.rule, mark.key): mark for mark in marks}
    matches = [Match(one, by_key.get((one.rule, one.key))) for one in groups]
    seen: dict[int, set[str]] = defaultdict(set)
    for one in matches:
        if one.mark:
            one.exact = True
            seen[one.mark.fault].update(one.group.pages)

    candidates: dict[str, list[KnownMark]] = defaultdict(list)
    for mark in marks:
        fault = faults[mark.fault]
        missing = {
            path
            for path in fault.open_pages - seen[mark.fault]
            if path in survey.pages and survey.pages[path].looked(mark.rule)
        }
        if missing or not seen[mark.fault]:
            candidates[mark.rule].append(mark)

    pairs = []
    shelves = {rule: Shelf(found) for rule, found in candidates.items()}
    for index, one in enumerate(matches):
        rule = one.group.rule
        if one.mark or rule not in shelves:
            continue
        best: dict[int, tuple[Likeness, KnownMark]] = {}
        for mark in shelves[rule].nearest(one.group.traits):
            pages = faults[mark.fault].pages
            likeness = compare(
                mark.traits, one.group.traits, pages, set(one.group.pages)
            )
            if likeness.score < MAYBE:
                continue
            if mark.fault not in best or likeness.score > best[mark.fault][0].score:
                best[mark.fault] = (likeness, mark)
        pairs += [(likeness, index, mark) for likeness, mark in best.values()]

    pairs.sort(key=lambda pair: (-pair[0].score, pair[1], pair[2].mark))
    decide(matches, pairs)
    return matches


class Shelf:
    """The faults of a rule. When there are many, only the ones that share a word are compared."""

    def __init__(self, marks: list[KnownMark]) -> None:
        self.marks = marks
        self.by_word: dict[str, list[int]] = defaultdict(list)
        if len(marks) > MAX_COMPARED:
            for index, mark in enumerate(marks):
                for word in set(mark.traits.told):
                    self.by_word[word].append(index)

    def nearest(self, traits: Traits) -> list[KnownMark]:
        if len(self.marks) <= MAX_COMPARED:
            return self.marks
        shared: Counter[int] = Counter()
        for word in set(traits.told):
            found = self.by_word.get(word, [])
            # What everything has in common tells nothing.
            if len(found) <= 4 * MAX_COMPARED:
                shared.update(found)
        return [self.marks[index] for index, _ in shared.most_common(MAX_COMPARED)]


def decide(matches: list[Match], pairs: list[tuple[Likeness, int, KnownMark]]) -> None:
    """The best pairs first. A pair with a rival that is almost as good is not decided."""
    pairs = pairs[:MAX_PAIRS]
    of_group: dict[int, list[tuple[float, int]]] = defaultdict(list)
    of_fault: dict[int, list[tuple[float, int]]] = defaultdict(list)
    for likeness, index, mark in pairs:
        of_group[index].append((likeness.score, mark.fault))
        of_fault[mark.fault].append((likeness.score, index))
    taken: set[int] = set()
    for likeness, index, mark in pairs:
        one = matches[index]
        if one.mark or mark.fault in taken:
            continue
        rivals = [
            score
            for score, fault in of_group[index]
            if fault != mark.fault and fault not in taken
        ] + [
            score
            for score, other in of_fault[mark.fault]
            if other != index and not matches[other].mark
        ]
        sure = likeness.score - max(rivals, default=0) >= MARGIN
        if sure and likeness.score >= SAME:
            one.mark, one.likeness, one.maybe = mark, likeness, None
            taken.add(mark.fault)
        elif one.maybe is None:
            one.maybe, one.likeness = mark, likeness
    for one in matches:
        if one.maybe and one.maybe.fault in taken:
            one.maybe, one.likeness = None, Likeness()


class Passed:
    """The elements that now pass a rule, among which the one of a corrected fault may be."""

    def __init__(self, survey: Survey) -> None:
        self.survey = survey
        self.traits: dict[tuple[str, str], list[Traits]] = {}
        self.keys: dict[tuple[str, str], set[bytes]] = {}
        self.budget = MAX_LOOKS

    def holds(self, mark: KnownMark, path: str) -> bool:
        place = (path, mark.rule)
        if place not in self.traits:
            elements = self.survey.pages[path].passed.get(mark.rule, [])
            self.traits[place] = [traits_of(element) for element in elements]
            self.keys[place] = {one.key(mark.rule) for one in self.traits[place]}
        if mark.key in self.keys[place]:
            return True
        found = self.traits[place][: max(self.budget, 0)]
        self.budget -= len(found)
        return any(compare(mark.traits, one, {""}, {""}).score >= SAME for one in found)


@dataclass(frozen=True)
class Closed:
    """A page where a fault was, and is not any more."""

    mark: int
    page: str
    outcome: Outcome


def corrected(
    matches: list[Match],
    marks: list[KnownMark],
    faults: dict[int, KnownFault],
    survey: Survey,
) -> list[Closed]:
    """The pages that the report looked at, with the rule of the fault, and without the fault."""
    seen: dict[int, set[str]] = defaultdict(set)
    for one in matches:
        if one.mark:
            seen[one.mark.fault].update(one.group.pages)
    last = {mark.fault: mark for mark in sorted(marks, key=lambda mark: mark.mark)}
    passed = Passed(survey)
    closed = []
    for number, mark in last.items():
        for path in sorted(faults[number].open_pages - seen[number]):
            page = survey.pages.get(path)
            if page is None or not page.looked(mark.rule):
                continue
            if faults[number].doubt and not page.tells_doubts:
                continue
            outcome: Outcome = "absent"
            if mark.rule in page.nothing and mark.rule not in page.judged:
                outcome = "gone"
            elif passed.holds(mark, path):
                outcome = "passed"
            closed.append(Closed(mark.mark, path, outcome))
    return closed
