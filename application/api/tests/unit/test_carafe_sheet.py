# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""Unit tests of the sheet: what exceeded and since when, and what nobody looked for."""

from datetime import date, timedelta
from typing import Any

import pytest

from vps_api.carafe import demo
from vps_api.carafe.names import english
from vps_api.carafe.sheet import (
    WATCHED,
    Results,
    Sheet,
    Substance,
    Unreadable,
    make_sheet,
    mentions,
)

NETWORK = "035000001"
FIRST = date(2026, 1, 1)


def row(day: str, text: str, **others: Any) -> dict[str, Any]:
    return {
        "code_prelevement": f"S{day}",
        "date_prelevement": f"{day}T10:00:00Z",
        "code_parametre_se": "NO3",
        "libelle_parametre": "Nitrates",
        "resultat_alphanumerique": text,
        "libelle_unite": "mg/L",
        "limite_qualite_parametre": "<=50 mg/L",
        "reseaux": [{"code": NETWORK, "nom": "BOURG", "debit": "40 %"}],
        **others,
    }


def sheet_of(*rows: dict[str, Any], searched: date = FIRST) -> Sheet:
    results = Results(NETWORK)
    results.add(rows)
    sheet = make_sheet(results, FIRST, searched)
    assert sheet
    return sheet


def only(sheet: Sheet) -> Substance:
    (substance,) = sheet.substances
    return substance


def test_an_episode_says_since_when_and_how_sure_this_is() -> None:
    sheet = sheet_of(
        row("2025-06-01", "48"),
        row("2025-12-01", "51"),
        row("2026-02-01", "<100"),
        row("2026-03-01", "55"),
        row("2026-04-01", "52"),
        searched=date(2021, 1, 1),
    )

    (episode,) = only(sheet).episodes
    assert (episode.before, episode.first) == (date(2025, 6, 1), date(2025, 12, 1))
    assert (episode.last, episode.back) == (date(2026, 4, 1), None)
    assert (episode.count, episode.worst) == (3, "55")
    # Only the samples of the period are counted.
    assert sheet.samples == 3


def test_an_episode_without_an_older_result_may_be_older() -> None:
    (episode,) = only(
        sheet_of(row("2026-02-01", "51"), row("2026-03-01", "9"))
    ).episodes

    assert episode.before is None
    assert episode.back == date(2026, 3, 1)


def test_another_tap_on_the_same_day_does_not_end_an_episode() -> None:
    """Whatever the order in which the samples come."""
    taps = [
        row("2026-02-01", "51", code_prelevement="B"),
        row("2026-02-01", "9", code_prelevement="A"),
        row("2026-02-01", "8", code_prelevement="C"),
    ]

    (episode,) = only(sheet_of(*taps, row("2026-02-09", "7"))).episodes
    assert (episode.before, episode.back) == (None, date(2026, 2, 9))


def test_a_plant_and_the_network_are_never_mixed() -> None:
    plant = {"code_installation_amont": "035009", "nom_installation_amont": "USINE"}
    sheet = sheet_of(
        row("2026-02-01", "60", **plant),
        row("2026-02-02", "10"),
        # The network, named as if it were upstream of itself.
        row("2026-02-03", "11", code_installation_amont=NETWORK),
    )

    assert [(p.id, p.name, p.share, p.samples) for p in sheet.points] == [
        ("", "", "", 2),
        ("035009", "USINE", "40 %", 1),
    ]
    (episode,) = only(sheet).episodes
    assert (episode.point, episode.back) == ("035009", None)
    assert {r.point: r.text for r in only(sheet).readings} == {"": "11", "035009": "60"}


def test_a_threshold_that_moves_is_told() -> None:
    sheet = sheet_of(
        row("2026-02-01", "20", limite_qualite_parametre="<=10 mg/L"),
        row("2026-03-01", "20"),
    )

    (change,) = only(sheet).changes
    assert (change.day, change.before, change.after) == (
        date(2026, 3, 1),
        "10 mg/L",
        "50 mg/L",
    )


def test_a_threshold_that_comes_and_goes_did_not_move() -> None:
    limits = ("<=10 mg/L", "<=50 mg/L", "<=10 mg/L")
    rows = [
        row(f"2026-02-0{day}", "5", limite_qualite_parametre=limit)
        for day, limit in enumerate(limits, 1)
    ]

    assert only(sheet_of(*rows)).changes == []


