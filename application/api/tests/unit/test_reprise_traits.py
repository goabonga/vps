# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests: what makes an element the same one, although its markup moved."""

import pytest

from vps_api.reprise.documents import Element
from vps_api.reprise.traits import (
    MAYBE,
    SAME,
    Traits,
    compare,
    stable_class,
    stable_id,
    traits_of,
)

NAME = "axe:link-name"
CONTRAST = "axe:color-contrast"


def element(snippet: str, selector: str = "", label: str = "") -> Traits:
    return traits_of(Element(selector, snippet, label))


@pytest.mark.parametrize(
    ("written", "kept"),
    [
        ("btn", "btn"),
        ("card__more", "card-more"),
        ("Button_primary__x7Ab1", "button-primary"),
        ("styles__button___2xFtd", "styles-button"),
        ("col-6", "col-*"),
        ("wpcf7-form", "wpcf7-form"),
        ("css-1q2w3e4", None),
        ("css-1q2w3e4-Button", "button"),
        ("sc-bdVaJa", None),
        ("svelte-1abc9x", None),
        ("is-active", None),
        ("open", None),
    ],
)
def test_only_the_classes_that_a_person_wrote_are_kept(
    written: str, kept: str | None
) -> None:
    assert stable_class(written) == kept


@pytest.mark.parametrize(
    ("written", "kept"),
    [
        ("email", "email"),
        ("product-128", "product-*"),
        (":r3:", None),
        ("radix-12", None),
        ("mui-4821", None),
        ("0b9c1f2a-1c2d-4e5f-8a9b-0c1d2e3f4a5b", None),
    ],
)
def test_the_identifiers_of_the_libraries_are_not_names(
    written: str, kept: str | None
) -> None:
    assert stable_id(written) == kept


@pytest.mark.parametrize(
    ("rule", "one", "other"),
    [
        pytest.param(
            NAME,
            ('<a class="more" href="/a">Read</a>', "li:nth-child(1) > a"),
            ('<a class="more" href="/b">See</a>', "li:nth-child(7) > a"),
            id="another item of a list",
        ),
        pytest.param(
            CONTRAST,
            ('<a class="btn">Buy</a>', "header > a"),
            ('<a class="btn active">Sell</a>', "footer .box > a"),
            id="the same style in another place",
        ),
        pytest.param(
            NAME,
            ('<button class="Icon_go__a1B2c">', ".Bar_root__x9Yz1 > button"),
            ('<button class="Icon_go__d4E5f">', ".Bar_root__k3Lm7 > button"),
            id="another build",
        ),
        pytest.param(
            "axe:html-has-lang",
            ('<html class="no-js">', "html"),
            ('<html data-theme="dark"><head><title>a</title>', "html"),
            id="what a page has only once",
        ),
        pytest.param(
            "axe:label",
            ('<input name="items[1][qty]" id="qty-1">', "#qty-1"),
            ('<input name="items[24][qty]" id="qty-24">', "#qty-24"),
            id="another line of a cart",
        ),
        pytest.param(
            "axe:image-alt",
            ('<img src="/products/lamp.jpg">', 'img[src$="lamp.jpg"]'),
            ('<img src="/products/chair.jpg">', 'img[src$="chair.jpg"]'),
            id="another picture of a folder",
        ),
    ],
)
def test_one_cause_has_one_key(
    rule: str, one: tuple[str, str], other: tuple[str, str]
) -> None:
    keys = {element(snippet, selector).key(rule) for snippet, selector in (one, other)}

    assert len(keys) == 1


@pytest.mark.parametrize(
    ("rule", "one", "other"),
    [
        pytest.param(
            "axe:label",
            ('<input class="field" name="tel">', "form > input"),
            ('<input class="field" name="city">', "form > input"),
            id="two fields with the same style",
        ),
        pytest.param(
            NAME,
            ('<button class="icon">', ".search > button"),
            ('<button class="icon">', ".cart > button"),
            id="two buttons without a name, in two places",
        ),
        pytest.param(
            CONTRAST,
            ('<a class="btn">Buy</a>', "a"),
            ('<a class="btn-light">Buy</a>', "a"),
            id="two styles",
        ),
    ],
)
def test_two_causes_have_two_keys(
    rule: str, one: tuple[str, str], other: tuple[str, str]
) -> None:
    keys = {element(snippet, selector).key(rule) for snippet, selector in (one, other)}

    assert len(keys) == 2


