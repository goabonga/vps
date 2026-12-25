# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests: the faults of a report are found in the next one, or are said to be corrected."""

from collections.abc import Iterable

from vps_api.reprise.documents import Element, Hit, Page, Survey
from vps_api.reprise.matching import (
    Closed,
    KnownFault,
    KnownMark,
    Match,
    corrected,
    group,
    match,
)

RULE = "axe:link-name"
CONTRAST = "axe:color-contrast"


def page(
    *snippets: str, rule: str = RULE, passed: Iterable[str] = (), ran: bool = True
) -> Page:
    found = Page([Hit(rule, Element("", snippet)) for snippet in snippets])
    if ran:
        found.judged.add(rule)
    found.passed[rule] = [Element("", snippet) for snippet in passed]
    return found


class Site:
    """Keeps the marks and the faults, as the database does."""

    def __init__(self) -> None:
        self.marks: list[KnownMark] = []
        self.faults: dict[int, KnownFault] = {}
        self.closed: list[Closed] = []

    def report(self, **pages: Page) -> list[Match]:
        survey = Survey({f"/{path}": one for path, one in pages.items()})
        matches = match(group(survey), self.marks, self.faults, survey)
        self.closed = corrected(matches, self.marks, self.faults, survey)
        owner = {mark.mark: mark.fault for mark in self.marks}
        for one in self.closed:
            self.faults[owner[one.mark]].open_pages.discard(one.page)
        for found in matches:
            fault = found.mark.fault if found.mark else len(self.faults) + 1
            known = self.faults.setdefault(fault, KnownFault())
            known.open_pages |= set(found.group.pages)
            known.pages |= set(found.group.pages)
            if not found.exact:
                look = found.group
                number = len(self.marks) + 1
                self.marks.append(
                    KnownMark(number, fault, look.rule, look.key, look.traits)
                )
        return matches


def test_the_occurrences_of_a_component_are_one_fault() -> None:
    cards = [f'<a class="more" href="/p/{n}">' for n in range(30)]

    matches = Site().report(home=page(*cards), shop=page(*cards, '<a class="logo">'))

    assert [sum(p.count for p in one.group.pages.values()) for one in matches] == [
        60,
        1,
    ]


def test_a_component_whose_surroundings_are_only_known_on_a_page_is_one_fault() -> None:
    """axe gives the shortest selector: it is not the same one on each page."""
    home, shop = page(), page()
    home.hits = [Hit(RULE, Element(".bar > button", '<button class="go">'))]
    shop.hits = [Hit(RULE, Element("button", '<button class="go">'))]

    (one,) = Site().report(home=home, shop=shop)

    assert set(one.group.pages) == {"/home", "/shop"}


def test_a_fault_is_recognised_then_known_under_its_new_look() -> None:
    site = Site()
    site.report(home=page('<a class="card__more" href="/p/lamp">'))

    (moved,) = site.report(home=page('<a class="Link_x__a1B2c" href="/p/lamp">'))
    (again,) = site.report(home=page('<a class="Link_x__d3E4f" href="/p/chair">'))

    assert moved.mark and moved.mark.fault == 1 and not moved.exact
    assert "link" in moved.likeness.reasons
    assert again.mark and again.mark.fault == 1 and again.exact


def test_a_fault_that_is_still_there_is_not_recognised_elsewhere() -> None:
    site = Site()
    site.report(home=page('<a class="more" href="/news">'))

    old, new = site.report(
        home=page('<a class="more" href="/news">', '<a class="other" href="/news">')
    )

    assert old.exact
    assert new.mark is None and new.maybe is None


def test_two_candidates_that_look_the_same_are_a_question() -> None:
    site = Site()
    site.report(
        home=page(
            '<a class="one" href="/news">All</a>', '<a class="two" href="/news">All</a>'
        )
    )

    (found,) = site.report(home=page('<a class="three" href="/news">All</a>'))

    assert found.mark is None
    assert found.maybe


def test_a_fault_that_comes_back_in_another_markup_is_recognised() -> None:
    site = Site()
    site.report(home=page('<a class="more" href="/news">'))
    site.report(home=page())
    assert site.faults[1].open_pages == set()

    (found,) = site.report(home=page('<a class="all-news" href="/news">'))

    assert found.mark and found.mark.fault == 1


def test_another_rule_is_another_fault() -> None:
    site = Site()
    site.report(home=page('<a class="more">All</a>'))

    (found,) = site.report(home=page('<a class="more">All</a>', rule=CONTRAST))

    assert found.mark is None and found.maybe is None
    assert site.faults[1].open_pages == {"/home"}


def test_nothing_is_corrected_on_a_page_that_nobody_looked_at() -> None:
    site = Site()
    site.report(home=page('<a class="more">'), shop=page('<a class="more">'))

    site.report(home=page())

    assert [one.page for one in site.closed] == ["/home"]
    assert site.faults[1].open_pages == {"/shop"}


def test_nothing_is_corrected_when_the_rule_did_not_run() -> None:
    site = Site()
    site.report(home=page('<a class="more">'))

    site.report(home=page(ran=False))

    assert site.closed == []


def test_a_doubt_does_not_end_with_a_tool_that_says_nothing_of_its_doubts() -> None:
    """Lighthouse runs axe-core, and leaves out what it could not judge."""
    site = Site()
    doubt = page()
    doubt.hits = [Hit(RULE, Element("", '<a class="more">'), doubt=True)]
    site.report(home=doubt)
    site.faults[1].doubt = True

    silent = page()
    site.report(home=silent)
    assert site.closed == []

    silent.tells_doubts = True
    site.report(home=silent)
    assert [one.outcome for one in site.closed] == ["absent"]


def test_a_correction_says_what_proves_it() -> None:
    def outcome(after: Page) -> str:
        site = Site()
        site.report(home=page('<a class="more" href="/news">'))
        site.report(home=after)
        return site.closed[0].outcome

    empty = page(ran=False)
    empty.nothing.add(RULE)

    assert outcome(page(passed=['<a class="more" href="/news">All</a>'])) == "passed"
    assert outcome(page(passed=['<a class="logo" href="/">Shop</a>'])) == "absent"
    assert outcome(empty) == "gone"


def name(number: int) -> str:
    """Letters only: the numbers of a class are the same component."""
    return "".join(chr(ord("a") + int(digit)) for digit in str(number))


def test_each_fault_of_a_huge_report_is_found_again() -> None:
    site = Site()
    site.report(home=page(*(f'<a class="a{name(n)}" href="/{n}">' for n in range(400))))

    matches = site.report(
        home=page(*(f'<a class="b{name(n)}" href="/{n}">' for n in range(400)))
    )

    assert all(
        one.mark and one.mark.traits.links == one.group.traits.links for one in matches
    )