def test_what_nobody_looked_for_is_said() -> None:
    old = row("2024-05-01", "<0,1", code_parametre_se="PESTOT", libelle_unite="µg/L")
    unmeasured = row("2026-02-02", "N.M.", code_parametre_se="PB")
    sheet = sheet_of(row("2026-02-01", "3"), unmeasured, old)

    watched = {found.key: found for found in sheet.watched}
    assert watched["nitrates"].code == "NO3"
    assert watched["lead"].code is None
    assert watched["lead"].older is None
    older = watched["pesticides"].older
    assert older and (older.day, older.text) == (date(2024, 5, 1), "<0,1")
    assert "PESTOT" not in {substance.code for substance in sheet.substances}


def test_every_sample_out_of_the_limits_is_quoted_word_for_word() -> None:
    text = "Eau non confor me à la limite."
    days = [FIRST + timedelta(days=day) for day in range(60)]
    rows = [row(f"{day}", "3") for day in days]
    rows[0] |= {
        "conformite_limites_pc_prelevement": "N",
        "conclusion_conformite_prelevement": text,
    }

    sheet = sheet_of(*rows)

    assert sheet.outside_limits == 1
    assert len(sheet.conclusions) == 40
    assert sheet.conclusions[0].day == days[-1]
    assert sheet.conclusions[-1].text == text


@pytest.mark.parametrize(
    ("text", "topics"),
    [
        # The published texts are cut in the middle of words.
        (
            "la consommation de l'eau est déc onseillée aux nourrissons d e moins",
            ["infants", "advice"],
        ),
        (
            "CETTE EAU NE DOIT PAS ETRE UTILISEE SANS EBULLITION PREALABLE",
            ["boiling", "ban"],
        ),
        ("la consommation de l'eau est interdite par arrêté préfectoral", ["ban"]),
        ("L'interdiction de consommer l'eau est levée.", ["ban"]),
        ("il est recommandé de laisser couler l'eau", ["advice"]),
        ("Eau destinée à la consommation humaine conforme aux limites.", []),
        ("n'a pas n écessité de restriction de la consommation de l'eau", []),
        ("", []),
    ],
)
def test_a_conclusion_that_speaks_of_usage_is_noticed(
    text: str, topics: list[str]
) -> None:
    assert mentions(text) == topics


def test_the_last_conclusion_on_usage_is_kept_apart() -> None:
    advice = {"conclusion_conformite_prelevement": "Déconseillée aux nourrissons."}
    sheet = sheet_of(row("2026-02-01", "3", **advice), row("2026-03-01", "3"))

    assert sheet.usage and sheet.usage.day == date(2026, 2, 1)


@pytest.mark.parametrize(
    "broken",
    [
        {"date_prelevement": "hier"},
        {"date_prelevement": None},
        {"resultat_alphanumerique": 12},
        {"nom_commune": ["Rennes"]},
    ],
)
def test_a_row_of_another_form_is_refused(broken: dict[str, Any]) -> None:
    with pytest.raises(Unreadable):
        Results(NETWORK).add([row("2026-02-01", "3", **broken)])


def test_what_people_ask_about_has_an_english_name() -> None:
    assert all(any(english(code) for code in codes) for codes in WATCHED.values())


def test_no_result_is_no_sheet() -> None:
    assert make_sheet(Results(NETWORK), FIRST, FIRST) is None


def test_the_example_shows_what_is_hard_to_read() -> None:
    today = date(2026, 12, 24)
    valley, heights = (demo.sheet(link.code, today) for link in demo.LINKS)
    assert valley and heights

    open_episodes = {
        (substance.code, episode.point)
        for substance in valley.substances
        for episode in substance.episodes
        if episode.threshold == "limit" and episode.back is None
    }
    assert open_episodes == {("CLDZ_D", "EXAMPLE92")}
    assert any(
        reading.limit == "undecided"
        for substance in valley.substances
        for reading in substance.readings
    )
    # The official flags of the example agree with its numbers.
    assert valley.outside_limits == 5
    assert heights.outside_limits == 0
    older = {found.key for found in heights.watched if found.older}
    assert "pfas" in older
    assert valley.last < today - timedelta(days=30)