# How the markup of a component changes in real life, and the element is still the same.
SAME_ELEMENT = [
    pytest.param(
        element('<a class="card__more" href="/p/lamp">See the lamp</a>', ".card > a"),
        element(
            '<a class="Link_root__a1B2c" href="/p/lamp">See the lamp</a>',
            ".Grid_item__x9Yz1 > div > a",
        ),
        id="written again in another framework",
    ),
    pytest.param(
        element('<a class="btn btn-buy" href="/cart">Buy</a>', ".product > a"),
        element(
            '<a class="inline-flex px-4 py-2 text-sm" href="/cart">Buy</a>',
            "main > div > a",
        ),
        id="from classes with a name to utility classes",
    ),
    pytest.param(
        element('<a class="btn" href="/quote">Ask for a quote</a>'),
        element('<a class="btn-xl" href="/quote">Ask for a free quote</a>'),
        id="a text and a class that changed a little",
    ),
    pytest.param(
        element('<img src="/img/lamp.jpg">', ".card > img"),
        element('<img class="photo" src="/_next/lamp.8f3a21cc.jpg">', "picture > img"),
        id="a picture with the hash of a build",
    ),
    pytest.param(
        element('<input class="field" id="email" name="email" type="email">', "form"),
        element('<input class="css-1x2y3z4" id=":r1:" name="email" type="email">'),
        id="a field with an identifier of a library",
    ),
    pytest.param(
        element('<button data-testid="search" class="a">'),
        element('<button data-testid="search" class="b c">'),
        id="a name for the tests",
    ),
    pytest.param(
        element('<a class="more" href="/news">All the news</a>', "main > a"),
        element('<a class="more" href="/news">', "body > main > a", "All the news"),
        id="the same element, by axe then by Lighthouse",
    ),
]


@pytest.mark.parametrize(("old", "new"), SAME_ELEMENT)
def test_an_element_is_recognised_in_another_markup(old: Traits, new: Traits) -> None:
    assert compare(old, new, {"/"}, {"/"}).score >= SAME


OTHER_ELEMENT = [
    pytest.param(
        element('<a class="btn" href="/quote">Ask for a quote</a>', ".hero > a"),
        element('<a class="btn-legal" href="/legal">Legal notice</a>', "footer > a"),
        id="two links of a page",
    ),
    pytest.param(
        element('<input class="field" name="tel" type="tel">', "form > input"),
        element('<input class="field" name="email" type="email">', "form > input"),
        id="two fields of a form",
    ),
    pytest.param(
        element('<img src="/img/lamp.jpg">', ".card > img"),
        element('<img src="/img/team.jpg">', ".about > img"),
        id="two pictures",
    ),
    pytest.param(
        element('<a class="social" href="https://one.example/shop">', "footer > a"),
        element('<a class="social" href="https://two.example/shop2">', "header > a"),
        id="two icons",
    ),
]


@pytest.mark.parametrize(("old", "new"), OTHER_ELEMENT)
def test_another_element_is_not_taken_for_it(old: Traits, new: Traits) -> None:
    assert compare(old, new, {"/"}, {"/"}).score < SAME


def test_the_same_tag_on_the_same_page_is_a_question() -> None:
    old = element('<button class="search__go" type="submit">', ".search > button")
    new = element('<button class="css-1x2y3z4" type="submit">', ".top > button")

    assert MAYBE <= compare(old, new, {"/"}, {"/"}).score < SAME


def test_the_traits_are_read_again_as_they_were_written() -> None:
    traits = SAME_ELEMENT[0].values[0]
    assert isinstance(traits, Traits)

    assert Traits.load(traits.stored()) == traits


@pytest.mark.parametrize(
    "snippet", ["", "<", "text", '<a href="', "<!--", "<a " + "x " * 200, "<p>" * 90]
)
def test_a_broken_snippet_is_read(snippet: str) -> None:
    assert element(snippet, "main >>> [").key(NAME)
