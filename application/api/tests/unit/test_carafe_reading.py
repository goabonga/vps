# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""Unit tests: what a published result says, and what it does not."""

import pytest

from vps_api.carafe.reading import Bound, compare, read_bound, read_result


@pytest.mark.parametrize(
    ("text", "kind", "number"),
    [
        ("0,47", "value", 0.47),
        ("353", "value", 353),
        ("-18,3", "value", -18.3),
        ("13,", "value", 13),
        (",44", "value", 0.44),
        ("<0,05", "below", 0.05),
        ("<0.10", "below", 0.1),
        ("<,025", "below", 0.025),
        ("<SEUIL", "below", None),
        (">300", "over", 300),
        ("INCOMPT.", "over", None),
        ("PRESENCE", "found", None),
        ("TRACES", "found", None),
        ("ABSENCE", "absent", 0),
        ("Aspect normal", "text", None),
        ("N.M.", "missing", None),
        ("ILLISIBL", "missing", None),
        ("Non mesuré", "missing", None),
        ("?", "missing", None),
        ("", "missing", None),
        (None, "missing", None),
    ],
)
def test_a_result_is_read_from_its_text(
    text: str | None, kind: str, number: float | None
) -> None:
    result = read_result(text)

    assert (result.kind, result.number) == (kind, number)


def test_the_published_number_of_an_unmeasured_result_is_not_believed() -> None:
    """The service gives 0 for "<0,05" and 1.11 for an uncountable result."""
    assert read_result("<0,05", 0).number == 0.05
    assert read_result("N.M.", 0).number is None
    assert read_result("INCOMPT.", 1.11).number is None


@pytest.mark.parametrize(
    ("text", "bound"),
    [
        ("<=0,1 µg/L", Bound(None, 0.1, "µg/L")),
        ("<=0.5 µg/L", Bound(None, 0.5, "µg/L")),
        ("<=0 n/(100mL)", Bound(None, 0, "n/(100mL)")),
        (">=6,5 et <=9 unité pH", Bound(6.5, 9, "unité pH")),
        (">=1 et <=2 SANS OBJET", Bound(1, 2, "SANS OBJET")),
        ("", None),
        (None, None),
        ("inconnu", None),
    ],
)
def test_a_threshold_is_read(text: str | None, bound: Bound | None) -> None:
    assert read_bound(text) == bound


@pytest.mark.parametrize(
    ("text", "threshold", "unit", "verdict"),
    [
        ("0,1", "<=0,1 µg/L", "µg/L", "within"),
        ("0,101", "<=0,1 µg/L", "µg/L", "above"),
        ("<0,02", "<=0,1 µg/L", "µg/L", "within"),
        # The laboratory cannot see as low as the limit.
        ("<0,50", "<=0,1 µg/L", "µg/L", "undecided"),
        ("<SEUIL", "<=0,1 µg/L", "µg/L", "undecided"),
        ("TRACES", "<=0,1 µg/L", "µg/L", "undecided"),
        ("N.M.", "<=0,1 µg/L", "µg/L", "none"),
        ("5", "", "µg/L", "none"),
        # Less than one bacterium is none, less than five is not.
        ("<1", "<=0 n/(100mL)", "n/(100mL)", "within"),
        ("<5", "<=0 n/(100mL)", "n/(100mL)", "undecided"),
        ("0", "<=0 n/(100mL)", "n/(100mL)", "within"),
        ("INCOMPT.", "<=0 n/(100mL)", "n/(100mL)", "above"),
        ("PRESENCE", "<=0 n/(100mL)", "n/(100mL)", "above"),
        ("ABSENCE", "<=0 n/(100mL)", "n/(100mL)", "within"),
        (">300", "<=100 n/mL", "n/mL", "above"),
        (">50", "<=100 n/mL", "n/mL", "undecided"),
        ("6,3", ">=6,5 et <=9 unité pH", "unité pH", "above"),
        ("9", ">=6,5 et <=9 unité pH", "unité pH", "within"),
        ("9,1", ">=6,5 et <=9 unité pH", "unité pH", "above"),
        # Not the same unit: no comparison, rather than a wrong one.
        ("0,05", "<=0,1 µg/L", "mg/L", "undecided"),
        ("0,3", "<=0,7 MG(CLO2)/L", "mg(ClO2)/L", "within"),
    ],
)
def test_a_result_is_held_to_its_threshold(
    text: str, threshold: str, unit: str, verdict: str
) -> None:
    assert compare(read_result(text), read_bound(threshold), unit) == verdict


@pytest.mark.parametrize(("coded", "verdict"), [(4, "above"), (2, "within")])
def test_words_are_ranked_by_their_published_number(coded: float, verdict: str) -> None:
    bound = read_bound(">=1 et <=2 SANS OBJET")

    assert compare(read_result("Eau", coded), bound, "SANS OBJET") == verdict
    assert compare(read_result("Eau"), bound, "SANS OBJET") == "none"
