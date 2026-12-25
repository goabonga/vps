# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the reading of the two sheets."""

from datetime import datetime

import pytest

from vps_api.pied_leve.sheet import MAX_CIRCLE, SheetError, Sheets, read_sheets

PEOPLE = """Name;Phone;Skills;With;Wishes;Refuses;Stands in;Away
Léa Martin;06 39 98 00 02;Adult, driver;Paul;;parking;yes;13/06/2027
Paul;;;;Bar;;;
Zoé;;;;;;no;12/06/2027 18:00-2:00
"""
SHIFTS = """Post;Place;Day;Start;End;Needed;Minimum;Skill;Team
Bar;Hall;12/06/2027;18:00;2:00;3;2;Adult;lea martin, Paul
Parking;;2027-06-13;9h30;12:00;1;;;
"""


def codes(people: str, shifts: str) -> list[tuple[str, int, str, str]]:
    with pytest.raises(SheetError) as raised:
        read_sheets(people, shifts)
    return [(one.sheet, one.line, one.code, one.value) for one in raised.value.problems]


def read(people: str = PEOPLE, shifts: str = SHIFTS) -> Sheets:
    return read_sheets(people, shifts)


def test_the_volunteers_are_read() -> None:
    lea, paul, zoe = read().people

    assert (lea.name, lea.contact) == ("Léa Martin", "06 39 98 00 02")
    assert lea.skills == ["adult", "driver"]
    assert lea.refuses == ["Parking"]
    assert (lea.standby, paul.standby, zoe.standby) == (True, False, False)
    assert paul.wishes == ["Bar"]
    assert lea.away == [(datetime(2027, 6, 13), datetime(2027, 6, 14))]
    assert zoe.away == [(datetime(2027, 6, 12, 18), datetime(2027, 6, 13, 2))]


def test_who_names_a_friend_is_with_them() -> None:
    lea, paul, zoe = read().people

    assert lea.circle == paul.circle != ""
    assert zoe.circle == ""


def test_the_shifts_are_read() -> None:
    sheets = read()

    bar, parking = sheets.shifts
    assert bar.ends_at == datetime(2027, 6, 13, 2)
    assert (bar.needed, bar.minimum, bar.team) == (3, 2, ["Léa Martin", "Paul"])
    assert parking.starts_at == datetime(2027, 6, 13, 9, 30)
    assert (parking.needed, parking.minimum) == (1, 1)
    assert [post.skill for post in sheets.posts] == ["adult", ""]


@pytest.mark.parametrize("delimiter", ["\t", ","])
def test_other_separators_are_understood(delimiter: str) -> None:
    people = "name;with\nAna;Bob / Cléo\nBob;\nCléo;\n".replace(";", delimiter)
    shifts = "post;day;start;end\nBar;2027-06-12;8;12\n".replace(";", delimiter)

    sheets = read(people, shifts)

    assert len({one.circle for one in sheets.people}) == 1


def test_every_problem_is_told_with_its_line() -> None:
    people = "Name;With;Age\nAna;Nobody;12\nana;;\n;;\n"
    shifts = (
        "Post;Day;Start;End;Needed;Minimum;Team\n"
        "Bar;31/02/2027;8h;12h;1;1;\n"
        "Bar;12/06/2027;8h;25h;1;1;\n"
        "Bar;12/06/2027;8h;12h;1;2;Ana\n"
        "Bar;12/06/2027;8h;12h;1;1;Max\n"
    )

    found = codes(people, shifts)

    assert ("people", 1, "unknown_column", "Age") in found
    assert ("people", 3, "name_twice", "ana") in found
    assert ("people", 2, "unknown_name", "Nobody") in found
    assert ("shifts", 3, "bad_time", "25h") in found
    assert ("shifts", 4, "bad_need", "2/1") in found
    assert ("shifts", 5, "unknown_name", "Max") in found
    assert [one[:3] for one in found if one[1:3] == (2, "bad_time")]


@pytest.mark.parametrize(
    ("people", "shifts", "code"),
    [
        ("", SHIFTS, "empty"),
        (PEOPLE, "", "empty"),
        (PEOPLE, SHIFTS + "Bar;Meadow;14/06/2027;8h;9h;1;;;\n", "two_posts"),
        (PEOPLE, SHIFTS + "Sort;;14/06/2027;1h;23h;1;;;\n", "too_many_hours"),
        (PEOPLE, SHIFTS + "Sort;;14/09/2027;8h;9h;1;;;\n", "too_many_days"),
        (PEOPLE, SHIFTS + "Sort;;14/06/2027;8h;9h;1000;;;\n", "bad_number"),
        (PEOPLE, SHIFTS + "Sort;;14/06/2027;8h;9h;1;;;Paul,Zoé\n", "team_too_large"),
        (PEOPLE + "x" * 61 + "\n", SHIFTS, "too_long"),
        (PEOPLE + "Max\x00\n", SHIFTS, "unreadable"),
        (PEOPLE + "Max;;;;;;perhaps;\n", SHIFTS, "bad_yes_no"),
        (PEOPLE + "Max;;;;;;;tomorrow\n", SHIFTS, "bad_away"),
        ("name;name\nAna;Bob\n", SHIFTS, "column_twice"),
        ("name\n" + "\n".join(f"p{n}" for n in range(300)), SHIFTS, "too_many_lines"),
        ('name\n"' + "x" * 140_000, SHIFTS, "unreadable"),
    ],
)
def test_what_cannot_be_read_is_refused(people: str, shifts: str, code: str) -> None:
    assert code in [one[2] for one in codes(people, shifts)]


def test_a_circle_stays_small() -> None:
    count = MAX_CIRCLE + 1
    lines = "".join(f"p{n};p{(n + 1) % count}\n" for n in range(count))

    assert "too_many_friends" in [
        one[2]
        for one in codes("name;with\n" + lines, SHIFTS.replace("lea martin, Paul", ""))
    ]
